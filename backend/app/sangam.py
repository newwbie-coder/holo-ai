"""Read leads from Sangam.

The integration token in .env can describe fields and, later, update a lead.
Listing leads uses a CRM user login, which Sangam documents as POST /login
followed by POST /getentry-list-new.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from app.config import Settings
from app.gemini import ProviderError

SELECT_FIELDS = (
    "id",
    "name",
    "first_name",
    "last_name",
    "phone",
    "phone_primary",
    "city",
    "lead_source",
    "status",
    "created_at",
    "query_message_c",
    "quantity_c",
    "marketplace_product_name_c",
)


@dataclass(frozen=True)
class LeadSummary:
    id: str
    name: str
    source: str
    city: str
    status: str
    enquiry: str
    quantity: str
    product: str
    phone_hint: str

    def as_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "name": self.name,
            "source": self.source,
            "city": self.city,
            "status": self.status,
            "enquiry": self.enquiry,
            "quantity": self.quantity,
            "product": self.product,
            "phone_hint": self.phone_hint,
        }


def mask_phone(value: str) -> str:
    digits = "".join(character for character in value if character.isdigit())
    if len(digits) < 4:
        return ""
    return f"ending {digits[-4:]}"


def login(settings: Settings, client: httpx.Client) -> str:
    if not settings.sangam_login_configured:
        raise ProviderError(
            "Add SANGAM_USERNAME and SANGAM_PASSWORD to .env. The API token can update a lead later, but Sangam requires a CRM login to list leads.",
            status_code=503,
        )
    response = client.post(
        _url(settings, "login"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        json={"user_name": settings.sangam_username, "password": settings.sangam_password},
    )
    payload = _json(response, "Sangam login")
    token = _find_token(payload)
    if not token:
        message = _message(payload) or "Sangam login did not return a session token."
        raise ProviderError(message, status_code=502)
    return token


def update_lead(
    settings: Settings,
    client: httpx.Client,
    lead_id: str,
    fields: dict[str, str],
) -> str:
    if not settings.sangam_api_url or not settings.sangam_token:
        raise ProviderError("The Sangam API token is missing from .env.", status_code=503)
    if not lead_id.strip():
        raise ProviderError("The Sangam lead id is missing.", status_code=400)
    response = client.post(
        _url(settings, "save-data"),
        headers=_headers(settings.sangam_token),
        json={
            "module_name": "Lead",
            "field_name_list": {**fields, "attach": {"id": lead_id}},
        },
    )
    payload = _json(response, "Sangam lead update")
    data = payload.get("response_data")
    returned = data.get("id") if isinstance(data, dict) else None
    if returned and returned != lead_id:
        raise ProviderError(
            "Sangam created a new lead instead of updating the selected one.",
            status_code=502,
        )
    message = _message(payload)
    return message or "Lead updated."


def fields_from_qualification(call) -> dict[str, str]:
    """Map a finished qualification onto Sangam lead fields.

    The lead name is left unchanged. Organisation and location stay in the note.
    """

    def spoken(question_id: str) -> str:
        stored = call.answers.get(question_id)
        return stored.text.strip() if stored else ""

    reason = call.end_reason or ""
    lines = ["AI qualification call."]
    if reason:
        lines.append(f"Result: {reason.replace('_', ' ')}.")
    for question_id, label in (
        ("buyer_type", "Buyer"),
        ("quantity", "Quantity"),
        ("order_value", "Order value"),
        ("location", "Location"),
        ("organisation", "Organisation"),
    ):
        value = spoken(question_id)
        if value:
            lines.append(f"{label}: {value}.")
    fields = {"remarks_c": " ".join(lines)}
    if spoken("quantity"):
        fields["quantity_c"] = spoken("quantity")
    if reason == "personal_small_order":
        fields["status"] = "Lost Opportunity"
        fields["lost_reason"] = "Only Info no requirement"
    elif reason == "business_follow_up":
        fields["status"] = "Qualified"
        fields["next_followup_type"] = "Call"
    elif reason in {"not_convenient", "callback", "caller_requested_human"}:
        fields["status"] = "FollowUp"
        fields["next_followup_type"] = "Call"
    return fields


def list_recent_leads(settings: Settings, client: httpx.Client, limit: int = 20) -> list[LeadSummary]:
    session_token = login(settings, client)
    response = client.post(
        _url(settings, "getentry-list-new"),
        headers=_headers(session_token),
        json={
            "rest_data": {
                "module_name": "Lead",
                "max_result": limit,
                "sort": "created_at",
                "order_by": "DESC",
                "query": "",
                "favorite": False,
                "save_search": False,
                "assigned_user_id": "",
                "name_value_list": {"select_fields": list(SELECT_FIELDS)},
            }
        },
    )
    payload = _json(response, "Sangam lead list")
    if response.status_code == 401:
        raise ProviderError("Sangam rejected the CRM login for the lead list.", status_code=502)
    return [_to_lead(item) for item in _entry_list(payload)]


def _url(settings: Settings, path: str) -> str:
    return f"{settings.sangam_api_url.rstrip('/')}/{path}"


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _json(response: httpx.Response, action: str) -> dict:
    try:
        payload = response.json()
    except ValueError as error:
        raise ProviderError(f"{action} returned an unreadable response.", status_code=502) from error
    if not isinstance(payload, dict):
        raise ProviderError(f"{action} returned an unexpected response.", status_code=502)
    embedded = payload.get("status")
    if isinstance(embedded, str) and embedded.isdigit():
        embedded = int(embedded)
    if isinstance(embedded, int) and embedded >= 400:
        raise ProviderError(_message(payload) or f"{action} failed.", status_code=502)
    if response.status_code >= 400:
        raise ProviderError(_message(payload) or f"{action} failed.", status_code=502)
    return payload


def _message(payload: dict) -> str:
    for key in ("error_message", "message"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:300]
    return ""


def _find_token(payload: dict) -> str:
    for key in ("token", "access_token", "auth_token", "bearer_token"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    data = payload.get("data")
    if isinstance(data, dict):
        return _find_token(data)
    return ""


def _entry_list(payload: dict) -> list:
    for candidate in (
        payload.get("entry_list"),
        payload.get("data"),
        payload.get("records"),
        payload.get("result"),
    ):
        if isinstance(candidate, list):
            return candidate
        if isinstance(candidate, dict):
            nested = candidate.get("entry_list") or candidate.get("records") or candidate.get("data")
            if isinstance(nested, list):
                return nested
    return []


def _to_lead(item: dict) -> LeadSummary:
    values = _flat_values(item)
    first = values.get("first_name", "")
    last = values.get("last_name", "")
    name = values.get("name") or " ".join(part for part in (first, last) if part) or "Unnamed lead"
    phone = values.get("phone_primary") or values.get("phone") or ""
    enquiry = values.get("query_message_c") or ""
    return LeadSummary(
        id=str(values.get("id") or item.get("id") or ""),
        name=name,
        source=values.get("lead_source", ""),
        city=values.get("city", ""),
        status=values.get("status", ""),
        enquiry=enquiry,
        quantity=values.get("quantity_c", ""),
        product=values.get("marketplace_product_name_c", ""),
        phone_hint=mask_phone(phone),
    )


def _flat_values(item: dict) -> dict[str, str]:
    name_values = item.get("name_value_list")
    source = name_values if isinstance(name_values, dict) else item
    flat: dict[str, str] = {}
    for key, value in source.items():
        if isinstance(value, dict) and "value" in value:
            flat[key] = "" if value.get("value") is None else str(value.get("value"))
        elif isinstance(value, (str, int, float)):
            flat[key] = str(value)
    if "id" not in flat and item.get("id"):
        flat["id"] = str(item["id"])
    return flat
