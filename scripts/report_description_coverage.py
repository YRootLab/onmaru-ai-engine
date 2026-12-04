#!/usr/bin/env python3
"""Report place description coverage and chunk statistics (Issue #130)."""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CategoryCoverage:
    category: str
    total: int
    with_description: int
    coverage_rate: float


@dataclass(frozen=True)
class DescriptionCoverageStats:
    total_places: int
    places_with_detail_overview: int
    places_with_version_overview: int
    places_with_any_description: int
    overall_coverage_rate: float
    avg_description_length: float
    categories: list[CategoryCoverage]
    regions: dict[str, int]


def analyze_catalog_items(records: list[dict[str, Any]]) -> DescriptionCoverageStats:
    total_places = len(records)
    if total_places == 0:
        return DescriptionCoverageStats(
            total_places=0,
            places_with_detail_overview=0,
            places_with_version_overview=0,
            places_with_any_description=0,
            overall_coverage_rate=0.0,
            avg_description_length=0.0,
            categories=[],
            regions={},
        )

    with_detail = 0
    with_version = 0
    with_any = 0
    desc_lengths: list[int] = []

    cat_totals: Counter[str] = Counter()
    cat_with_desc: Counter[str] = Counter()
    region_counts: Counter[str] = Counter()

    for r in records:
        category = str(r.get("category") or r.get("category_code") or "UNKNOWN")
        cat_totals[category] += 1

        region = str(r.get("region_code") or r.get("regionName") or "KR-11")
        region_counts[region] += 1

        detail_ov = str(r.get("detail_overview") or "").strip()
        version_ov = str(r.get("version_overview") or "").strip()
        summary = str(r.get("summary") or "").strip()
        desc = str(r.get("description") or "").strip()
        body = str(r.get("body") or "").strip()

        has_detail = bool(detail_ov)
        has_version = bool(version_ov)

        addr = str(r.get("address") or "").strip()
        has_other_desc = bool(
            desc
            or (summary and summary != addr)
            or (body and addr and body != addr and body != f"위치: {addr}")
        )

        has_any_desc = has_detail or has_version or has_other_desc

        if has_detail:
            with_detail += 1
        if has_version:
            with_version += 1
        if has_any_desc:
            with_any += 1
            cat_with_desc[category] += 1

            combined_desc = " ".join(
                part for part in [detail_ov, version_ov, desc, summary] if part and part != addr
            )
            desc_lengths.append(len(combined_desc))

    avg_len = sum(desc_lengths) / len(desc_lengths) if desc_lengths else 0.0
    overall_rate = (with_any / total_places) * 100.0 if total_places else 0.0

    categories = [
        CategoryCoverage(
            category=cat,
            total=cat_totals[cat],
            with_description=cat_with_desc[cat],
            coverage_rate=round((cat_with_desc[cat] / cat_totals[cat]) * 100.0, 1),
        )
        for cat in sorted(cat_totals.keys())
    ]

    return DescriptionCoverageStats(
        total_places=total_places,
        places_with_detail_overview=with_detail,
        places_with_version_overview=with_version,
        places_with_any_description=with_any,
        overall_coverage_rate=round(overall_rate, 2),
        avg_description_length=round(avg_len, 1),
        categories=categories,
        regions=dict(region_counts),
    )


