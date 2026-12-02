"""Industry-style end-to-end tests using realistic diagnostic data."""

import os
from datetime import datetime, timedelta, timezone

from app.assistant import service as assistant_service
from app.refunds import agent as refund_agent

CENTRES = [
    ("City Diagnostics Centre", "New Delhi"),
    ("Metro Labs & Imaging", "Mumbai"),
    ("Pulse Diagnostics", "Bengaluru"),
]

TESTS = [
    ("Complete Blood Count (CBC)", "Haemoglobin, RBC, WBC and platelets", 450),
    ("Thyroid Profile Total (T3, T4, TSH)", "Thyroid function screening", 1200),
    ("Vitamin D (25-OH) Assay", "Serum vitamin D level", 1600),
    ("Lipid Profile", "Cholesterol and triglyceride panel", 900),
]

OFFERINGS = [(0, [0, 1, 2, 3]), (1, [0, 2, 3]), (2, [0, 1, 2])]


def tool_call(name, arguments):
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"function": {"name": name, "arguments": arguments}}],
    }


def answer(text):
    return {"role": "assistant", "content": text}


def seed_catalogue(client):
    centres = [
        client.post("/centres/", json={"name": name, "location": loc}).json()
        for name, loc in CENTRES
    ]
    tests = [
        client.post("/tests/", json={"name": name, "description": desc}).json()
        for name, desc, _ in TESTS
    ]
    listings = {}
    for centre_index, test_indices in OFFERINGS:
        for test_index in test_indices:
            price = round(TESTS[test_index][2] * (1 + 0.08 * centre_index), 2)
            row = client.post(
                f"/centres/{centres[centre_index]['id']}/tests",
                json={"test_id": tests[test_index]["id"], "price": price},
            ).json()
            listings[(centre_index, test_index)] = row["id"]
    return centres, tests, listings


def book(client, centre_test_id, hours=72):
    appointment = (
        datetime.now(timezone.utc) + timedelta(hours=hours)
    ).replace(microsecond=0).isoformat()
    return client.post(
        "/bookings/",
        json={"centre_test_id": centre_test_id, "appointment_at": appointment},
    ).json()


def pay(client, booking_id, status):
    payment = client.post("/payments/", json={"booking_id": booking_id}).json()
    response = client.post(
        "/payments/webhook/",
        json={
            "event_id": f"evt_industry_{booking_id}_{status}",
            "provider_payment_id": payment["provider_payment_id"],
            "booking_id": booking_id,
            "amount": payment["amount"],
            "status": status,
        },
    )
    assert response.status_code == 200
    return payment


def signup_patient(client):
    response = client.post(
        "/auth/signup",
        json={
            "name": "Ananya Sharma",
            "email": "ananya.sharma@example.com",
            "password": "Password123",
        },
    )
    assert response.status_code == 201
    login = client.post(
        "/auth/login",
        data={"username": "ananya.sharma@example.com", "password": "Password123"},
    )
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    return client


def test_patient_books_and_confirms_thyroid_profile(client, monkeypatch):
    signup_patient(client)
    _, _, listings = seed_catalogue(client)
    booking = book(client, listings[(0, 1)], hours=120)
    pay(client, booking["id"], "SUCCESS")

    assert client.get(f"/bookings/{booking['id']}").json()["status"] == "CONFIRMED"

    script = iter(
        [
            tool_call("list_bookings", {"status": "CONFIRMED"}),
            answer("Your thyroid profile at City Diagnostics Centre is confirmed."),
        ]
    )
    monkeypatch.setattr(assistant_service.llm, "chat", lambda *a, **k: next(script))
    conversation = client.post(
        "/assistant/conversations", json={"title": "Thyroid booking"}
    ).json()
    turn = client.post(
        f"/assistant/conversations/{conversation['id']}/messages",
        json={"content": "Which of my bookings are confirmed?"},
    ).json()
    assert turn["steps"][0]["name"] == "list_bookings"
    assert "confirmed" in turn["answer"].lower()

    dashboard = client.get("/assistant/dashboard").json()
    assert dashboard["summary"]["data"]["booking_status"]["CONFIRMED"] == 1


