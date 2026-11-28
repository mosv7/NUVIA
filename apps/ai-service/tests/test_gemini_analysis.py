"""Evidence binding and readiness of the remote feedback analysis path."""

import asyncio
import json
from dataclasses import replace

import httpx
import pytest
from test_gemini_generation import configuration

from app.main import create_app
from app.pipelines.gemini_aspects import bind_analysis
from app.schemas.ai import AnalyzeRequest
from app.services.ai import AiService
from app.services.summary_providers import GenerationProvider, generation_config


def aspect(text, sentiment="negative", **kwargs):
    return {
        "text": text,
        "sentiment": sentiment,
        "polarity_confidence": 0.96,
        "aspect_confidence": 0.99,
        **kwargs,
    }


def test_analyze_via_private_api(tmp_path, monkeypatch):
    settings = configuration(tmp_path)
    payload = {
        "texts": [
            {"id": "ar", "text": "🙂 القهوة ممتازة، لكن الخدمة بطيئة."},
            {"id": "en", "text": "coffee was good; later coffee was cold."},
            {"id": "empty", "text": "..."},
        ]
    }
    reply = {
        "items": [
            {"id": "r0", "mentions": [aspect("الخدمة"), aspect("القهوة", "positive")]},
            {
                "id": "r1",
                "mentions": [
                    aspect("coffee", "positive", occurrence=1),
                    aspect("coffee", occurrence=2, aspect_confidence=0.6),
                ],
            },
            {"id": "r2", "mentions": []},
        ]
    }

    def provider(req):
        assert str(req.url).startswith("https://generativelanguage.googleapis.com/")
        body = json.loads(req.content)
        sent = json.loads(body["contents"][0]["parts"][0]["text"])["texts"]
        assert [row["id"] for row in sent] == ["r0", "r1", "r2"]
        assert [row["text"] for row in sent] == [row["text"] for row in payload["texts"]]
        assert body["generationConfig"]["maxOutputTokens"] == settings.analysis_output_tokens
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(reply)}]}}
                ]
            },
        )

    monkeypatch.setattr(
        "app.services.ai.GenerationProvider",
        lambda cfg, op: GenerationProvider(cfg, op, transport=httpx.MockTransport(provider)),
    )

    def local_manifest(*args):
        pytest.fail("Gemini mode opened a local model manifest")

    monkeypatch.setattr("app.services.ai.read_manifest", local_manifest)

    async def run():
        app = create_app(settings)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"X-AI-Service-Token": settings.token},
        ) as client:
            response = await client.post("/api/v1/analyze", json=payload)
            assert response.status_code == 200
            ar, en, empty = response.json()["result"]["items"]
            assert [ar["id"], en["id"], empty["id"]] == ["ar", "en", "empty"]
            assert ar["sentiment"] == "mixed" and ar["mentions"][0]["start"] == 2
            assert ar["contributing_ids"] == ["m0", "m1"]
            assert en["sentiment"] == "positive" and en["excluded_count"] == 1
            assert en["mentions"][1]["start"] == 23
            assert empty["reason"] == "insufficient_evidence"
            assert response.json()["provenance"]["quality_status"] == "baseline"
            reply["items"][0]["mentions"] = [aspect("missing")]
            response = await client.post("/api/v1/analyze", json=payload)
            assert response.status_code == 502
            assert app.state.ai.worker is None

    asyncio.run(run())


@pytest.mark.parametrize(
    "mentions",
    [
        [aspect("cup")],
        [aspect("cup", occurrence=3)],
        [aspect("cup", occurrence=2), aspect("cupboard")],
        [aspect("missing")],
        [aspect("cupboard", polarity_confidence=-0.8)],
        [aspect("cupboard", accepted=True)],
    ],
)
def test_invalid_aspect_output_rejected(mentions):
    request = AnalyzeRequest(texts=[{"id": "a", "text": "cup cupboard"}])
    with pytest.raises(ValueError):
        bind_analysis({"items": [{"id": "r0", "mentions": mentions}]}, request, 0.7)


def test_review_membership_and_profile(tmp_path):
    request = AnalyzeRequest(texts=[{"id": "a", "text": "coffee"}, {"id": "b", "text": "cake"}])
    with pytest.raises(ValueError):
        bind_analysis(
            {"items": [{"id": "r1", "mentions": []}, {"id": "r0", "mentions": []}]}, request, 0.7
        )
    s = replace(configuration(tmp_path), baseline=False)
    profile = generation_config(s, "analyze").profile
    (tmp_path / "acceptance.json").write_text(
        json.dumps(
            {
                "generation_profiles": {
                    profile: {"profile": profile, "passed": True, "reviewed": True}
                }
            }
        )
    )
    assert AiService(s).capabilities()["capabilities"]["analyze"]["quality_accepted"]
    for changed in (
        replace(s, threshold=0.8),
        replace(s, gemini_model="other"),
        replace(s, analysis_output_tokens=1024),
    ):
        assert (
            AiService(changed).capabilities()["capabilities"]["analyze"]["reason"] == "unassessed"
        )
