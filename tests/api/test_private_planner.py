from fastapi.testclient import TestClient

from onmaru_ai.main import app


def test_planner_rejects_unsigned_calls_before_body_decode() -> None:
    with TestClient(app) as client:
        for endpoint in ("chat", "diary"):
            result = client.post(f"/internal/planner/{endpoint}", content=b"{")
            assert result.status_code == 401


def test_shared_art_is_deterministic_and_contains_no_private_input() -> None:
    from onmaru_ai.planner import shared_art

    scenes = ["개인 이름과 국밥 시장", "기와지붕", "대나무", "밤 성벽"]
    assert shared_art(scenes) == [
        "/api/v1/planner/illustrations/v1/" + name for name in ["market", "hanok", "garden", "gate"]
    ]
    assert len(set(shared_art(["시장"] * 4))) == 4


def test_planner_scopes_and_partial_illustrations() -> None:
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, patch

    from fastapi import FastAPI

    from onmaru_ai.config.secrets import FakeSecretProvider
    from onmaru_ai.planner import install_planner
    from onmaru_ai.security.internal_auth import create_internal_token

    def headers(scope: str) -> dict[str, str]:
        now = datetime.now(UTC) - timedelta(seconds=5)
        token = create_internal_token(
            secret="fake-internal-ai-service-token-current",
            issuer="onmaru-spring",
            subject="spring-api",
            audience="onmaru-ai",
            scope=scope,
            jti="550e8400-e29b-41d4-a716-446655440000",
            issued_at=now,
            expires_at=now + timedelta(seconds=60),
        )
        return {"X-Request-ID": "req-1", "Authorization": f"Bearer {token}"}

    api = FastAPI()
    journey, writer = AsyncMock(), AsyncMock()
    journey.generate.return_value = {
        "orderedRefs": ["bogus", "place:000", "place:000"],
        "narration": "한옥 산책",
    }
    writer.generate.return_value = SimpleNamespace(
        proposal={
            "chapters": [
                {"title": str(i), "scene": f"시장 {i}", "paragraphs": ["가" * 195] * 3}
                for i in range(4)
            ]
        }
    )
    install_planner(
        api, FakeSecretProvider(), journey, writer, {"ONMARU_DIARY_IMAGE_MODEL": "fake"}
    )
    chat = headers("planner.chat:write")
    diary = headers("planner.diary:write")
    with TestClient(api) as client:
        route = "/internal/planner/"
        assert client.post(route + "diary", headers=chat, json={}).status_code == 403
        assert client.post(route + "chat", headers=diary, json={}).status_code == 403
        body = {
            "question": "산책",
            "date": "2027-01-01",
            "history": [],
            "visits": [],
            "candidates": [{"name": "북촌", "category": "HANOK", "address": "서울"}],
        }
        assert client.post(route + "chat", headers=chat, json=body).json()["indices"] == [0]
        journey.generate.return_value["orderedRefs"] = ["bogus"]
        assert client.post(route + "chat", headers=chat, json=body).status_code == 502
        with patch(
            "onmaru_ai.diary_art.Illustrator.paint",
            side_effect=[{"imageData": "a"}, TimeoutError(), {"imageData": "b"}, {}],
        ):
            result = client.post(route + "diary", headers=diary, json={"places": ["북촌"]})
        assert result.status_code == 200
        chapters = result.json()
        assert len(chapters) == 4
        assert [c.get("imageData") for c in chapters] == ["a", None, "b", None]
        assert chapters[1]["imageUrl"].startswith("/api/v1/planner/illustrations/")
