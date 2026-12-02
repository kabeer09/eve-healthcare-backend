import json
from datetime import datetime, timedelta, timezone

from app.assistant import llm
from app.refunds import agent as refund_agent


def seed(client):
    centre = client.post(
        "/centres/", json={"name": "Refund Centre", "location": "Chennai"}
    ).json()
    test = client.post(
        "/tests/", json={"name": "Refund Panel", "description": "Test"}
    ).json()
    centre_test = client.post(
        f"/centres/{centre['id']}/tests",
        json={"test_id": test["id"], "price": 800},
    ).json()
    return centre_test["id"]


def booking(client, centre_test_id, hours=48):
    appointment = (
        datetime.now(timezone.utc) + timedelta(hours=hours)
    ).replace(microsecond=0).isoformat()
    return client.post(
        "/bookings/",
        json={"centre_test_id": centre_test_id, "appointment_at": appointment},
    ).json()


def pay_and_confirm(client, booking_id):
    payment = client.post("/payments/", json={"booking_id": booking_id}).json()
    response = client.post(
        "/payments/webhook/",
        json={
            "event_id": f"evt_refund_{booking_id}",
            "provider_payment_id": payment["provider_payment_id"],
            "booking_id": booking_id,
            "amount": payment["amount"],
            "status": "SUCCESS",
        },
    )
    assert response.status_code == 200
    return payment


def model_says(monkeypatch, category, percentage):
    monkeypatch.setattr(
        refund_agent.llm,
        "chat",
        lambda *args, **kwargs: {
            "content": json.dumps(
                {"category": category, "percentage": percentage,
                 "rationale": "Reason and timing support this refund."}
            )
        },
    )


def model_unavailable(monkeypatch):
    def fail(*args, **kwargs):
        raise llm.LLMError("offline")
    monkeypatch.setattr(refund_agent.llm, "chat", fail)


