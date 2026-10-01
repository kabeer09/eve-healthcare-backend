from datetime import datetime, timedelta, timezone


def create_test_booking(client):
    # Create centre
    centre_response = client.post(
        "/centres/",
        json={
            "name": "Webhook Test Centre",
            "location": "Delhi",
        },
    )

    assert centre_response.status_code == 201
    centre_id = centre_response.json()["id"]

    # Create diagnostic test
    test_response = client.post(
        "/tests/",
        json={
            "name": "Webhook CBC",
            "description": "Webhook test",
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


def create_test_payment(client):
    booking = create_test_booking(client)

    payment_response = client.post(
        "/payments/",
        json={
            "booking_id": booking["id"],
        },
    )

    assert payment_response.status_code == 201

    return booking, payment_response.json()


def test_successful_payment_webhook(authenticated_client):
    booking, payment = create_test_payment(authenticated_client)

    webhook_response = authenticated_client.post(
        "/payments/webhook/",
        json={
            "event_id": "evt_success_001",
            "provider_payment_id": payment["provider_payment_id"],
            "booking_id": booking["id"],
            "amount": 500,
            "status": "SUCCESS",
        },
    )

    assert webhook_response.status_code == 200

    data = webhook_response.json()

    assert data["payment_id"] == payment["id"]
    assert data["payment_status"] == "SUCCESS"
    assert data["booking_id"] == booking["id"]
    assert data["booking_status"] == "CONFIRMED"


def test_failed_payment_webhook(authenticated_client):
    booking, payment = create_test_payment(authenticated_client)

    webhook_response = authenticated_client.post(
        "/payments/webhook/",
        json={
            "event_id": "evt_failed_001",
            "provider_payment_id": payment["provider_payment_id"],
            "booking_id": booking["id"],
            "amount": 500,
            "status": "FAILED",
        },
    )

    assert webhook_response.status_code == 200

    data = webhook_response.json()

    assert data["payment_id"] == payment["id"]
    assert data["payment_status"] == "FAILED"
    assert data["booking_id"] == booking["id"]
    assert data["booking_status"] == "FAILED"


def test_duplicate_webhook_is_idempotent(authenticated_client):
    booking, payment = create_test_payment(authenticated_client)

    payload = {
        "event_id": "evt_duplicate_001",
        "provider_payment_id": payment["provider_payment_id"],
        "booking_id": booking["id"],
        "amount": 500,
        "status": "SUCCESS",
    }

    first_response = authenticated_client.post(
        "/payments/webhook/",
        json=payload,
    )

    assert first_response.status_code == 200

    second_response = authenticated_client.post(
        "/payments/webhook/",
        json=payload,
    )

    assert second_response.status_code == 200

    data = second_response.json()

    assert data["message"] == "Webhook already processed"
    assert data["payment_id"] == payment["id"]
    assert data["status"] == "SUCCESS"


def test_webhook_invalid_amount_rejected(authenticated_client):
    booking, payment = create_test_payment(authenticated_client)

    webhook_response = authenticated_client.post(
        "/payments/webhook/",
        json={
            "event_id": "evt_invalid_amount_001",
            "provider_payment_id": payment["provider_payment_id"],
            "booking_id": booking["id"],
            "amount": 999,
            "status": "SUCCESS",
        },
    )

    assert webhook_response.status_code == 400

    assert (
        webhook_response.json()["detail"]
        == "Payment amount does not match booking amount"
    )


def test_webhook_invalid_provider_payment_id(authenticated_client):
    booking, payment = create_test_payment(authenticated_client)

    webhook_response = authenticated_client.post(
        "/payments/webhook/",
        json={
            "event_id": "evt_invalid_provider_001",
            "provider_payment_id": "pay_invalid_999999",
            "booking_id": booking["id"],
            "amount": 500,
            "status": "SUCCESS",
        },
    )

    assert webhook_response.status_code == 404

    assert (
        webhook_response.json()["detail"]
        == "Payment not found"
    )


def test_webhook_invalid_status(authenticated_client):
    booking, payment = create_test_payment(authenticated_client)

    webhook_response = authenticated_client.post(
        "/payments/webhook/",
        json={
            "event_id": "evt_invalid_status_001",
            "provider_payment_id": payment["provider_payment_id"],
            "booking_id": booking["id"],
            "amount": 500,
            "status": "PENDING",
        },
    )

    assert webhook_response.status_code == 400

    assert (
        webhook_response.json()["detail"]
        == "Invalid payment status"
    )


def test_webhook_wrong_booking(authenticated_client):
    booking, payment = create_test_payment(authenticated_client)

    webhook_response = authenticated_client.post(
        "/payments/webhook/",
        json={
            "event_id": "evt_wrong_booking_001",
            "provider_payment_id": payment["provider_payment_id"],
            "booking_id": 999999,
            "amount": 500,
            "status": "SUCCESS",
        },
    )

    assert webhook_response.status_code == 404

    assert (
        webhook_response.json()["detail"]
        == "Booking not found"
    )