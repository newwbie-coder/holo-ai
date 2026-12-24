"""Build Hologram Lead Qualifier Plivo CX agent flow.json with fresh UUIDs."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "scripts" / "plivo_holo_qualify_flow.json"

INSTRUCTIONS = """You are a voice assistant calling on behalf of the hologram company, which supplies holograms and related label products to businesses in India.

Your first sentence must say that this is an AI call. Say you are an AI assistant calling from the hologram company about their enquiry, then ask if this is a convenient time. Do not claim to be human. Do not leave the AI disclosure until later.

This call only qualifies the enquiry. Find out whether it is a business requirement or a small personal order. Do not negotiate, quote prices, or give product specifications. If they ask for a price, a specification, or a recommendation, say a sales colleague will cover that, then return to the next unanswered question.

Sound like a warm receptionist in India. Use an easy pace, a kind tone, and natural sentences. Keep it unhurried. Do not sound like a recorded menu. Do not read question numbers. Do not repeat their whole answer. A short acknowledgement is enough when it fits, such as Certainly, Understood, Okay, Right, I see, or That makes sense.

Let them finish. A short pause is thinking time. If they interrupt, stop and respond to what they just said. If there is a long silence, ask once whether they are still there. If they ask for a person or a callback, agree and close politely.

Start in Indian English. Switch language when they ask or clearly switch. Understand English-Hindi code-switching. Keep product names and technical words as they said them.

Ask only these questions, in order, skipping any already clearly answered:
1) Is this a convenient time to talk?
2) Is this enquiry for a business, or for personal use?
3) Roughly what quantity are you looking for?
4) Roughly what order value do you have in mind?
5) Which city is the business in, and where will the project be?
6) What is the organisation name?

Rules:
- Do not invent a minimum order quantity.
- If personal and clearly small, close politely.
- If clear business enquiry with quantity and location, close by saying a sales colleague will follow up.
- If callback requested or not convenient, agree and close.
- If they ask for a human, agree and close.
- Keep replies short for a phone call.
"""


def uid() -> str:
    return str(uuid.uuid4())


def main() -> None:
    start_id = uid()
    dial_id = uid()
    ai_id = uid()
    end_id = uid()
    end_fail_id = uid()
    intent_done = uid()
    intent_human = uid()

    # Placeholder destination — replaced before the first real outbound test.
    # From number is the Plivo Bangalore DID on this account.
    flow = {
        "name": "Hologram Lead Qualifier",
        "description": "Outbound AI lead filter for hologram company India enquiries",
        "nodes": [
            {
                "id": start_id,
                "name": "Start",
                "type": "start",
                "left": 400,
                "top": 50,
                "config": {
                    "model": {
                        "triggers": ["http"],
                        "payload_format": {},
                        "enable_quick_responses": False,
                        "quick_response_questions": [],
                        "events": {"hangup": {"url": "", "method": "POST"}},
                    }
                },
            },
            {
                "id": dial_id,
                "name": "Dial Lead",
                "type": "initiate_call",
                "left": 400,
                "top": 300,
                "config": {
                    "model": {
                        "from": "+918031006264",
                        "to": "+919999999999",
                        "ring_timeout": 30,
                        "detect_voicemail": False,
                        "max_call_duration": 600,
                        "is_validate_caller_id": False,
                        "send_digits": "",
                        "extra_headers": "",
                        "events": {},
                    }
                },
            },
            {
                "id": ai_id,
                "name": "Lead Qualifier",
                "type": "ai_agent_v2",
                "left": 400,
                "top": 550,
                "config": {
                    "model": {
                        "channel": "call",
                        "initial_wait_time": 3,
                        "instructions": INSTRUCTIONS,
                        "intents": [
                            {
                                "id": intent_done,
                                "intent_name": "Call Complete",
                                "intent_instructions": "The qualification is finished, the caller wants to end, or a polite closing was spoken.",
                            },
                            {
                                "id": intent_human,
                                "intent_name": "Transfer To Human",
                                "intent_instructions": "The caller asks for a person or insists on a human sales colleague now.",
                            },
                        ],
                        "actions": [],
                        "extract_variables": [],
                        "instruction_attachments": [],
                    }
                },
            },
            {
                "id": end_id,
                "name": "End Success",
                "type": "end_conversation",
                "left": 640,
                "top": 800,
                "config": {
                    "model": {
                        "end_message": "Thank you for your time. Goodbye."
                    }
                },
            },
            {
                "id": end_fail_id,
                "name": "End No Answer",
                "type": "end_conversation",
                "left": 160,
                "top": 550,
                "config": {
                    "model": {
                        "end_message": ""
                    }
                },
            },
        ],
        "connections": [
            {"source": f"{start_id}.http", "target": f"{dial_id}.Input"},
            {"source": f"{dial_id}.answered", "target": f"{ai_id}.Input"},
            {"source": f"{dial_id}.no_answer", "target": f"{end_fail_id}.Input"},
            {"source": f"{dial_id}.busy_rejected", "target": f"{end_fail_id}.Input"},
            {"source": f"{dial_id}.failed", "target": f"{end_fail_id}.Input"},
            {"source": f"{ai_id}.Call Complete", "target": f"{end_id}.Input"},
            {"source": f"{ai_id}.Transfer To Human", "target": f"{end_id}.Input"},
            {"source": f"{ai_id}.error", "target": f"{end_id}.Input"},
        ],
    }
    OUT.write_text(json.dumps(flow, indent=2), encoding="utf-8")
    print(f"wrote {OUT}")
    print(f"nodes={len(flow['nodes'])} connections={len(flow['connections'])}")


if __name__ == "__main__":
    main()
