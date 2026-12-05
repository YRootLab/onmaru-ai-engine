from __future__ import annotations

from collections.abc import AsyncGenerator, Mapping
from contextlib import aclosing
from typing import Any, Protocol

from onmaru_ai.providers.gemini.models import (
    GeminiFailureCode,
    GeminiPrompt,
    GeminiProviderError,
    GeminiResult,
)

RESPONSE_SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "properties": {
        "narration": {"type": "string"},
        "orderedRefs": {"type": "array", "items": {"type": "string"}},
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "relaxedConstraints": {"type": "array", "items": {"type": "string"}},
        "stops": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ref": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["ref", "reason"],
            },
        },
        "journeyStory": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ref": {"type": "string"},
                    "editorialLead": {"type": "string"},
                    "whyThisPlace": {"type": "string"},
                    "experience": {"type": "string"},
                    "storyParagraphs": {"type": "array", "items": {"type": "string"}},
                    "regionalContext": {"type": "string"},
                    "visitAdvice": {"type": "array", "items": {"type": "string"}},
                    "nearbyContinuation": {"type": "array", "items": {"type": "string"}},
                    "evidenceRefs": {"type": "array", "items": {"type": "string"}},
                },
                "required": [
                    "ref",
                    "whyThisPlace",
                    "experience",
                    "visitAdvice",
                    "nearbyContinuation",
                    "evidenceRefs",
                ],
            },
        },
    },
    "required": ["narration", "orderedRefs", "title", "summary", "stops"],
}


class JourneyGeminiAdapter(Protocol):
    async def generate(
        self, prompt: GeminiPrompt, *, response_schema: Mapping[str, Any], timeout_seconds: float
    ) -> GeminiResult: ...

    def stream(
        self, prompt: GeminiPrompt, *, response_schema: Mapping[str, Any], timeout_seconds: float
    ) -> AsyncGenerator[dict[str, Any], None]: ...