def test_pending_cancellation_has_no_refund(authenticated_client, monkeypatch):
    centre_test_id = seed(authenticated_client)
    pending = booking(authenticated_client, centre_test_id)
    response = authenticated_client.patch(
        f"/bookings/{pending['id']}/cancel", json={"reason": "Changed my mind"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"
    assert response.json()["refund_id"] is None
    assert authenticated_client.get("/refunds/").json() == []


def test_medical_emergency_gets_full_refund(authenticated_client, monkeypatch):
    centre_test_id = seed(authenticated_client)
    confirmed = booking(authenticated_client, centre_test_id, hours=6)
    pay_and_confirm(authenticated_client, confirmed["id"])
    model_says(monkeypatch, "MEDICAL_EMERGENCY", 100)

    response = authenticated_client.patch(
        f"/bookings/{confirmed['id']}/cancel",
        json={"reason": "Medical emergency — admitted to hospital"},
    )
    assert response.status_code == 200
    assert response.json()["refund_status"] == "COMPLETED"

    refund = authenticated_client.get("/refunds/").json()[0]
    assert refund["reason_category"] == "MEDICAL_EMERGENCY"
    assert float(refund["percentage"]) == 100
    assert float(refund["amount"]) == 800.0
    assert "hospital" in refund["reason"].lower() or "medical" in refund["reason"].lower()


def test_agent_cannot_exceed_policy_cap(authenticated_client, monkeypatch):
    centre_test_id = seed(authenticated_client)
    confirmed = booking(authenticated_client, centre_test_id, hours=6)
    pay_and_confirm(authenticated_client, confirmed["id"])
    model_says(monkeypatch, "CHANGE_OF_PLANS", 90)

    response = authenticated_client.patch(
        f"/bookings/{confirmed['id']}/cancel", json={"reason": "Change of plans"}
    )
    assert response.status_code == 200
    refund = authenticated_client.get("/refunds/").json()[0]
    assert float(refund["suggested_percentage"]) == 90
    assert float(refund["percentage"]) == 0
    assert float(refund["amount"]) == 0
    assert refund["status"] == "REJECTED"


def test_centre_error_override_and_feedback(authenticated_client, monkeypatch):
    centre_test_id = seed(authenticated_client)
    confirmed = booking(authenticated_client, centre_test_id, hours=3)
    pay_and_confirm(authenticated_client, confirmed["id"])
    model_says(monkeypatch, "CENTRE_ERROR", 100)

    authenticated_client.patch(
        f"/bookings/{confirmed['id']}/cancel",
        json={"reason": "Centre made a mistake with the test"},
    )
    refund = authenticated_client.get("/refunds/").json()[0]
    assert refund["reason_category"] == "CENTRE_ERROR"
    assert float(refund["amount"]) == 800.0

    feedback = authenticated_client.post(
        f"/refunds/{refund['id']}/feedback",
        json={"feedback": "helpful", "note": "Fair decision"},
    )
    assert feedback.status_code == 200
    assert feedback.json()["feedback"] == "helpful"

    from app.database import SessionLocal
    from app.models.user import User
    from app.refunds.service import examples_for

    with SessionLocal() as db:
        user = db.query(User).filter(User.email == "testuser@example.com").first()
        examples = examples_for(db, user)
    assert examples[0]["feedback"] == "helpful"
    assert examples[0]["category"] == "CENTRE_ERROR"


def test_fallback_when_local_model_unavailable(authenticated_client, monkeypatch):
    centre_test_id = seed(authenticated_client)
    confirmed = booking(authenticated_client, centre_test_id, hours=72)
    pay_and_confirm(authenticated_client, confirmed["id"])
    model_unavailable(monkeypatch)

    response = authenticated_client.patch(
        f"/bookings/{confirmed['id']}/cancel", json={"reason": "Duplicate booking"}
    )
    assert response.status_code == 200
    refund = authenticated_client.get("/refunds/").json()[0]
    assert refund["reason_category"] == "DUPLICATE_BOOKING"
    assert float(refund["amount"]) == 800.0
    assert "deterministic policy" in refund["agent_rationale"]


def test_policy_endpoint_and_ownership(authenticated_client):
    policy = authenticated_client.get("/refunds/policy").json()
    assert "24 or more hours" in policy["policy"]
    assert "MEDICAL_EMERGENCY" in policy["full_refund_categories"]
    assert authenticated_client.get("/refunds/999").status_code == 404


def test_chat_request_refund_with_approval(authenticated_client, monkeypatch):
    from app.assistant import service as assistant_service

    centre_test_id = seed(authenticated_client)
    confirmed = booking(authenticated_client, centre_test_id, hours=48)
    pay_and_confirm(authenticated_client, confirmed["id"])

    monkeypatch.setattr(
        refund_agent,
        "decide",
        lambda *args, **kwargs: {
            "category": "CHANGE_OF_PLANS",
            "percentage": 100,
            "suggested_percentage": 100,
            "rationale": "Plenty of notice, so a full refund is fair.",
            "model_used": True,
        },
    )
    script = iter(
        [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "function": {
                        "name": "request_refund",
                        "arguments": {
                            "booking_id": confirmed["id"],
                            "reason": "I changed my plans",
                        },
                    }
                }],
            },
            {
                "role": "assistant",
                "content": "Your refund request is waiting for your approval.",
            },
        ]
    )
    monkeypatch.setattr(assistant_service.llm, "chat", lambda *a, **k: next(script))

    conversation = authenticated_client.post(
        "/assistant/conversations", json={"title": "Refund chat"}
    ).json()
    turn = authenticated_client.post(
        f"/assistant/conversations/{conversation['id']}/messages",
        json={"content": "Cancel my booking and refund me, I changed my plans"},
    ).json()
    assert turn["status"] == "AWAITING_CONFIRMATION"
    confirmation = turn["confirmations"][0]
    assert confirmation["tool_name"] == "request_refund"

    approved = authenticated_client.post(
        f"/assistant/confirmations/{confirmation['id']}/answer",
        json={"approve": True},
    )
    assert approved.status_code == 200
    assert authenticated_client.get(f"/bookings/{confirmed['id']}").json()["status"] == "CANCELLED"
    refunds = authenticated_client.get("/refunds/").json()
    assert len(refunds) == 1
    assert float(refunds[0]["amount"]) == 800.0
