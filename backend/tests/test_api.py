from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.config import Settings
from app.db import Database
from app.main import create_app
from app.models import Base, ConversationSession


def build_client(tmp_path):
    engine = create_engine(
        f"sqlite+pysqlite:///{(tmp_path / 'lab.sqlite').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    settings = Settings(
        gemini_api_key="test-gemini",
        openai_api_key="test-openai",
        sangam_api_url="https://example.test/api/v1/",
        sangam_token="test-token",
        company_name="the hologram company",
        database_url="sqlite+pysqlite:///:memory:",
    )
    app = create_app(settings, Database(engine, "sqlite"))
    return TestClient(app), engine


def test_leads_stay_unavailable_until_a_crm_login_is_configured(tmp_path):
    client, _engine = build_client(tmp_path)
    with client:
        response = client.get("/api/leads")
    body = response.json()
    assert response.status_code == 200
    assert body["configured"] is False
    assert body["leads"] == []


def test_lab_lists_both_providers_without_secrets(tmp_path):
    client, _engine = build_client(tmp_path)
    with client:
        response = client.get("/api/lab")
    body = response.json()
    assert response.status_code == 200
    assert body["database"] == "sqlite"
    assert body["sangam_configured"] is True
    assert [item["id"] for item in body["providers"]] == ["gemini", "openai"]
    assert "test-gemini" not in response.text
    assert "test-openai" not in response.text
    assert "test-token" not in response.text


def test_gemini_session_returns_a_browser_websocket_url(tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.create_ephemeral_token", lambda settings, setup: "auth_tokens/test-token")
    client, engine = build_client(tmp_path)
    with client:
        response = client.post("/api/gemini/session", json={"voice": "Sulafat", "language": "en-IN"})
    assert response.status_code == 200
    body = response.json()
    assert body["websocket_url"].endswith("access_token=auth_tokens%2Ftest-token")
    assert body["setup"]["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert "GeminiApiKey" not in response.text
    with engine.connect() as connection:
        saved = connection.execute(ConversationSession.__table__.select()).one()
    assert saved.provider == "gemini"
    assert saved.voice == "Sulafat"


def test_unknown_voice_is_rejected(tmp_path):
    client, _engine = build_client(tmp_path)
    with client:
        response = client.post("/api/gemini/session", json={"voice": "NotAVoice", "language": "en-IN"})
    assert response.status_code == 400


def test_openai_sdp_exchange_is_server_mediated(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.main.exchange_sdp",
        lambda settings, sdp, session: ("v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\n", "/v1/realtime/calls/call_test"),
    )
    client, _engine = build_client(tmp_path)
    with client:
        response = client.post(
            "/api/openai/session",
            json={"voice": "marin", "language": "hi-IN", "sdp": "v=0\r\n"},
        )
    assert response.status_code == 200
    assert response.json()["sdp"].startswith("v=0")
    assert response.json()["model"] == "gpt-realtime-2.1"


def test_evaluation_is_stored_for_a_session(tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.create_ephemeral_token", lambda settings, setup: "token")
    client, _engine = build_client(tmp_path)
    with client:
        session_id = client.post(
            "/api/gemini/session",
            json={"voice": "Kore", "language": "en-IN"},
        ).json()["session_id"]
        saved = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"messages": [{"speaker": "assistant", "content": "Hello, I am an AI assistant."}]},
        )
        evaluation = client.post(
            f"/api/sessions/{session_id}/evaluation",
            json={
                "naturalness_score": 4,
                "accent_score": 4,
                "pronunciation_score": 4,
                "rhythm_score": 3,
                "timing_score": 4,
                "interruption_score": 5,
                "listening_comfort_score": 4,
                "overall_score": 4,
                "observations": "Warm, slightly fast.",
            },
        )
    assert saved.status_code == 200
    assert evaluation.status_code == 200
    assert evaluation.json()["evaluation_id"]


def test_qualification_tool_rejects_an_early_business_ending(tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.create_ephemeral_token", lambda settings, setup: "token")
    client, _engine = build_client(tmp_path)
    with client:
        session_id = client.post(
            "/api/gemini/session",
            json={"voice": "Sulafat", "language": "en-IN"},
        ).json()["session_id"]
        response = client.post(
            f"/api/sessions/{session_id}/tools",
            json={
                "calls": [
                    {
                        "id": "call-1",
                        "name": "end_conversation",
                        "args": {"reason": "business_follow_up"},
                    }
                ]
            },
        )
    body = response.json()["responses"][0]["response"]
    assert response.status_code == 200
    assert body["accepted"] is False
    assert "buyer_type" in body["missing"]
