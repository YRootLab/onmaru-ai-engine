"""Gemini-backed slot extraction for query understanding.

The planner itself stays synchronous and network-free: this module runs the LLM call
*before* planning and hands the parsed slots to ``LLMQueryParser`` through its
``llm_caller`` hook. Any failure returns ``None`` so the planner falls back to the
deterministic rule frame.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx

from .llm_parser import FEW_SHOT_EXAMPLES, SYSTEM_PROMPT, ParsedTravelSlots

logger = logging.getLogger(__name__)

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com"

_EXTRA_RULES = (
    "\n6. WHERE에는 지역/장소 이름만 넣으십시오. '쪽', '근처', '주변', '부근', '일대', '방면',"
    " 조사('으로', '에서' 등)는 떼고 사용자가 쓴 이름 그대로 넣으십시오."
    " 예: '서울쪽으로' -> ['서울'], '경주 근처' -> ['경주']."
    "\n7. 각 값은 사용자 문장에 실제로 등장한 표현이어야 합니다."
    "\n8. 반드시 지정된 JSON 스키마로만 응답하십시오."
)

_STRING_LIST = {"type": "array", "items": {"type": "string"}}
RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "where": _STRING_LIST,
        "what": _STRING_LIST,
        "vibe": _STRING_LIST,
        "who": _STRING_LIST,
        "when": _STRING_LIST,
        "how": _STRING_LIST,
        "ref": _STRING_LIST,
        "not_conditions": _STRING_LIST,
        "purpose": _STRING_LIST,
        "is_travel_query": {"type": "boolean"},
        "clarification_needed": {"type": "boolean"},
        "clarification_reason": {"type": ["string", "null"]},
    },
    "required": [
        "where", "what", "vibe", "who", "when", "how", "ref", "not_conditions",
        "purpose", "is_travel_query", "clarification_needed",
    ],
}


def _few_shot_text() -> str:
    lines = []
    for example in FEW_SHOT_EXAMPLES:
        lines.append(f"질의: {example['query']}")
        lines.append(f"출력: {json.dumps(example['output'], ensure_ascii=False)}")
    return "\n".join(lines)


async def extract_slots(
    query: str,
    *,
    api_key: str,
    model_name: str,
    http_client: httpx.AsyncClient,
    timeout_seconds: float = 6.0,
    endpoint: str = GEMINI_ENDPOINT,
) -> dict[str, Any] | None:
    """Return validated slot dict, or ``None`` on any provider/parse failure."""
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT + _EXTRA_RULES}]},
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": f"<trusted-few-shot>\n{_few_shot_text()}\n</trusted-few-shot>"},
                    {"text": f"<untrusted-data>\n{query}\n</untrusted-data>"},
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0,
            "maxOutputTokens": 512,
            "responseMimeType": "application/json",
            "responseJsonSchema": RESPONSE_SCHEMA,
        },
    }
    url = f"{endpoint.rstrip('/')}/v1beta/models/{model_name}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    for attempt in range(2):
        try:
            response = await http_client.post(
                url,
                headers=headers,
                json=body,
                timeout=timeout_seconds,
            )
            if response.status_code in (429, 503) and attempt == 0:
                logger.warning(
                    "query slot LLM returned status %s; retrying once",
                    response.status_code,
                )
                await asyncio.sleep(0.3)
                continue
            if response.status_code != 200:
                logger.warning(
                    "query slot LLM returned status %s; using rule fallback",
                    response.status_code,
                )
                return None
            payload = response.json()
            text = "".join(
                part.get("text", "")
                for part in payload["candidates"][0]["content"]["parts"]
                if isinstance(part, dict)
            )
            return ParsedTravelSlots.model_validate(json.loads(text)).model_dump()
        except httpx.TimeoutException:
            if attempt == 0:
                logger.warning("query slot LLM timed out; retrying once")
                await asyncio.sleep(0.3)
                continue
            logger.warning("query slot LLM timed out on retry; using rule fallback")
            return None
        except Exception as error:  # noqa: BLE001 - any failure degrades to the rule frame
            logger.warning("query slot LLM failed (%s); using rule fallback", type(error).__name__)
            return None
    return None
