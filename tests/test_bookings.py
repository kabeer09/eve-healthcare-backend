from datetime import datetime, timedelta, timezone


def create_test_centre_and_test(client):
    centre_response = client.post(
        "/centres/",
        json={
            "name": "Booking Test Centre",
            "location": "Delhi",
        },
    )

    assert centre_response.status_code == 201
    centre_id = centre_response.json()["id"]

    test_response = client.post(
        "/tests/",
        json={
            "name": "Booking CBC",
            "description": "Booking test",
        },
    )

    assert test_response.status_code == 201
    test_id = test_response.json()["id"]

    centre_test_response = client.post(
        f"/centres/{centre_id}/tests",
        json={
            "test_id": test_id,
            "price": 500,
        },
    )

    assert centre_test_response.status_code == 201

    return centre_test_response.json()["id"]


def test_create_booking(authenticated_client):
    centre_test_id = create_test_centre_and_test(authenticated_client)

    appointment = (
        datetime.now(timezone.utc) + timedelta(days=2)
    ).isoformat()

    response = authenticated_client.post(
        "/bookings/",
        json={
            "centre_test_id": centre_test_id,
            "appointment_at": appointment,
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["centre_test_id"] == centre_test_id
    assert float(data["amount"]) == 500
    assert data["status"] == "PENDING"


def test_invalid_centre_test_booking(authenticated_client):
    appointment = (
        datetime.now(timezone.utc) + timedelta(days=2)
    ).isoformat()

    response = authenticated_client.post(
        "/bookings/",
        json={
            "centre_test_id": 999999,
            "appointment_at": appointment,
        },
    )

    assert response.status_code == 404


def test_past_appointment_rejected(authenticated_client):
    centre_test_id = create_test_centre_and_test(authenticated_client)

    appointment = (
        datetime.now(timezone.utc) - timedelta(days=1)
    ).isoformat()

    response = authenticated_client.post(
        "/bookings/",
        json={
            "centre_test_id": centre_test_id,
            "appointment_at": appointment,
        },
    )

    assert response.status_code == 400


def test_duplicate_booking_rejected(authenticated_client):
    centre_test_id = create_test_centre_and_test(authenticated_client)

    appointment = (
        datetime.now(timezone.utc) + timedelta(days=2)
    ).isoformat()

    payload = {
        "centre_test_id": centre_test_id,
        "appointment_at": appointment,
    }

    first_response = authenticated_client.post(
        "/bookings/",
        json=payload,
    )

    assert first_response.status_code == 201

    second_response = authenticated_client.post(
        "/bookings/",
        json=payload,
    )

    assert second_response.status_code == 409


def test_list_my_bookings(authenticated_client):
    centre_test_id = create_test_centre_and_test(authenticated_client)

    appointment = (
        datetime.now(timezone.utc) + timedelta(days=2)
    ).isoformat()

    create_response = authenticated_client.post(
        "/bookings/",
        json={
            "centre_test_id": centre_test_id,
            "appointment_at": appointment,
        },
    )

    assert create_response.status_code == 201

    response = authenticated_client.get("/bookings/")

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 1
    assert data[0]["status"] == "PENDING"


def test_get_booking_unauthorized_user(client):
    # Create first user
    user1 = {
        "name": "User One",
        "email": "user1@example.com",
        "password": "Password123",
    }

    signup1 = client.post("/auth/signup", json=user1)
    assert signup1.status_code == 201

    login1 = client.post(
        "/auth/login",
        data={
            "username": user1["email"],
            "password": user1["password"],
        },
    )

    assert login1.status_code == 200

    token1 = login1.json()["access_token"]

    client.headers.update({
        "Authorization": f"Bearer {token1}"
    })

    centre_test_id = create_test_centre_and_test(client)

    appointment = (
        datetime.now(timezone.utc) + timedelta(days=2)
    ).isoformat()

    booking_response = client.post(
        "/bookings/",
        json={
            "centre_test_id": centre_test_id,
            "appointment_at": appointment,
        },
    )

    assert booking_response.status_code == 201

    booking_id = booking_response.json()["id"]

    # Create second user
    user2 = {
        "name": "User Two",
        "email": "user2@example.com",
        "password": "Password123",
    }

    signup2 = client.post("/auth/signup", json=user2)
    assert signup2.status_code == 201

    login2 = client.post(
        "/auth/login",
        data={
            "username": user2["email"],
            "password": user2["password"],
        },
    )

    assert login2.status_code == 200

    token2 = login2.json()["access_token"]

    client.headers.update({
        "Authorization": f"Bearer {token2}"
    })

    response = client.get(
        f"/bookings/{booking_id}"
    )

    assert response.status_code == 403


def test_cancel_booking(authenticated_client):
    centre_test_id = create_test_centre_and_test(authenticated_client)

    appointment = (
        datetime.now(timezone.utc) + timedelta(days=2)
    ).isoformat()

    create_response = authenticated_client.post(
        "/bookings/",
        json={
            "centre_test_id": centre_test_id,
            "appointment_at": appointment,
        },
    )

    assert create_response.status_code == 201

    booking_id = create_response.json()["id"]

    response = authenticated_client.patch(
        f"/bookings/{booking_id}/cancel"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "CANCELLED"