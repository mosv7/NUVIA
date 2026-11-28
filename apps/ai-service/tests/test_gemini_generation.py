"""Gemini routing through the private API using synthetic inputs and a mock transport."""

import asyncio
import json
from dataclasses import replace

import httpx
import pytest

from app.core.settings import Settings
from app.main import create_app
from app.services.ai import AiService
from app.services.summary_providers import GenerationProvider, generation_config

EVIDENCE = {"texts": [{"id": "sample", "text": "Good coffee."}], "locale": "en"}
CLAIM = {"text": "Good coffee.", "citations": [{"id": "sample", "quote": "Good coffee."}]}
CASES = [
    (
        "answers",
        {**EVIDENCE, "question": "What was good?"},
        {"status": "answered", "items": [CLAIM]},
    ),
    ("reports", EVIDENCE, {"strengths": [CLAIM], "problems": [], "suggested_actions": []}),
    (
        "survey-suggestions",
        {"industry": "Cafe", "objective": "Improve coffee", "locale": "en"},
        {
            "questions": [
                {"text": f"How was the {item}?", "type": "text"}
                for item in ("coffee", "queue", "menu", "seating", "service")
            ]
        },
    ),
]


def configuration(root):
    return Settings(
        token="s" * 32,
        model_root=str(root),
        baseline=True,
        generation_provider="gemini",
        assistant_provider="gemini",
        summary_provider="gemini",
        gemini_api_key="private-test-key",
        gemini_model="gemini-test",
    )


def test_selector_and_independent_overrides(monkeypatch):
    monkeypatch.setenv("NODE_ENV", "production")
    monkeypatch.setenv("AI_GENERATION_PROVIDER", "gemini")
    monkeypatch.delenv("AI_SUMMARY_PROVIDER", raising=False)
    monkeypatch.delenv("AI_ASSISTANT_PROVIDER", raising=False)
    selected = Settings.load()
    assert (
        selected.generation_provider
        == selected.summary_provider
        == selected.assistant_provider
        == "gemini"
    )
    monkeypatch.setenv("AI_SUMMARY_PROVIDER", "disabled")
    monkeypatch.setenv("AI_ASSISTANT_PROVIDER", "groq")
    selected = Settings.load()
    assert selected.summary_provider == "disabled"
    assert selected.assistant_provider == "groq"
    monkeypatch.setenv("AI_GENERATION_PROVIDER", "unknown")
    with pytest.raises(ValueError):
        Settings.load()


def test_capabilities_keep_quality_operation_specific(tmp_path):
    settings = replace(configuration(tmp_path), baseline=False)
    profile = generation_config(settings, "reports").profile
    (tmp_path / "acceptance.json").write_text(
        json.dumps(
            {
                "generation_profiles": {
                    profile: {"profile": profile, "passed": True, "reviewed": True}
                }
            }
        )
    )
    caps = AiService(settings).capabilities()["capabilities"]
    assert caps["reports"]["quality_status"] == "accepted"
    assert caps["survey-suggestions"]["reason"] == caps["summaries"]["reason"] == "unassessed"
    assert caps["answers"]["quality_status"] == "baseline"
    assert caps["analyze"]["reason"] == "unassessed"
    changed = AiService(replace(settings, gemini_model="another")).capabilities()["capabilities"]
    assert changed["reports"]["reason"] == "unassessed"
    missing = AiService(replace(settings, gemini_api_key="")).capabilities()["capabilities"]
    assert all(
        missing[op]["reason"] == "service_not_configured"
        for op in ("analyze", "answers", "reports", "survey-suggestions", "summaries")
    )
    assert "private-test-key" not in repr(settings.local_runtime())


@pytest.mark.parametrize(("operation", "payload", "result"), CASES)
def test_private_routes_validate_gemini_results(tmp_path, monkeypatch, operation, payload, result):
    settings = configuration(tmp_path)
    response_status = 200
    returned = result

    def handle(request):
        assert (
            str(request.url)
            == "https://generativelanguage.googleapis.com/v1beta/models/gemini-test:generateContent"
        )
        assert request.headers["x-goog-api-key"] == "private-test-key"
        body = json.loads(request.content)
        assert operation in body["systemInstruction"]["parts"][0]["text"]
        data = json.loads(body["contents"][0]["parts"][0]["text"])
        assert all(data[k] == v for k, v in payload.items())
        return httpx.Response(
            response_status,
            json={
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(returned)}]}}
                ]
            },
        )

    monkeypatch.setattr(
        "app.services.ai.GenerationProvider",
        lambda cfg, op: GenerationProvider(cfg, op, transport=httpx.MockTransport(handle)),
    )

    async def run():
        nonlocal response_status, returned
        app = create_app(settings)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"X-AI-Service-Token": settings.token},
        ) as client:
            path = "/api/v1/" + operation
            response = await client.post(path, json=payload)
            assert response.status_code == 200
            assert response.json()["result"] == result
            provenance = response.json()["provenance"]
            assert provenance["models"][0].startswith("gemini.")
            assert provenance["quality_status"] == "baseline" and not provenance["quality_accepted"]
            # Valid JSON with unsupported claims or a short question list must be rejected.
            returned = json.loads(json.dumps(result).replace("Good coffee.", "Invented coffee."))
            if operation == "survey-suggestions":
                returned["questions"].pop()
            response = await client.post(path, json=payload)
            assert "invalid_model_output" in response.text
            response_status = 429
            response = await client.post(path, json=payload)
            assert "model_busy" in response.text
            assert app.state.ai.worker is None

    asyncio.run(run())
