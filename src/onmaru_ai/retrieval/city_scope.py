"""City-level retrieval scope.

The corpus only stores a province code (e.g. KR-47), so a city request such as 경주 would otherwise
return the whole province (안동, 영주...). When the approved region is a city-level code
(kr-datalab-NNNNN), the city name from the user's sentence is turned into an address pattern
("% 경주시 %") that lexical and dense SQL both apply. If the scoped search finds nothing, the caller
retries without it.
"""
# ruff: noqa: E501

from __future__ import annotations

import re
from contextvars import ContextVar
from typing import Any

CITY_SCOPE: ContextVar[str | None] = ContextVar("onmaru_city_scope", default=None)

_CITY_CODE = re.compile(r"^kr-(?:datalab-\d{5}|\d{2}-[a-z]+)$", re.IGNORECASE)
_PARTICLES = re.compile(r"(에서|으로|로|쪽|근처|주변|부근|일대|에|의|은|는|이|가|을|를|도|만|여행)$")
_WORD = re.compile(r"[가-힣]{2,6}")


def _tokens(text: str) -> list[str]:
    out: list[str] = []
    for word in _WORD.findall(text or ""):
        stem = word
        for _ in range(2):
            stem = _PARTICLES.sub("", stem)
        stem = re.sub(r"(시|군|구)$", "", stem)
        if 2 <= len(stem) <= 4 and stem not in out:
            out.append(stem)
    return out[:8]


def resolve_city_pattern(region_codes: Any, semantic_query: str | None, connection: Any, revision: str) -> str | None:
    """Return a LIKE pattern for the requested city, or None when not a city-level request."""
    codes = [str(c) for c in (region_codes or ())]
    if connection is None or not any(_CITY_CODE.match(c) for c in codes):
        return None
    for token in _tokens(semantic_query or ""):
        for suffix in ("시", "군"):
            pattern = f"% {token}{suffix} %"
            try:
                row = connection.execute(
                    """SELECT count(DISTINCT source_id) AS n FROM ai.documents
                        WHERE revision_id=%s AND eligibility_status='PUBLIC' AND normalized_text LIKE %s""",
                    (revision, pattern),
                ).fetchone()
            except Exception:  # noqa: BLE001
                return None
            if row and int(row["n"]) >= 3:
                return pattern
    return None
