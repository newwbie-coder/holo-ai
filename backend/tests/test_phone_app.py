import base64

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.db import Database
from app.models import Base
from app.phone_app import create_phone_app

TOKEN = "test-token-0123456789abcdef"


class FakeSession:
    """Speaks one frame as soon as it starts, like the real greeting."""

    def __init__(self, settings, database, *, on_audio, on_interrupt, on_ended, opening):
        self.on_audio = on_audio
        self.opening = opening

    async def start(self):
        await self.on_audio(b"\x10\x00" * 480, 24000)

    async def send_pcm16(self, pcm):
        pass

    async def close(self, reason="hangup", notify=True):
        pass


def build_client(tmp_path):
    engine = create_engine(
        f"sqlite+pysqlite:///{(tmp_path / 'phone.sqlite').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    settings = Settings(phone_webhook_token=TOKEN, gemini_api_key="test")
    return TestClient(create_phone_app(settings, Database(engine, "sqlite"), FakeSession))


def test_answer_returns_a_bidirectional_stream(tmp_path):
    with build_client(tmp_path) as client:
        response = client.post(f"/answer/{TOKEN}", headers={"host": "example.trycloudflare.com"})
    assert response.status_code == 200
    assert 'bidirectional="true"' in response.text
    assert 'keepCallAlive="true"' in response.text
    assert f"wss://example.trycloudflare.com/stream/{TOKEN}?direction=inbound" in response.text


def test_wrong_secret_is_refused(tmp_path):
    with build_client(tmp_path) as client:
        assert client.post("/answer/wrong").status_code == 404
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/stream/wrong") as socket:
                socket.receive_text()


def test_stream_plays_agent_audio_as_mulaw(tmp_path):
    with build_client(tmp_path) as client:
        with client.websocket_connect(f"/stream/{TOKEN}") as socket:
            socket.send_json({"event": "start", "start": {"streamId": "s1", "callId": "c1"}})
            message = socket.receive_json()
            socket.send_json({"event": "stop"})
    assert message["event"] == "playAudio"
    assert message["media"]["contentType"] == "audio/x-mulaw"
    assert base64.b64decode(message["media"]["payload"])


def test_lab_routes_are_not_on_the_phone_server(tmp_path):
    with build_client(tmp_path) as client:
        assert client.get("/api/lab").status_code == 404
        assert client.get("/api/leads").status_code == 404
