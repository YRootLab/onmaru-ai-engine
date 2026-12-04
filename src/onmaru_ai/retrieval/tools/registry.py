"""Closed tool registry for multi-step orchestration (Issue #133 / Wave 8)."""

from __future__ import annotations

import contextlib
import math
import re
from dataclasses import dataclass
from typing import Any

from onmaru_ai.contracts.models import PlanStep, PlanToolName


def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Computes great-circle distance between two coordinates in kilometers."""
    earth_radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return earth_radius_km * c


@dataclass(frozen=True, slots=True)
class ToolPlaceRecord:
    place_id: str
    name: str
    category_code: str | None = None
    region_code: str | None = None
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    concepts: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()


def _normalize_catalog_place(entry: Any) -> ToolPlaceRecord:
    if isinstance(entry, ToolPlaceRecord):
        return entry
    # CatalogEntry from dictionary
    place_id = getattr(entry, "code", getattr(entry, "place_id", ""))
    name = getattr(entry, "display_label", getattr(entry, "name", ""))
    category = getattr(entry, "category_code", None)
    region = getattr(entry, "region_code", None)
    address = getattr(entry, "address", None)
    lat = getattr(entry, "latitude", None)
    lng = getattr(entry, "longitude", None)
    raw_concepts = getattr(entry, "concept_codes", getattr(entry, "concepts", ()))
    concepts = tuple(str(c) for c in raw_concepts)
    aliases = (
        tuple(getattr(entry, "synonyms", ()))
        + tuple(getattr(entry, "search_aliases", ()))
        + tuple(getattr(entry, "aliases", ()))
    )
    return ToolPlaceRecord(
        place_id=str(place_id),
        name=str(name),
        category_code=str(category) if category else None,
        region_code=str(region) if region else None,
        address=str(address) if address else None,
        latitude=float(lat) if lat is not None else None,
        longitude=float(lng) if lng is not None else None,
        concepts=concepts,
        aliases=aliases,
    )


@dataclass(frozen=True, slots=True)
class ToolPlaceCandidate:
    place_id: str
    name: str
    category_code: str | None = None
    region_code: str | None = None
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    score: float = 0.0
    distance_km: float | None = None
    source_revision: str | None = None


@dataclass(frozen=True, slots=True)
class StepExecutionOutput:
    step_id: str
    tool: PlanToolName
    data: dict[str, Any]
    candidates: tuple[ToolPlaceCandidate, ...] = ()
    evidence_chunks: tuple[dict[str, Any], ...] = ()


def resolve_step_reference(ref_expr: str, step_results: dict[str, StepExecutionOutput]) -> Any:
    """
    Resolves expressions such as:
    - "$step-1.place_id"
    - "$step-1.place_ids"
    - "$step-1.places[0].place_id"
    - "$step-1.place_ids[0]"
    - "$step-1.place_ids + $step-2.place_ids"
    """
    expr = ref_expr.strip()
    if "+" in expr and "$" in expr:
        parts = [p.strip() for p in expr.split("+")]
        combined: list[Any] = []
        for part in parts:
            resolved = resolve_step_reference(part, step_results)
            if isinstance(resolved, (list, tuple)):
                combined.extend(resolved)
            elif resolved is not None:
                combined.append(resolved)
        return combined

    if not expr.startswith("$"):
        return expr

    token = expr[1:]  # remove leading $
    parts = token.split(".")
    step_id = parts[0]
    if step_id not in step_results:
        return None

    step_output = step_results[step_id]
    current: Any = step_output.data

    for attr in parts[1:]:
        match = re.match(r"^([a-zA-Z0-9_-]+)\[([0-9]+)\]$", attr)
        if match:
            field_name = match.group(1)
            idx = int(match.group(2))
            if isinstance(current, dict):
                current = current.get(field_name)
            else:
                current = getattr(current, field_name, None)
            if isinstance(current, (list, tuple)) and 0 <= idx < len(current):
                current = current[idx]
            else:
                return None
        else:
            if isinstance(current, dict):
                current = current.get(attr)
            else:
                current = getattr(current, attr, None)
        if current is None:
            break

    return current


def resolve_step_arguments(
    args: dict[str, Any],
    step_results: dict[str, StepExecutionOutput],
) -> dict[str, Any]:
    """Recursively resolves all $-reference expressions within tool arguments."""
    resolved: dict[str, Any] = {}
    for key, val in args.items():
        if isinstance(val, str) and "$" in val:
            resolved[key] = resolve_step_reference(val, step_results)
        elif isinstance(val, list):
            resolved[key] = [
                (
                    resolve_step_reference(item, step_results)
                    if isinstance(item, str) and "$" in item
                    else item
                )
                for item in val
            ]
        elif isinstance(val, dict):
            resolved[key] = resolve_step_arguments(val, step_results)
        else:
            resolved[key] = val
    return resolved


class ClosedToolRegistry:
    """
    Closed set of 5 deterministic, safe tools:
    1. resolve_place: Name/mention resolution against catalog
    2. search_places: Keyword/dense/hybrid candidate retrieval
    3. similar_places: Semantic similarity to a reference place
    4. nearby: PostGIS / haversine bounded proximity search
    5. get_place_facts: Verified catalog and evidence chunk extraction
    """

    def __init__(
        self,
        *,
        catalog: tuple[Any, ...] = (),
        sql_adapter: Any | None = None,
        retrieval_coordinator: Any | None = None,
        evidence_selector: Any | None = None,
    ) -> None:
        self._catalog: tuple[ToolPlaceRecord, ...] = tuple(
            _normalize_catalog_place(e) for e in catalog
        )
        self._sql_adapter = sql_adapter
        self._retrieval_coordinator = retrieval_coordinator
        self._evidence_selector = evidence_selector

    async def execute_step(
        self,
        step: PlanStep,
        step_results: dict[str, StepExecutionOutput],
        snapshot: Any | None = None,
    ) -> StepExecutionOutput:
        args = resolve_step_arguments(step.arguments, step_results)
        max_cands = min(step.max_candidates, 50)

        if step.tool == "resolve_place":
            return await self._execute_resolve_place(step.step_id, args, snapshot)
        elif step.tool == "search_places":
            return await self._execute_search_places(step.step_id, args, max_cands, snapshot)
        elif step.tool == "similar_places":
            return await self._execute_similar_places(step.step_id, args, max_cands, snapshot)
        elif step.tool == "nearby":
            return await self._execute_nearby(step.step_id, args, max_cands, snapshot)
        elif step.tool == "get_place_facts":
            return await self._execute_get_place_facts(step.step_id, args, max_cands, snapshot)
        else:
            raise ValueError(f"Unsupported tool: {step.tool}")

    async def _execute_resolve_place(
        self,
        step_id: str,
        args: dict[str, Any],
        snapshot: Any | None,
    ) -> StepExecutionOutput:
        name = str(args.get("name") or "").strip()
        region_code = args.get("region_code")

        resolved_entry: ToolPlaceRecord | None = None
        for entry in self._catalog:
            matches_name = entry.name == name or name in entry.aliases
            matches_region = region_code is None or entry.region_code == region_code
            if matches_name and matches_region:
                resolved_entry = entry
                break

        if resolved_entry is None:
            # Substring match if exact match fails
            for entry in self._catalog:
                matches_substr = name in entry.name or any(name in alias for alias in entry.aliases)
                matches_region = region_code is None or entry.region_code == region_code
                if matches_substr and matches_region:
                    resolved_entry = entry
                    break

        if resolved_entry is not None:
            cand = ToolPlaceCandidate(
                place_id=resolved_entry.place_id,
                name=resolved_entry.name,
                category_code=resolved_entry.category_code,
                region_code=resolved_entry.region_code,
                address=resolved_entry.address,
                latitude=resolved_entry.latitude,
                longitude=resolved_entry.longitude,
                score=1.0,
            )
            data = {
                "resolved": True,
                "place_id": resolved_entry.place_id,
                "place_ids": [resolved_entry.place_id],
                "name": resolved_entry.name,
                "category_code": resolved_entry.category_code,
                "region_code": resolved_entry.region_code,
                "address": resolved_entry.address,
                "latitude": resolved_entry.latitude,
                "longitude": resolved_entry.longitude,
                "places": [
                    {
                        "place_id": resolved_entry.place_id,
                        "name": resolved_entry.name,
                        "category_code": resolved_entry.category_code,
                        "region_code": resolved_entry.region_code,
                        "address": resolved_entry.address,
                        "latitude": resolved_entry.latitude,
                        "longitude": resolved_entry.longitude,
                    }
                ],
            }
            return StepExecutionOutput(
                step_id=step_id,
                tool="resolve_place",
                data=data,
                candidates=(cand,),
            )

        # Fallback to query name directly if not found in catalog
        place_id = str(args.get("place_id") or f"place-{name}")
        cand = ToolPlaceCandidate(place_id=place_id, name=name, score=0.5)
        data = {
            "resolved": False,
            "place_id": place_id,
            "place_ids": [place_id],
            "name": name,
            "places": [{"place_id": place_id, "name": name}],
        }
        return StepExecutionOutput(
            step_id=step_id,
            tool="resolve_place",
            data=data,
            candidates=(cand,),
        )

    async def _execute_search_places(
        self,
        step_id: str,
        args: dict[str, Any],
        max_candidates: int,
        snapshot: Any | None,
    ) -> StepExecutionOutput:
        query = str(args.get("query") or "").strip()
        category_codes = tuple(args.get("category_codes") or ())
        region_codes = tuple(args.get("region_codes") or ())
        limit = min(int(args.get("limit") or max_candidates), max_candidates)

        cands: list[ToolPlaceCandidate] = []
        query_words = [w for w in query.split() if len(w) > 0]
        for entry in self._catalog:
            if category_codes and entry.category_code not in category_codes:
                continue
            if region_codes and entry.region_code not in region_codes:
                continue

            score = 0.0
            if category_codes and entry.category_code in category_codes:
                score += 0.3
            if region_codes and entry.region_code in region_codes:
                score += 0.2

            if query:
                if query in entry.name or entry.name in query:
                    score += 0.8
                for word in query_words:
                    if word in entry.name:
                        score += 0.5
                    for alias in entry.aliases:
                        if word in alias or alias in word:
                            score += 0.4
                    for concept in entry.concepts:
                        if word.lower() in concept.lower() or concept.lower() in word.lower():
                            score += 0.3
            else:
                score += 0.5

            if score > 0.0 or not query:
                cands.append(
                    ToolPlaceCandidate(
                        place_id=entry.place_id,
                        name=entry.name,
                        category_code=entry.category_code,
                        region_code=entry.region_code,
                        address=entry.address,
                        latitude=entry.latitude,
                        longitude=entry.longitude,
                        score=score,
                    )
                )

        cands.sort(key=lambda c: c.score, reverse=True)
        selected = tuple(cands[:limit])
        place_ids = [c.place_id for c in selected]
        places_data = [
            {
                "place_id": c.place_id,
                "name": c.name,
                "category_code": c.category_code,
                "region_code": c.region_code,
                "address": c.address,
                "latitude": c.latitude,
                "longitude": c.longitude,
                "score": c.score,
            }
            for c in selected
        ]
        data = {
            "place_ids": place_ids,
            "places": places_data,
            "count": len(selected),
        }
        return StepExecutionOutput(
            step_id=step_id,
            tool="search_places",
            data=data,
            candidates=selected,
        )

    async def _execute_similar_places(
        self,
        step_id: str,
        args: dict[str, Any],
        max_candidates: int,
        snapshot: Any | None,
    ) -> StepExecutionOutput:
        ref_id = str(args.get("reference_place_id") or "")
        category_codes = tuple(args.get("category_codes") or ())
        region_codes = tuple(args.get("region_codes") or ())
        limit = min(int(args.get("limit") or max_candidates), max_candidates)

        # Look up reference place concepts and category
        ref_entry: ToolPlaceRecord | None = None
        for entry in self._catalog:
            if entry.place_id == ref_id:
                ref_entry = entry
                break

        cands: list[ToolPlaceCandidate] = []
        for entry in self._catalog:
            if entry.place_id == ref_id:
                # Exclude reference place itself
                continue
            if category_codes and entry.category_code not in category_codes:
                continue
            if region_codes and entry.region_code not in region_codes:
                continue

            similarity = 0.1
            if ref_entry is not None:
                # Category match
                if entry.category_code == ref_entry.category_code:
                    similarity += 0.4
                # Shared concepts
                common_concepts = set(entry.concepts) & set(ref_entry.concepts)
                similarity += len(common_concepts) * 0.3
                # Shared region
                if entry.region_code == ref_entry.region_code:
                    similarity += 0.2

            cands.append(
                ToolPlaceCandidate(
                    place_id=entry.place_id,
                    name=entry.name,
                    category_code=entry.category_code,
                    region_code=entry.region_code,
                    address=entry.address,
                    latitude=entry.latitude,
                    longitude=entry.longitude,
                    score=similarity,
                )
            )

        cands.sort(key=lambda c: c.score, reverse=True)
        selected = tuple(cands[:limit])
        place_ids = [c.place_id for c in selected]
        places_data = [
            {
                "place_id": c.place_id,
                "name": c.name,
                "category_code": c.category_code,
                "region_code": c.region_code,
                "address": c.address,
                "latitude": c.latitude,
                "longitude": c.longitude,
                "score": c.score,
            }
            for c in selected
        ]
        data = {
            "reference_place_id": ref_id,
            "place_ids": place_ids,
            "places": places_data,
            "count": len(selected),
        }
        return StepExecutionOutput(
            step_id=step_id,
            tool="similar_places",
            data=data,
            candidates=selected,
        )

    async def _execute_nearby(
        self,
        step_id: str,
        args: dict[str, Any],
        max_candidates: int,
        snapshot: Any | None,
    ) -> StepExecutionOutput:
        ref_id = args.get("reference_place_id")
        ref_id_str = str(ref_id) if ref_id else None
        lat = args.get("latitude")
        lng = args.get("longitude")
        radius_km = float(args.get("radius_km") or 5.0)
        max_radius_km = float(args.get("max_radius_km") or 20.0)
        effective_radius = min(radius_km, max_radius_km)
        category_codes = tuple(args.get("category_codes") or ())
        region_codes = tuple(args.get("region_codes") or ())
        limit = min(int(args.get("limit") or max_candidates), max_candidates)

        # If reference_place_id is provided, resolve its coordinates
        if ref_id_str is not None and (lat is None or lng is None):
            for entry in self._catalog:
                if entry.place_id == ref_id_str and entry.latitude and entry.longitude:
                    lat = entry.latitude
                    lng = entry.longitude
                    break

        cands: list[ToolPlaceCandidate] = []
        if lat is not None and lng is not None:
            for entry in self._catalog:
                if ref_id_str and entry.place_id == ref_id_str:
                    # Exclude the reference place itself
                    continue
                if category_codes and entry.category_code not in category_codes:
                    continue
                if region_codes and entry.region_code not in region_codes:
                    continue
                if entry.latitude is not None and entry.longitude is not None:
                    dist = haversine_distance_km(lat, lng, entry.latitude, entry.longitude)
                    if dist <= effective_radius:
                        cands.append(
                            ToolPlaceCandidate(
                                place_id=entry.place_id,
                                name=entry.name,
                                category_code=entry.category_code,
                                region_code=entry.region_code,
                                address=entry.address,
                                latitude=entry.latitude,
                                longitude=entry.longitude,
                                score=round(max(0.0, 1.0 - (dist / effective_radius)), 4),
                                distance_km=round(dist, 2),
                            )
                        )

            cands.sort(key=lambda c: c.distance_km if c.distance_km is not None else 999.0)

        selected = tuple(cands[:limit])
        place_ids = [c.place_id for c in selected]
        places_data = [
            {
                "place_id": c.place_id,
                "name": c.name,
                "category_code": c.category_code,
                "region_code": c.region_code,
                "address": c.address,
                "latitude": c.latitude,
                "longitude": c.longitude,
                "distance_km": c.distance_km,
                "score": c.score,
            }
            for c in selected
        ]
        data = {
            "origin": {"reference_place_id": ref_id_str, "latitude": lat, "longitude": lng},
            "radius_km": effective_radius,
            "place_ids": place_ids,
            "places": places_data,
            "count": len(selected),
        }
        return StepExecutionOutput(
            step_id=step_id,
            tool="nearby",
            data=data,
            candidates=selected,
        )

    async def _execute_get_place_facts(
        self,
        step_id: str,
        args: dict[str, Any],
        max_candidates: int,
        snapshot: Any | None,
    ) -> StepExecutionOutput:
        raw_place_ids = args.get("place_ids") or ()
        place_ids: tuple[str, ...]
        if isinstance(raw_place_ids, str):
            place_ids = (raw_place_ids,)
        else:
            place_ids = tuple(str(p) for p in raw_place_ids)

        cands: list[ToolPlaceCandidate] = []
        facts_by_place: dict[str, dict[str, Any]] = {}
        evidence_chunks: list[dict[str, Any]] = []

        catalog_by_id = {entry.place_id: entry for entry in self._catalog}
        for pid in place_ids[:max_candidates]:
            entry = catalog_by_id.get(pid)
            if entry is not None:
                cand = ToolPlaceCandidate(
                    place_id=entry.place_id,
                    name=entry.name,
                    category_code=entry.category_code,
                    region_code=entry.region_code,
                    address=entry.address,
                    latitude=entry.latitude,
                    longitude=entry.longitude,
                    score=1.0,
                )
                cands.append(cand)
                facts_by_place[pid] = {
                    "tier_a": {
                        "name": entry.name,
                        "category_code": entry.category_code,
                        "region_code": entry.region_code,
                        "address": entry.address,
                        "latitude": entry.latitude,
                        "longitude": entry.longitude,
                        "concepts": list(entry.concepts),
                    },
                    "tier_b_chunks": [],
                }
            else:
                facts_by_place[pid] = {"tier_a": {"place_id": pid}, "tier_b_chunks": []}

        # If snapshot connection is available, query description chunks for Tier B facts
        conn = getattr(snapshot, "connection", None)
        if conn is not None:
            with contextlib.suppress(Exception):
                for pid in place_ids[:max_candidates]:
                    query_docs = (
                        "SELECT document_id, normalized_text FROM ai.documents "
                        "WHERE place_id=%s LIMIT 1"
                    )
                    doc_rows = conn.execute(query_docs, (pid,)).fetchall()
                    for doc in doc_rows:
                        doc_id = doc["document_id"]
                        norm_text = doc["normalized_text"]
                        query_chunks = (
                            "SELECT chunk_id, start_offset, end_offset FROM ai.chunks "
                            "WHERE document_id=%s ORDER BY ordinal ASC LIMIT 3"
                        )
                        chunk_rows = conn.execute(
                            query_chunks, (doc_id,)
                        ).fetchall()
                        for c in chunk_rows:
                            start = c["start_offset"]
                            end = c["end_offset"]
                            span = norm_text[start:end]
                            chunk_info = {
                                "place_id": pid,
                                "chunk_id": str(c["chunk_id"]),
                                "start_offset": start,
                                "end_offset": end,
                                "text": span,
                            }
                            evidence_chunks.append(chunk_info)
                            if pid in facts_by_place:
                                facts_by_place[pid]["tier_b_chunks"].append(chunk_info)

        data = {
            "place_ids": list(place_ids[:max_candidates]),
            "facts": facts_by_place,
            "evidence_chunk_count": len(evidence_chunks),
        }
        return StepExecutionOutput(
            step_id=step_id,
            tool="get_place_facts",
            data=data,
            candidates=tuple(cands),
            evidence_chunks=tuple(evidence_chunks),
        )
