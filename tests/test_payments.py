from datetime import datetime, timedelta, timezone


def create_test_booking(client):
    # Create centre
    centre_response = client.post(
        "/centres/",
        json={
            "name": "Payment Test Centre",
            "location": "Delhi",
        },
    )

    assert centre_response.status_code == 201
    centre_id = centre_response.json()["id"]

    # Create diagnostic test
    test_response = client.post(
        "/tests/",
        json={
            "name": "Payment CBC",
            "description": "Payment test",
        },
    )

    assert test_response.status_code == 201
    test_id = test_response.json()["id"]

    # Attach test to centre
    centre_test_response = client.post(
        f"/centres/{centre_id}/tests",
        json={
            "test_id": test_id,
            "price": 500,
        },
    )

    assert centre_test_response.status_code == 201

    centre_test_id = centre_test_response.json()["id"]

    # Create booking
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

    return booking_response.json()


def test_create_payment(authenticated_client):
    booking = create_test_booking(authenticated_client)

    response = authenticated_client.post(
        "/payments/",
        json={
            "booking_id": booking["id"],
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["booking_id"] == booking["id"]
    assert float(data["amount"]) == 500
    assert data["status"] == "PENDING"
    assert data["provider_payment_id"].startswith("pay_")
    assert data["event_id"] is None


def test_payment_for_invalid_booking(authenticated_client):
    response = authenticated_client.post(
        "/payments/",
        json={
            "booking_id": 999999,
        },
    )

    assert response.status_code == 404


def test_duplicate_payment_rejected(authenticated_client):
    booking = create_test_booking(authenticated_client)

    first_response = authenticated_client.post(
        "/payments/",
        json={
            "booking_id": booking["id"],
        },
    )

    assert first_response.status_code == 201

    second_response = authenticated_client.post(
        "/payments/",
        json={
            "booking_id": booking["id"],
        },
    )

    assert second_response.status_code == 409


def test_payment_amount_comes_from_booking(authenticated_client):
    booking = create_test_booking(authenticated_client)

    response = authenticated_client.post(
        "/payments/",
        json={
            "booking_id": booking["id"],
        },
    )

    assert response.status_code == 201

    data = response.json()

    # Client never sends an amount.
    # Payment amount must come from the booking.
    assert float(data["amount"]) == float(booking["amount"])


def test_payment_for_other_users_booking(client):
    # -----------------------------
    # User 1
    # -----------------------------
    user1 = {
        "name": "Payment User One",
        "email": "paymentuser1@example.com",
        "password": "Password123",
    }

    signup1 = client.post(
        "/auth/signup",
        json=user1,
    )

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

    booking = create_test_booking(client)

    # -----------------------------
    # User 2
    # -----------------------------
    user2 = {
        "name": "Payment User Two",
        "email": "paymentuser2@example.com",
        "password": "Password123",
    }

    signup2 = client.post(
        "/auth/signup",
        json=user2,
    )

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

    response = client.post(
        "/payments/",
        json={
            "booking_id": booking["id"],
        },
    )

    assert response.status_code == 403