from typing import Any

import pytest
from pydantic import ValidationError

from onmaru_ai.api.content_localization import LocalizationRequest, verified_translations

KEY = "a" * 64


def test_translation_rejects_new_numbers_hangul_and_unknown_keys() -> None:
    source = {KEY: "서울 40-3"}
    assert verified_translations(source, {KEY: "Seoul 40-3", "unknown": "injected"}) == {
        KEY: "Seoul 40-3"
    }
    assert verified_translations(source, {KEY: "Seoul 41-3"}) == {}
    assert verified_translations(source, {KEY: "서울 40-3"}) == {}
    assert verified_translations(source, {"unknown": "Seoul 40-3"}) == {}
    assert verified_translations({KEY: "서울"}, {KEY: "Seoul 999"}) == {}
    assert verified_translations({KEY: "서울"}, {KEY: "<b>Seoul</b>"}) == {}


def test_request_enforces_material_budget_and_keys() -> None:
    assert LocalizationRequest(locale="en", texts={KEY: "서울"}).locale == "en"
    with pytest.raises(ValidationError):
        LocalizationRequest(locale="en", texts={"bad-key": "서울"})
    with pytest.raises(ValidationError):
        LocalizationRequest(locale="en", texts={format(i, "064x"): "x" * 3000 for i in range(9)})


@pytest.mark.parametrize(("locale", "name"), [("en", "Seoul"), ("ja", "ソウル"), ("zh", "首尔")])
def test_internal_route_requires_localization_scope_and_returns_only_input_keys(
    locale: str, name: str
) -> None:
    import asyncio
    import json
    from datetime import UTC, datetime, timedelta

    import httpx
    from fastapi import FastAPI

    from onmaru_ai.api.content_localization import install_content_localization
    from onmaru_ai.config.secrets import FakeSecretProvider
    from onmaru_ai.security.internal_auth import create_internal_token

    calls: list[dict[str, Any]] = []

    def upstream(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": json.dumps({KEY: name, "extra": "discard"})}]
                        }
                    }
                ]
            },
        )

    async def run() -> None:
        app = FastAPI()
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as model:
            install_content_localization(app, FakeSecretProvider(), model)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://ai"
            ) as client:
                body = {"locale": locale, "texts": {KEY: "서울"}}
                unauth = await client.post("/internal/v1/content/localize", json=body)
                assert unauth.status_code == 401
                now = datetime.now(UTC) - timedelta(seconds=2)

                def token(scope: str) -> str:
                    return create_internal_token(
                        secret="fake-internal-ai-service-token-current",
                        issuer="onmaru-spring",
                        subject="spring-api",
                        audience="onmaru-ai",
                        scope=scope,
                        issued_at=now,
                        expires_at=now + timedelta(seconds=60),
                    )

                denied = await client.post(
                    "/internal/v1/content/localize",
                    json=body,
                    headers={"Authorization": "Bearer " + token("journey.plan:write")},
                )
                assert denied.status_code == 403
                assert not calls
                translated = await client.post(
                    "/internal/v1/content/localize",
                    json=body,
                    headers={"Authorization": "Bearer " + token("content.localize:write")},
                )
                assert translated.status_code == 200
                assert translated.json()["texts"] == {KEY: name}
                assert translated.json()["locale"] == locale
                assert "tools" not in calls[0]

    asyncio.run(run())


def test_bilingual_name_can_drop_duplicated_numerals_but_never_change_them() -> None:
    assert verified_translations({KEY: "한옥 201(Hanok 201)"}, {KEY: "Hanok 201"}) == {
        KEY: "Hanok 201"
    }
    assert verified_translations({KEY: "한옥 201(Hanok 201)"}, {KEY: "Hanok 202"}) == {}
    assert verified_translations({KEY: "주소 40-3"}, {KEY: "Address 40"}) == {}


def test_english_addresses_may_reorder_but_not_change_numeric_values() -> None:
    source = {KEY: "경상남도 거제시 읍내로 66 2층"}
    assert verified_translations(source, {KEY: "2F, 66 Eumnae-ro, Geoje-si, Gyeongsangnam-do"})
    assert not verified_translations(source, {KEY: "3F, 66 Eumnae-ro, Geoje-si"})


def test_month_names_preserve_source_month_and_date_values() -> None:
    assert verified_translations({KEY: "11월의 발자국"}, {KEY: "November Footprints"})
    assert not verified_translations({KEY: "11월의 발자국"}, {KEY: "December Footprints"})
    assert verified_translations({KEY: "2026년 12월 30일"}, {KEY: "December 30, 2026"})


def test_repair_uses_only_original_text_and_keeps_the_same_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    import httpx
    from fastapi import FastAPI

    from onmaru_ai.api import content_localization as module
    from onmaru_ai.config.secrets import FakeSecretProvider

    calls: list[dict[str, Any]] = []

    async def generate(**kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        calls.append(kwargs)
        return ({KEY: "Seoul 999" if len(calls) == 1 else "Seoul"}, {})

    monkeypatch.setattr(module, "_call_gemini", generate)
    monkeypatch.setattr(module, "validate_internal_token", lambda *_args, **_kwargs: None)

    async def run() -> None:
        app = FastAPI()
        async with httpx.AsyncClient() as upstream:
            module.install_content_localization(app, FakeSecretProvider(), upstream)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://ai"
            ) as client:
                response = await client.post(
                    "/internal/v1/content/localize", json={"locale": "en", "texts": {KEY: "서울"}}
                )
                assert response.json()["status"] == "COMPLETE"
                assert response.json()["texts"] == {KEY: "Seoul"}
                assert len(calls) == 2
                assert calls[1]["material"] == {"texts": {KEY: "서울"}}
                assert "999" not in str(calls[1]["material"])
                assert calls[1]["grounding"] is False

    asyncio.run(run())
