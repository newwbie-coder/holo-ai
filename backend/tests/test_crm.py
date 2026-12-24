import json

import httpx
import pytest

from app.config import Settings
from app.crm import save_phone_call
from app.gemini import ProviderError
from app.qualification import QualificationCall, StoredAnswer

SETTINGS = Settings(
    sangam_api_url="https://crm.test/api/v1",
    sangam_token="integration-token",
    sangam_username="user",
    sangam_password="secret",
)


def finished_call() -> QualificationCall:
    call = QualificationCall()
    call.answers["quantity"] = StoredAnswer(text="100 pieces", status="complete")
    call.answers["organisation"] = StoredAnswer(text="No", status="complete")
    call.end_reason = "business_follow_up"
    return call


def fake_sangam(rows: list[dict], saved: list[dict], search_status: int = 200) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/login"):
            return httpx.Response(200, json={"token": "session"})
        if request.url.path.endswith("/getentry-list-new"):
            return httpx.Response(200, json={"status": search_status, "entry_list": rows})
        saved.append(json.loads(request.content)["field_name_list"])
        return httpx.Response(200, json={"status": 200})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_unknown_caller_becomes_a_new_lead():
    saved: list[dict] = []
    with fake_sangam([], saved) as client:
        assert save_phone_call(SETTINGS, client, "919800001234", finished_call()) == "created"
    assert "attach" not in saved[0]
    assert saved[0]["last_name"] == "Phone caller 1234"
    assert saved[0]["phone"] == "+919800001234"
    assert saved[0]["status"] == "New"
    assert saved[0]["quantity_c"] == "100 pieces"


def test_existing_lead_keeps_its_notes_quantity_and_status():
    saved: list[dict] = []
    row = {"id": "lead-1", "remarks_c": "Asked for a sample.", "quantity_c": "500"}
    with fake_sangam([row], saved) as client:
        assert save_phone_call(SETTINGS, client, "+919800001234", finished_call()) == "updated"
    assert saved[0]["attach"] == {"id": "lead-1"}
    assert saved[0]["remarks_c"].startswith("Asked for a sample.\nAI phone call ")
    assert "Quantity: 100 pieces." in saved[0]["remarks_c"]
    assert "quantity_c" not in saved[0]
    assert "status" not in saved[0]


def test_nothing_is_written_when_the_search_fails():
    saved: list[dict] = []
    with fake_sangam([], saved, search_status=500) as client:
        with pytest.raises(ProviderError):
            save_phone_call(SETTINGS, client, "919800001234", finished_call())
    assert saved == []


def test_a_call_with_no_answers_is_not_saved():
    saved: list[dict] = []
    with fake_sangam([], saved) as client:
        assert save_phone_call(SETTINGS, client, "919800001234", QualificationCall()) == "skipped"
    assert saved == []
