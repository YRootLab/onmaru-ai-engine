"""Deterministic LLM cassette recording and playback system (Issue #122).

Enforces:
- PR CI: PLAYBACK_ONLY (deterministic replay, zero network LLM flakiness).
- Nightly: RECORD_UPDATE (live execution updating recorded cassette).
- Hash key: sha256(prompt_version, model, schema_version, normalized_input).
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Literal

logger = logging.getLogger(__name__)

CassetteMode = Literal["PLAYBACK_ONLY", "RECORD_UPDATE", "RECORD_OR_PLAY"]


def compute_llm_cache_key(
    prompt_version: str,
    model: str,
    schema_version: str,
    input_payload: Any,
) -> str:
    """Computes a deterministic sha256 cache key for an LLM call."""
    # Encode field boundaries, including ':' in version/model identifiers.
    # Legacy delimiter keys must be re-recorded; never fall back to ambiguous keys.
    raw = json.dumps(
        [prompt_version, model, schema_version, input_payload],
        sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class LLMRecorder:
    """Manages recording and replaying LLM responses deterministically."""

    def __init__(
        self,
        cassette_path: str | Path | None = None,
        mode: CassetteMode = "PLAYBACK_ONLY",
    ) -> None:
        if cassette_path is None:
            self._cassette_path = (
                Path(__file__).parents[5] / "evals" / "cassettes" / "llm_recordings.json"
            )
        else:
            self._cassette_path = Path(cassette_path)

        self.mode: CassetteMode = mode
        self._cassette: dict[str, dict[str, Any]] = {}
        self._dirty: bool = False
        self._load_cassette()

    def _load_cassette(self) -> None:
        if self._cassette_path.exists():
            try:
                data = json.loads(self._cassette_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._cassette = data.get("recordings", data)
            except Exception as err:
                logger.warning(f"Failed to load cassette from {self._cassette_path}: {err}")
                self._cassette = {}
        else:
            self._cassette = {}

    def get_response(
        self,
        prompt_version: str,
        model: str,
        schema_version: str,
        input_payload: Any,
    ) -> dict[str, Any] | None:
        """Retrieve recorded response if available."""
        key = compute_llm_cache_key(prompt_version, model, schema_version, input_payload)
        record = self._cassette.get(key)
        if record is not None:
            response = record["response"]
            if not isinstance(response, dict):
                raise ValueError("Cassette response must be an object")
            return copy.deepcopy(response)

        if self.mode == "PLAYBACK_ONLY":
            raise KeyError(f"Missing playback response: {key}")
        return None

    def record_response(
        self,
        prompt_version: str,
        model: str,
        schema_version: str,
        input_payload: Any,
        response: dict[str, Any],
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Record an LLM response under its deterministic cache key."""
        if self.mode == "PLAYBACK_ONLY":
            raise PermissionError("PLAYBACK_ONLY cassettes cannot record responses")
        key = compute_llm_cache_key(prompt_version, model, schema_version, input_payload)
        self._cassette[key] = {
            "key": key,
            "promptVersion": prompt_version,
            "model": model,
            "schemaVersion": schema_version,
            "response": copy.deepcopy(response),
            "metadata": copy.deepcopy(metadata or {}),
        }
        self._dirty = True
        return key

    def save(self) -> None:
        """Persist cassette file to disk if modified."""
        if not self._dirty:
            return
        self._cassette_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schemaVersion": "llm-cassette.v1",
            "recordCount": len(self._cassette),
            "recordings": self._cassette,
        }
        self._cassette_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        self._dirty = False