def generate_coverage_markdown(stats: DescriptionCoverageStats) -> str:
    det_pct = round((stats.places_with_detail_overview / max(1, stats.total_places)) * 100, 1)
    ver_pct = round((stats.places_with_version_overview / max(1, stats.total_places)) * 100, 1)

    d_cnt = f"{stats.places_with_detail_overview:,}"
    v_cnt = f"{stats.places_with_version_overview:,}"

    lines = [
        "# AI-RAG 장소 설명 원문 보유율 및 코퍼스 리포트 (Issue #130)",
        "",
        "**측정 일자**: 2026-11-30  ",
        f"**전체 장소 수**: {stats.total_places:,}개  ",
        f"**설명 보유 장소**: {stats.places_with_any_description:,}개 "
        f"({stats.overall_coverage_rate}%)  ",
        f"**평균 설명 길이**: {stats.avg_description_length}자  ",
        "",
        "---",
        "",
        "## 1. 개요 및 측정 목적",
        "",
        "장소의 분위기(고즈넉한, 아늑한 등) 및 세부 맥락 질문을 구별하기 위해,",
        "카탈로그 및 TourAPI 원천 설명 데이터의 적재 현황과 청크 분할 가능성을 측정합니다.",
        "수집된 원문 텍스트는 `ai.documents.normalized_text` 및 `ai.chunks`로 분할되어 "
        "**근거 등급 B(원문 구간)** 로 활용됩니다.",
        "",
        "---",
        "",
        "## 2. 원천별 설명 보유 현황",
        "",
        "| 원천 구분 | 보유 장소 수 | 전체 대비 비율 |",
        "| :--- | :---: | :---: |",
        f"| TourAPI 상세 개요 (`detail_overview`) | {d_cnt} | {det_pct}% |",
        f"| 카탈로그 버전 개요 (`version_overview`) | {v_cnt} | {ver_pct}% |",
        f"| **전체 유효 설명 보유** | **{stats.places_with_any_description:,}** | "
        f"**{stats.overall_coverage_rate}%** |",
        "",
        "---",
        "",
        "## 3. 카테고리별 설명 보유율",
        "",
        "| 카테고리 코드 | 총 장소 수 | 설명 보유 수 | 보유율 |",
        "| :--- | :---: | :---: | :---: |",
    ]

    for cat in stats.categories:
        row_str = (
            f"| `{cat.category}` | {cat.total:,} | "
            f"{cat.with_description:,} | {cat.coverage_rate}% |"
        )
        lines.append(row_str)

    lines.extend([
        "",
        "---",
        "",
        "## 4. 근거 등급 체계 및 코퍼스 반영 계획",
        "",
        "1. **근거 등급 C (편집 승인 사실)**:",
        "   - `ai.reviewed_facts`의 승인 사실.",
        "   - 모든 유형의 정성적·역사적 주장 허용.",
        "2. **근거 등급 B (원문 구간 사실)**:",
        "   - `ai.chunks` 원문 구간 일치 검증을 통과한 원문 텍스트.",
        "   - 장소 특징, 현장 경험 주장(`FEATURE`, `EXPERIENCE`, `CANONICAL_VALUE`) 허용.",
        "   - 주석 없는 고난도 역사적 계통 주장은 제외.",
        "3. **근거 등급 A (카탈로그 기본 사실)**:",
        "   - 설명이 없는 장소에 대한 fallback.",
        "   - 장소명, 정형 주소, 카테고리 등 검증된 메타데이터 주장만 허용.",
    ])

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate description coverage report")
    parser.add_argument("--dsn", default=os.getenv("ONMARU_PG_DSN"))
    parser.add_argument("--catalog-jsonl", type=Path)
    parser.add_argument("--places-json", type=Path, default=Path("data/seed/places_1080.json"))
    parser.add_argument(
        "--output-json",
        type=Path,
        default=Path("evals/reports/place-description-coverage-report.json"),
    )
    parser.add_argument(
        "--output-md",
        type=Path,
        default=Path("evals/reports/place-description-coverage-report.md"),
    )
    args = parser.parse_args()

    records: list[dict[str, Any]] = []

    if args.dsn:
        try:
            import psycopg
            from psycopg.rows import dict_row

            with (
                psycopg.connect(args.dsn, row_factory=dict_row) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """SELECT p.public_id, p.name, p.category, p.address,
                              COALESCE(v.region_code, '') AS region_code,
                              COALESCE(v.overview, '') AS version_overview,
                              COALESCE(s.payload->>'overview', '') AS detail_overview
                         FROM place p
                         LEFT JOIN place_version v ON v.place_id = p.id
                         LEFT JOIN place_snapshot s ON s.place_id = p.id"""
                )
                records = list(cur.fetchall())
        except Exception as e:
            logger.warning("Could not connect to PostgreSQL via DSN: %s", e)

    if not records and args.catalog_jsonl and args.catalog_jsonl.exists():
        with args.catalog_jsonl.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    with contextlib.suppress(Exception):
                        records.append(json.loads(line))

    if not records and args.places_json and args.places_json.exists():
        with args.places_json.open(encoding="utf-8") as f:
            loaded = json.load(f)
            if isinstance(loaded, list):
                records = loaded

    stats = analyze_catalog_items(records)
    md_content = generate_coverage_markdown(stats)

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(asdict(stats), indent=2, ensure_ascii=False))

    args.output_md.parent.mkdir(parents=True, exist_ok=True)
    args.output_md.write_text(md_content, encoding="utf-8")

    covered = f"{stats.places_with_any_description}/{stats.total_places}"
    print(f"Coverage report generated: {args.output_md} ({covered} places)")


if __name__ == "__main__":
    main()
