"""Write the outcome of a phone call to Sangam.

A caller who is not a lead yet gets a new one. An existing lead only gets a
note added, and a quantity if it had none. Its status is left to the team.
"""

from __future__ import annotations

import html
from datetime import datetime, timedelta, timezone

import httpx

from app.config import Settings
from app.gemini import ProviderError
from app.qualification import QualificationCall
from app.sangam import (
    _entry_list,
    _flat_values,
    _headers,
    _json,
    _url,
    fields_from_qualification,
    login,
    update_lead,
)

IST = timezone(timedelta(hours=5, minutes=30))
NOT_A_NAME = {"", "no", "none", "nil", "na", "n/a", "not applicable", "no organisation", "personal"}


def caller_digits(number: str) -> str:
    """The last ten digits, which match both stored forms of an Indian number."""
    digits = "".join(character for character in number if character.isdigit())
    return digits[-10:] if len(digits) >= 10 else ""


def find_lead(settings: Settings, client: httpx.Client, digits: str) -> dict[str, str] | None:
    """Newest lead with this number. Raises if Sangam could not be searched."""
    if not (digits.isdigit() and len(digits) == 10):
        raise ProviderError("A ten digit number is needed to search Sangam.", status_code=400)
    response = client.post(
        _url(settings, "getentry-list-new"),
        headers=_headers(login(settings, client)),
        json={
            "rest_data": {
                "module_name": "Lead",
                "max_result": 5,
                "sort": "created_at",
                "order_by": "DESC",
                "query": f"leads.phone_primary LIKE '%{digits}%'",
                "favorite": False,
                "save_search": False,
                "assigned_user_id": "",
                "name_value_list": {
                    "select_fields": ["id", "name", "phone_primary", "remarks_c", "quantity_c"]
                },
            }
        },
    )
    rows = _entry_list(_json(response, "Sangam lead search"))
    return _flat_values(rows[0]) if rows else None


def create_lead(settings: Settings, client: httpx.Client, fields: dict[str, str]) -> None:
    response = client.post(
        _url(settings, "save-data"),
        headers=_headers(settings.sangam_token),
        json={"module_name": "Lead", "field_name_list": fields},
    )
    _json(response, "Sangam new lead")


def save_phone_call(
    settings: Settings,
    client: httpx.Client,
    number: str,
    call: QualificationCall,
    when: datetime | None = None,
) -> str:
    """Return what was done: created, updated or skipped."""
    digits = caller_digits(number)
    if not digits or not call.answers:
        return "skipped"  # nothing was learned, so do not clutter the CRM
    stamp = (when or datetime.now(timezone.utc)).astimezone(IST).strftime("%d %b %Y %H:%M IST")
    mapped = fields_from_qualification(call)
    note = mapped["remarks_c"].replace("AI qualification call.", f"AI phone call {stamp}.")
    quantity = mapped.get("quantity_c", "")

    lead = find_lead(settings, client, digits)
    if lead:
        earlier = html.unescape(lead.get("remarks_c", "")).strip()
        fields = {"remarks_c": f"{earlier}\n{note}" if earlier else note}
        if quantity and not lead.get("quantity_c", "").strip():
            fields["quantity_c"] = quantity
        update_lead(settings, client, lead["id"], fields)
        return "updated"

    organisation = call.answers.get("organisation")
    name = organisation.text.strip() if organisation else ""
    if name.lower().strip(" .") in NOT_A_NAME:
        name = f"Phone caller {digits[-4:]}"
    fields = {
        "last_name": name,
        "phone": f"+91{digits}",
        "lead_source": "Direct",
        "status": "New",
        "remarks_c": note,
    }
    if quantity:
        fields["quantity_c"] = quantity
    create_lead(settings, client, fields)
    return "created"
