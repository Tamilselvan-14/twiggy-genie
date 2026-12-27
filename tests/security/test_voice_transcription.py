"""Tests for voice transcription endpoint with Gemini and Groq Whisper fallback."""
from types import SimpleNamespace
import httpx
from fastapi.testclient import TestClient

from backend.app.main import app


def _auth_headers(client: TestClient) -> dict:
    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Chennai", "budget": 500},
    ).raise_for_status().json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def test_voice_transcription_falls_back_to_groq_whisper_on_gemini_429(monkeypatch):
    from backend.app.api import features

    async def fail_gemini(*args, **kwargs):
        raise RuntimeError("429 Too Many Requests")

    async def fake_post(self, url, headers, data, files):
        assert url == "https://api.groq.com/openai/v1/audio/transcriptions"
        assert data["model"] == "whisper-large-v3-turbo"
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"text": "Order masala dosa under 200"},
        )

    monkeypatch.setattr(
        features,
        "get_settings",
        lambda: SimpleNamespace(
            LLM_PROVIDER="gemini",
            effective_gemini_api_key="gemini-fake",
            GEMINI_MODEL="gemini-3.5-flash-lite",
            GROQ_API_KEY="gsk_fake",
            GROQ_FALLBACK=True,
        ),
    )
    monkeypatch.setattr(features, "_transcribe_with_gemini", fail_gemini)
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    with TestClient(app) as client:
        resp = client.post(
            "/api/voice/transcribe",
            headers=_auth_headers(client),
            files={"file": ("voice.wav", b"RIFF0000WAVEfmt ", "audio/wav")},
        )
    assert resp.status_code == 200
    assert resp.json()["text"] == "Order masala dosa under 200"
    assert resp.json()["provider"] == "groq"


def test_voice_transcription_uses_groq_when_primary(monkeypatch):
    from backend.app.api import features

    async def forbid_gemini(*args, **kwargs):
        raise AssertionError("Gemini should not be called when LLM_PROVIDER=groq")

    async def fake_post(self, url, headers, data, files):
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"text": "spicy biryani"},
        )

    monkeypatch.setattr(
        features,
        "get_settings",
        lambda: SimpleNamespace(
            LLM_PROVIDER="groq",
            effective_gemini_api_key="gemini-fake",
            GEMINI_MODEL="gemini-3.5-flash-lite",
            GROQ_API_KEY="gsk_fake",
            GROQ_FALLBACK=True,
        ),
    )
    monkeypatch.setattr(features, "_transcribe_with_gemini", forbid_gemini)
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    with TestClient(app) as client:
        resp = client.post(
            "/api/voice/transcribe",
            headers=_auth_headers(client),
            files={"file": ("voice.wav", b"RIFF0000WAVEfmt ", "audio/wav")},
        )
    assert resp.status_code == 200
    assert resp.json()["text"] == "spicy biryani"


def test_voice_transcription_rejects_empty_and_unsupported_audio(monkeypatch):
    from backend.app.api import features

    monkeypatch.setattr(
        features,
        "get_settings",
        lambda: SimpleNamespace(
            LLM_PROVIDER="groq",
            effective_gemini_api_key="",
            GEMINI_MODEL="gemini-3.5-flash-lite",
            GROQ_API_KEY="gsk_fake",
            GROQ_FALLBACK=True,
        ),
    )
    with TestClient(app) as client:
        headers = _auth_headers(client)
        empty = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("voice.wav", b"", "audio/wav")},
        )
        assert empty.status_code == 400

        bad_type = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert bad_type.status_code == 415
