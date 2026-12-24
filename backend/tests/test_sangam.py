import json

import httpx

from app.config import Settings
from app.gemini import ProviderError
from app.prompts import build_instructions
from app.qualification import QualificationCall
from app.sangam import fields_from_qualification, list_recent_leads, mask_phone, update_lead


def test_a_personal_result_marks_the_lead_lost_without_changing_the_name():
    call = QualificationCall()
    call.save_answer("convenient_time", "Yes", "now")
    call.save_answer("buyer_type", "For my house", "personal")
    call.save_answer("quantity", "Two pieces")
    call.end_conversation("personal_small_order")
    fields = fields_from_qualification(call)
    assert fields["status"] == "Lost Opportunity"
    assert fields["lost_reason"] == "Only Info no requirement"
    assert fields["quantity_c"] == "Two pieces"
    assert "name" not in fields
    assert "Two pieces" in fields["remarks_c"]


def test_update_rejects_a_response_that_created_a_different_lead():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["field_name_list"]["attach"]["id"] == "lead-1"
        return httpx.Response(200, json={"status": 200, "message": "Data Inserted Successfully", "response_data": {"id": "other-lead"}})

    settings = Settings(sangam_api_url="https://crm.example/api/v1/", sangam_token="token")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        try:
            update_lead(settings, client, "lead-1", {"remarks_c": "note"})
        except ProviderError as error:
            assert "new lead" in str(error)
            return
    raise AssertionError("expected the mismatched lead to be rejected")


def test_phone_hint_keeps_only_the_last_four_digits():
    assert mask_phone("+91 98000 01234") == "ending 1234"
    assert mask_phone("12") == ""


def test_lead_list_uses_the_login_token_and_hides_the_phone_from_the_prompt():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/login"):
            return httpx.Response(200, json={"token": "session-token"})
        assert request.url.path.endswith("/getentry-list-new")
        assert request.headers["authorization"] == "Bearer session-token"
        assert b"phone_primary" in request.read()
        return httpx.Response(
            200,
            json={
                "entry_list": [
                    {
                        "id": "lead-1",
                        "name_value_list": {
                            "name": {"value": "Meera Shah"},
                            "phone_primary": {"value": "919800001234"},
                            "lead_source": {"value": "IndiaMART"},
                            "city": {"value": "Mumbai"},
                            "query_message_c": {"value": "Need hologram labels for a product run"},
                        },
                    }
                ]
            },
        )

    settings = Settings(
        sangam_api_url="https://crm.example/api/v1/",
        sangam_username="agent",
        sangam_password="secret",
    )
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        leads = list_recent_leads(settings, client)
    assert leads[0].name == "Meera Shah"
    assert leads[0].phone_hint == "ending 1234"
    context = leads[0].as_dict()
    context.pop("phone_hint")
    instructions = build_instructions("the hologram company", "en-IN", context)
    assert "Meera Shah" in instructions
    assert "IndiaMART" in instructions
    assert "919800001234" not in instructions
    assert "ending 1234" not in instructions
