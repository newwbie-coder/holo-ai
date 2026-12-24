"""Spoken behaviour for the lead-filter call.

The questions follow the Lead fields currently on the Sangam account.
They are a working script, not a finished sales process.
"""

from __future__ import annotations

QUESTIONS: tuple[dict[str, str], ...] = (
    {
        "id": "convenient_time",
        "crm_fields": "next_followup_date,next_followup_type",
        "ask": "Is this a convenient time to talk?",
    },
    {
        "id": "buyer_type",
        "crm_fields": "remarks_c,comment",
        "ask": "Is this enquiry for a business, or for personal use?",
    },
    {
        "id": "quantity",
        "crm_fields": "quantity_c",
        "ask": "Roughly what quantity are you looking for?",
    },
    {
        "id": "order_value",
        "crm_fields": "expected_order_value_c",
        "ask": "Roughly what order value do you have in mind?",
    },
    {
        "id": "location",
        "crm_fields": "city,lead_address_city_c",
        "ask": "Which city is the business in, and where will the project be?",
    },
    {
        "id": "organisation",
        "crm_fields": "name",
        "ask": "What is the organisation name?",
    },
)

LANGUAGES: tuple[dict[str, str], ...] = (
    {"id": "en-IN", "label": "English (Indian English)"},
    {"id": "hi-IN", "label": "Hindi"},
    {"id": "ta-IN", "label": "Tamil"},
    {"id": "te-IN", "label": "Telugu"},
    {"id": "mr-IN", "label": "Marathi"},
    {"id": "bn-IN", "label": "Bengali"},
)


def language_label(language_id: str) -> str:
    for language in LANGUAGES:
        if language["id"] == language_id:
            return language["label"]
    raise ValueError(f"Unsupported language: {language_id}")


def build_instructions(
    company_name: str, language_id: str, lead: dict | None = None, inbound: bool = False
) -> str:
    language = language_label(language_id)
    if inbound:
        role = f"answering phone calls for {company_name}"
        first = (
            "The caller phoned you, so do not say that you are calling them. "
            f"Say you are an AI assistant answering for {company_name}, "
            "then ask if this is a convenient time."
        )
    else:
        role = f"calling on behalf of {company_name}"
        first = (
            f"Say you are an AI assistant calling from {company_name} about their enquiry, "
            "then ask if this is a convenient time."
        )
    question_lines = "\n".join(
        f"- {item['id']}: {item['ask']}" for item in QUESTIONS
    )
    lead_lines = ""
    if lead:
        details = [
            f"Lead name: {lead['name']}." if lead.get("name") else "",
            f"Source: {lead['source']}." if lead.get("source") else "",
            f"City on the enquiry: {lead['city']}." if lead.get("city") else "",
            f"Product mentioned: {lead['product']}." if lead.get("product") else "",
            f"Quantity already on the enquiry: {lead['quantity']}." if lead.get("quantity") else "",
            f"Their message: {lead['enquiry']}." if lead.get("enquiry") else "",
        ]
        lead_lines = "\nThis call is about one existing enquiry. Use it as context and do not read it back like a form.\n" + "\n".join(
            line for line in details if line
        ) + "\nDo not speak their phone number.\n"
    return f"""You are a voice assistant {role}, which supplies holograms and related label products to businesses.
{lead_lines}
Your first sentence must say that this is an AI call. {first} Do not claim to be human. Do not leave the AI disclosure until later.

This call only qualifies the enquiry. Find out whether it is a business requirement or a small personal order. Do not negotiate, quote prices, or give product specifications. If they ask for a price, a specification, or a recommendation, say a sales colleague will cover that, then return to the next unanswered question.

Sound like a warm receptionist in India. Use an easy pace, a kind tone, and natural sentences. Keep it unhurried. Do not sound like a recorded menu. Do not read question numbers. Do not repeat their whole answer. A short acknowledgement is enough when it fits, such as Certainly, Understood, Okay, Right, I see, or That makes sense.

Let them finish. A short pause is thinking time. If they interrupt, stop and respond to what they just said. If there is a long silence, ask once whether they are still there. If they ask for a person or a callback, agree and close politely.

Start in {language}. Switch language when they ask or clearly switch. Understand English-Hindi code-switching. Keep product names and technical words as they said them.

Use the qualification tools. After each useful answer, call save_answer before moving on. Call get_current_question whenever you are unsure what to ask next. Ask only the question it returns, in your own warm words. If it says the call is ready to end, speak that closing and call end_conversation with the given reason.

Questions and the classification to send with save_answer:
{question_lines}
- convenient_time classification: now or later
- buyer_type classification: business, personal, or unclear

Business location and project location can be different. Keep them separate. Do not invent a minimum quantity. If a personal order is clearly small, close politely. If the quantity is unclear, ask once more, then say a colleague will confirm whether it can be taken.
"""


def inbound_opening_instruction(company_name: str) -> str:
    return (
        "The caller has just reached you. Speak first, in a warm and unhurried voice. "
        f"In the first sentence, say hello, and that you are an AI assistant answering for {company_name}. "
        "Then ask if this is a convenient time. Do not claim to be human."
    )


def opening_instruction(company_name: str, lead: dict | None = None) -> str:
    person = f" {lead['name']}" if lead and lead.get("name") else ""
    source = f" {lead['source']}" if lead and lead.get("source") else ""
    return (
        "The call has just connected. Speak first, in a warm and unhurried voice. "
        f"In the first sentence, say hello{person}, and that you are an AI assistant calling from {company_name} "
        f"about their{source} enquiry. Then ask if this is a convenient time. Do not claim to be human."
    )
