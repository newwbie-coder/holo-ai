from app.qualification import QualificationCall


def test_call_starts_with_whether_now_is_a_good_time():
    call = QualificationCall()
    current = call.get_current_question()
    assert current["question_id"] == "convenient_time"
    assert current["status"] == "ask"


def test_a_later_callback_stops_the_qualification():
    call = QualificationCall()
    saved = call.save_answer("convenient_time", "Call me this evening", "later")
    assert saved["next"]["reason"] == "not_convenient"
    assert call.end_conversation("not_convenient")["accepted"] is True


def test_a_personal_order_can_end_after_quantity():
    call = QualificationCall()
    call.save_answer("convenient_time", "Yes", "now")
    call.save_answer("buyer_type", "It is for my home", "personal")
    call.save_answer("quantity", "Just two pieces")
    assert call.get_current_question()["reason"] == "personal_small_order"
    assert call.end_conversation("personal_small_order")["accepted"] is True


def test_a_business_follow_up_waits_for_the_remaining_answers():
    call = QualificationCall()
    call.save_answer("convenient_time", "Go ahead", "now")
    call.save_answer("buyer_type", "We are an agency", "business")
    call.save_answer("quantity", "A few thousand labels")
    refused = call.end_conversation("business_follow_up")
    assert refused["accepted"] is False
    assert "organisation" in refused["missing"]
    call.save_answer("order_value", "Around one lakh")
    call.save_answer("location", "The agency is in Mumbai and the project is in Dubai")
    call.save_answer("organisation", "Bright Signs")
    assert call.end_conversation("business_follow_up")["accepted"] is True


def test_an_early_answer_is_kept_and_not_asked_again():
    call = QualificationCall()
    call.save_answer("location", "Mumbai office, Dubai project")
    call.save_answer("convenient_time", "Yes", "now")
    call.save_answer("buyer_type", "Business", "business")
    call.save_answer("quantity", "Large run")
    assert call.get_current_question()["question_id"] == "order_value"
    call.save_answer("order_value", "Above one lakh")
    assert call.get_current_question()["question_id"] == "organisation"


def test_a_human_request_can_end_immediately():
    call = QualificationCall()
    assert call.end_conversation("caller_requested_human")["accepted"] is True
