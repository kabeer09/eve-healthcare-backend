from app.assistant import service


def tool_call(name, arguments):
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"function": {"name": name, "arguments": arguments}}],
    }


def answer(text):
    return {"role": "assistant", "content": text}


def seed_catalogue(client):
    centre = client.post(
        "/centres/", json={"name": "Assistant Centre", "location": "Delhi"}
    ).json()
    test = client.post(
        "/tests/", json={"name": "Complete Blood Count", "description": "Blood test"}
    ).json()
    centre_test = client.post(
        f"/centres/{centre['id']}/tests",
        json={"test_id": test["id"], "price": 500},
    ).json()
    return centre_test["id"]


def new_conversation(client):
    response = client.post("/assistant/conversations", json={"title": "Assistant test"})
    assert response.status_code == 201
    return response.json()["id"]


def test_assistant_uses_read_tools_and_records_steps(authenticated_client, monkeypatch):
    responses = iter(
        [
            tool_call("dashboard_summary", {}),
            answer("We have 1 centre and 1 test available."),
        ]
    )
    monkeypatch.setattr(service.llm, "chat", lambda *args, **kwargs: next(responses))

    conversation_id = new_conversation(authenticated_client)
    response = authenticated_client.post(
        f"/assistant/conversations/{conversation_id}/messages",
        json={"content": "How many centres and tests do we have?"},
    )

    assert response.status_code == 201
    turn = response.json()
    assert turn["status"] == "COMPLETED"
    assert "1 centre" in turn["answer"]
    assert turn["steps"][0]["name"] == "dashboard_summary"
    assert turn["steps"][0]["status"] == "ok"


def test_assistant_action_waits_for_approval(authenticated_client, monkeypatch):
    centre_test_id = seed_catalogue(authenticated_client)
    responses = iter(
        [
            tool_call(
                "create_booking",
                {
                    "centre_test_id": centre_test_id,
                    "appointment_at": "2030-01-10T10:30:00+00:00",
                },
            ),
            answer("Your booking is waiting for approval. Please approve or cancel."),
        ]
    )
    monkeypatch.setattr(service.llm, "chat", lambda *args, **kwargs: next(responses))

    conversation_id = new_conversation(authenticated_client)
    turn = authenticated_client.post(
        f"/assistant/conversations/{conversation_id}/messages",
        json={"content": "Book a Complete Blood Count on 2030-01-10 at 10:30 UTC"},
    ).json()

    assert turn["status"] == "AWAITING_CONFIRMATION"
    assert turn["steps"][0]["name"] == "create_booking"
    confirmation = turn["confirmations"][0]
    assert confirmation["status"] == "PENDING"
    assert "Complete Blood Count" in confirmation["preview"]

    # No booking exists until the user approves.
    assert authenticated_client.get("/bookings/").json() == []

    # While an action is pending, further chat is blocked.
    blocked = authenticated_client.post(
        f"/assistant/conversations/{conversation_id}/messages",
        json={"content": "Actually, tell me about tests instead"},
    )
    assert blocked.status_code == 409

    approved = authenticated_client.post(
        f"/assistant/confirmations/{confirmation['id']}/answer",
        json={"approve": True},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED"

    bookings = authenticated_client.get("/bookings/").json()
    assert len(bookings) == 1
    assert bookings[0]["status"] == "PENDING"


def test_assistant_rejected_action_changes_nothing(authenticated_client, monkeypatch):
    centre_test_id = seed_catalogue(authenticated_client)
    responses = iter(
        [
            tool_call(
                "create_booking",
                {
                    "centre_test_id": centre_test_id,
                    "appointment_at": "2030-01-10T10:30:00+00:00",
                },
            ),
            answer("Your booking is waiting for approval."),
        ]
    )
    monkeypatch.setattr(service.llm, "chat", lambda *args, **kwargs: next(responses))

    conversation_id = new_conversation(authenticated_client)
    turn = authenticated_client.post(
        f"/assistant/conversations/{conversation_id}/messages",
        json={"content": "Book a test on 2030-01-10 at 10:30 UTC"},
    ).json()
    confirmation_id = turn["confirmations"][0]["id"]

    rejected = authenticated_client.post(
        f"/assistant/confirmations/{confirmation_id}/answer",
        json={"approve": False},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    assert authenticated_client.get("/bookings/").json() == []


def test_dashboard_endpoint(authenticated_client):
    response = authenticated_client.get("/assistant/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["success"] is True
    assert body["centres"]["success"] is True
    assert body["bookings"]["data"]["bookings"] == []