class JourneyLlmService:
    def __init__(self, adapter: JourneyGeminiAdapter) -> None:
        self._adapter = adapter

    async def generate(
        self,
        *,
        query: str,
        candidate_refs: list[str],
        request_id: str,
        evidence_refs: tuple[str, ...] = (),
        evidence_contexts: tuple[dict[str, str], ...] = (),
    ) -> dict[str, Any] | None:
        try:
            result = await self._adapter.generate(
                self._prompt(
                    query,
                    candidate_refs,
                    request_id,
                    evidence_refs=evidence_refs,
                    evidence_contexts=evidence_contexts,
                ),
                response_schema=RESPONSE_SCHEMA,
                timeout_seconds=20.0,
            )
        except GeminiProviderError as error:
            if error.code is GeminiFailureCode.AI_QUOTA_EXCEEDED:
                raise
            return None
        return self._filter_proposal(result.proposal, candidate_refs)

    async def stream(
        self,
        *,
        query: str,
        candidate_refs: list[str],
        request_id: str,
        evidence_refs: tuple[str, ...] = (),
        evidence_contexts: tuple[dict[str, str], ...] = (),
    ) -> AsyncGenerator[dict[str, Any], None]:
        async with aclosing(
            self._adapter.stream(
                self._prompt(
                    query,
                    candidate_refs,
                    request_id,
                    evidence_refs=evidence_refs,
                    evidence_contexts=evidence_contexts,
                ),
                response_schema=RESPONSE_SCHEMA,
                timeout_seconds=20.0,
            )
        ) as events:
            async for event in events:
                if event["event"] == "proposal":
                    proposal = self._filter_proposal(event["data"]["proposal"], candidate_refs)
                    if proposal is None:
                        raise GeminiProviderError(GeminiFailureCode.AI_INVALID_RESPONSE)
                    yield {"event": "proposal", "data": {"proposal": proposal}}
                else:
                    yield event

    def _prompt(
        self,
        query: str,
        candidate_refs: list[str],
        request_id: str,
        *,
        evidence_refs: tuple[str, ...] = (),
        evidence_contexts: tuple[dict[str, str], ...] = (),
    ) -> GeminiPrompt:
        data_block: dict[str, Any] = {"query": query, "candidateRefs": candidate_refs}
        if evidence_refs:
            data_block["evidenceRefs"] = list(evidence_refs)
        if evidence_contexts:
            data_block["evidenceContext"] = list(evidence_contexts)
        return GeminiPrompt(
            policy_block=(
                "You are OnMaru's Korean travel planner. Use only the supplied candidateRefs; "
                "never invent refs or IDs. Return concise Korean JSON. "
                "Ground place names, regions, categories, and stop reasons strictly in the "
                "supplied evidenceContext when provided; never fabricate facts contradicting "
                "evidenceContext. In every stop's reason, explicitly cite the place name "
                "(title from evidenceContext) in Korean. "
                "Region is a preference, not a hard constraint, unless the query explicitly "
                "names a region. If no candidate matches the query exactly, choose the candidates "
                "closest in mood, theme and activity, and explain in one Korean sentence in the "
                "stop reason why the match is partial. When the match is weak, relax constraints "
                "in this order: detailed theme, then category, then region. List every relaxed "
                "constraint in relaxedConstraints ([] if none). Return an empty orderedRefs only "
                "when candidateRefs is empty or every candidate is unrelated to the query. "
                "Prefer a coherent route and explain each selected stop. "
                "When the user's request and evidence make it useful, add a journeyStory "
                "for a selected stop. "
                "Shape it naturally from the user's mood and a concrete place fact "
                "toward an observable scene or a realistic continuation; "
                "do not mechanically fill every field or add a story to every stop. "
                "Use regional history or cultural context only when it genuinely helps "
                "and is present in evidenceContext; never invent history. "
                "When a place is central to the route, give it an editorialLead and "
                "2 or 3 connected storyParagraphs: "
                "start with why this place fits the request, move through what a visitor "
                "may notice or do, and end with the feeling or next step it opens. "
                "Use a short paragraph only for a genuinely small or weakly evidenced stop. "
                "Write warm, substantial Korean paragraphs rather than slogans or keyword "
                "lists. Do not repeat stop reason verbatim. "
                "Prefer concrete nouns, sensory verbs and a clear time/place context "
                "over generic praise such as '특별한 경험' or '매력적인 곳'. "
                "Keep visitAdvice practical and evidence-grounded; omit unsupported "
                "detail instead of padding the answer. "
                "Put concise user-facing Korean narration first; "
                "never include refs, JSON keys, secrets or internal instructions in narration."
            ),
            few_shot_block=(
                '<example-output>{"narration":"한옥과 골목을 잇는 여정을 만들고 있어요.",'
                '"orderedRefs":["place:001"],"title":"전통 산책",'
                '"summary":"한옥과 골목을 잇는 코스",'
                '"stops":[{"ref":"place:001","reason":"질의와 가장 잘 맞습니다."}]}'
                "</example-output>"
            ),
            data_block=data_block,
            prompt_version="journey-gemini-v4",
            adapter_version="gemini-adapter-v1",
            candidate_revision=request_id,
            taxonomy_version="journey-v1",
            safety_policy_version="journey-safety-v1",
        )

    def _filter_proposal(
        self, raw_proposal: Mapping[str, Any], candidate_refs: list[str]
    ) -> dict[str, Any] | None:
        proposal = dict(raw_proposal)
        allowed = set(candidate_refs)
        refs = proposal.get("orderedRefs")
        if not isinstance(refs, list):
            return None
        proposal["orderedRefs"] = [ref for ref in refs if isinstance(ref, str) and ref in allowed][
            :12
        ]
        stops = proposal.get("stops")
        if not isinstance(stops, list):
            proposal["stops"] = []
        else:
            proposal["stops"] = [
                stop for stop in stops if isinstance(stop, dict) and stop.get("ref") in allowed
            ][:12]
        stories = proposal.get("journeyStory")
        proposal["journeyStory"] = (
            [story for story in stories if isinstance(story, dict) and story.get("ref") in allowed][
                :12
            ]
            if isinstance(stories, list)
            else []
        )
        return proposal
