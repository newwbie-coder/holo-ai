"""Deterministic lead-qualification steps for one call.

The voice model chooses the wording. This object decides which question
is still required and which endings are allowed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.prompts import QUESTIONS

QUESTION_IDS = tuple(item["id"] for item in QUESTIONS)
QUESTION_TEXT = {item["id"]: item["ask"] for item in QUESTIONS}

CLASSIFICATIONS = {
    "convenient_time": {"now", "later"},
    "buyer_type": {"business", "personal", "unclear"},
}
BUSINESS_FOLLOW_UP = ("order_value", "location", "organisation")
END_REASONS = {
    "not_convenient",
    "personal_small_order",
    "business_follow_up",
    "caller_requested_human",
    "callback",
}


@dataclass
class StoredAnswer:
    text: str
    classification: str = ""
    status: str = "complete"


@dataclass
class QualificationCall:
    answers: dict[str, StoredAnswer] = field(default_factory=dict)
    end_reason: str | None = None

    def get_current_question(self) -> dict:
        if self.end_reason:
            return {"status": "ended", "reason": self.end_reason}
        convenient = self._complete("convenient_time")
        if convenient is None:
            return self._ask("convenient_time")
        if convenient.classification == "later":
            return self._ready(
                "not_convenient",
                "Agree a callback warmly, and close the call.",
            )
        if self._complete("buyer_type") is None:
            return self._ask("buyer_type")
        buyer = self.answers["buyer_type"]
        if buyer.classification == "unclear":
            return self._ask("buyer_type", clarify=True)
        if self._complete("quantity") is None:
            return self._ask("quantity")
        if buyer.classification == "personal":
            return self._ready(
                "personal_small_order",
                "Thank them and say the company handles business enquiries rather than small personal orders.",
            )
        for question_id in BUSINESS_FOLLOW_UP:
            if self._complete(question_id) is None:
                return self._ask(question_id)
        return self._ready(
            "business_follow_up",
            "Thank them and say a sales colleague will follow up.",
        )

    def save_answer(self, question_id: str, answer: str, classification: str = "") -> dict:
        if question_id not in QUESTION_TEXT:
            return {"accepted": False, "error": "Unknown question."}
        text = answer.strip()
        if not text:
            return {"accepted": False, "error": "The answer was empty."}
        allowed = CLASSIFICATIONS.get(question_id)
        chosen = classification.strip().lower()
        if allowed and chosen not in allowed:
            return {
                "accepted": False,
                "error": f"classification must be one of: {', '.join(sorted(allowed))}.",
            }
        self.answers[question_id] = StoredAnswer(
            text=text,
            classification=chosen,
            status="complete",
        )
        return {"accepted": True, "question_id": question_id, "next": self.get_current_question()}

    def request_clarification(self, question_id: str) -> dict:
        if question_id not in self.answers:
            return {"accepted": False, "error": "Save an answer before asking for clarification."}
        self.answers[question_id].status = "needs_clarification"
        return {"accepted": True, "next": self._ask(question_id, clarify=True)}

    def mark_question_complete(self, question_id: str) -> dict:
        stored = self.answers.get(question_id)
        if stored is None or not stored.text.strip():
            return {"accepted": False, "error": "That question has no answer yet."}
        stored.status = "complete"
        return {"accepted": True, "next": self.get_current_question()}

    def end_conversation(self, reason: str) -> dict:
        if reason not in END_REASONS:
            return {"accepted": False, "error": "Unknown end reason."}
        missing = self._missing_for(reason)
        if missing:
            return {
                "accepted": False,
                "error": "Required answers are still missing.",
                "missing": missing,
                "next": self.get_current_question(),
            }
        self.end_reason = reason
        return {"accepted": True, "status": "ended", "reason": reason}

    def _complete(self, question_id: str) -> StoredAnswer | None:
        stored = self.answers.get(question_id)
        if stored and stored.status == "complete":
            return stored
        return None

    def _ask(self, question_id: str, clarify: bool = False) -> dict:
        return {
            "status": "ask",
            "question_id": question_id,
            "ask": QUESTION_TEXT[question_id],
            "clarify": clarify,
            "known": {
                key: value.text
                for key, value in self.answers.items()
                if value.status == "complete"
            },
        }

    def _ready(self, reason: str, say: str) -> dict:
        return {"status": "ready_to_end", "reason": reason, "say": say}

    def _missing_for(self, reason: str) -> list[str]:
        # A caller may stop at any point, even after saying yes at the start.
        if reason in {"caller_requested_human", "callback", "not_convenient"}:
            return []
        if reason == "personal_small_order":
            missing = []
            buyer = self._complete("buyer_type")
            if buyer is None or buyer.classification != "personal":
                missing.append("buyer_type")
            if self._complete("quantity") is None:
                missing.append("quantity")
            return missing
        if reason == "business_follow_up":
            missing = []
            buyer = self._complete("buyer_type")
            if buyer is None or buyer.classification != "business":
                missing.append("buyer_type")
            for question_id in ("quantity", *BUSINESS_FOLLOW_UP):
                if self._complete(question_id) is None:
                    missing.append(question_id)
            return missing
        return []


def apply_tool(call: QualificationCall, name: str, args: dict) -> dict:
    if name == "get_current_question":
        return call.get_current_question()
    if name == "save_answer":
        return call.save_answer(
            str(args.get("question_id", "")),
            str(args.get("answer", "")),
            str(args.get("classification", "")),
        )
    if name == "request_clarification":
        return call.request_clarification(str(args.get("question_id", "")))
    if name == "mark_question_complete":
        return call.mark_question_complete(str(args.get("question_id", "")))
    if name == "end_conversation":
        return call.end_conversation(str(args.get("reason", "")))
    return {"accepted": False, "error": "Unknown tool."}