def test_medical_emergency_refund_with_realistic_reason(client, monkeypatch):
    signup_patient(client)
    _, _, listings = seed_catalogue(client)
    booking = book(client, listings[(0, 0)], hours=96)
    pay(client, booking["id"], "SUCCESS")

    monkeypatch.setattr(
        refund_agent,
        "decide",
        lambda *a, **k: {
            "category": "MEDICAL_EMERGENCY",
            "percentage": 100,
            "suggested_percentage": 100,
            "rationale": "Hospital admission documented; full refund under policy.",
            "model_used": True,
        },
    )
    result = client.patch(
        f"/bookings/{booking['id']}/cancel",
        json={"reason": "Medical emergency — doctor advised immediate admission"},
    ).json()
    assert result["refund_status"] == "COMPLETED"
    refund = client.get("/refunds/").json()[0]
    assert refund["reason_category"] == "MEDICAL_EMERGENCY"
    assert float(refund["amount"]) == 450.0


def test_short_notice_change_of_plans_is_capped(client, monkeypatch):
    signup_patient(client)
    _, _, listings = seed_catalogue(client)
    booking = book(client, listings[(1, 3)], hours=6)
    pay(client, booking["id"], "SUCCESS")

    monkeypatch.setattr(
        refund_agent.llm,
        "chat",
        lambda *a, **k: {
            "content": (
                '{"category": "CHANGE_OF_PLANS", "percentage": 60, '
                '"rationale": "The agent asked for a partial refund."}'
            )
        },
    )
    client.patch(
        f"/bookings/{booking['id']}/cancel",
        json={"reason": "Change of plans, no longer need the lipid profile"},
    )
    refund = client.get("/refunds/").json()[0]
    assert float(refund["suggested_percentage"]) == 60
    assert float(refund["percentage"]) == 0
    assert float(refund["amount"]) == 0
    assert refund["status"] == "REJECTED"


def test_assistant_finds_cheapest_lab_for_vitamin_d(client, monkeypatch):
    signup_patient(client)
    _, _, listings = seed_catalogue(client)

    script = iter(
        [
            tool_call("find_centres_for_test", {"test_name": "Vitamin D"}),
            answer(
                "City Diagnostics Centre is cheapest for Vitamin D at 1600, "
                "followed by Metro Labs at 1728."
            ),
        ]
    )
    monkeypatch.setattr(assistant_service.llm, "chat", lambda *a, **k: next(script))
    conversation = client.post("/assistant/conversations", json={}).json()
    turn = client.post(
        f"/assistant/conversations/{conversation['id']}/messages",
        json={"content": "Where can I get a Vitamin D test cheapest?"},
    ).json()
    assert turn["steps"][0]["name"] == "find_centres_for_test"
    matches = turn["steps"][0]["result"]["data"]["matches"]
    assert len(matches) == 3
    prices = [float(item["price"]) for item in matches]
    assert prices == sorted(prices)
    assert matches[0]["centre"] == "City Diagnostics Centre"


def test_live_model_industry_query(client):
    """Optional real-model check: run with OLLAMA_LIVE=1 and Ollama running."""
    if os.getenv("OLLAMA_LIVE") != "1":
        return
    signup_patient(client)
    seed_catalogue(client)
    conversation = client.post("/assistant/conversations", json={}).json()
    turn = client.post(
        f"/assistant/conversations/{conversation['id']}/messages",
        json={"content": "Which centres offer a Vitamin D test and what is the cheapest price?"},
    ).json()
    assert turn["status"] == "COMPLETED"
    assert len(turn["steps"]) >= 1
    assert "vitamin" in turn["answer"].lower()
