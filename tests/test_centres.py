def test_create_centre(authenticated_client):
    response = authenticated_client.post(
        "/centres/",
        json={
            "name": "Test Diagnostics Delhi",
            "location": "New Delhi",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["name"] == "Test Diagnostics Delhi"
    assert data["location"] == "New Delhi"


def test_list_centres(client, authenticated_client):
    authenticated_client.post(
        "/centres/",
        json={
            "name": "Test Diagnostics Delhi",
            "location": "New Delhi",
        },
    )

    response = client.get("/centres/")

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 1
    assert data[0]["name"] == "Test Diagnostics Delhi"


def test_get_centre(client, authenticated_client):
    create_response = authenticated_client.post(
        "/centres/",
        json={
            "name": "Test Diagnostics Noida",
            "location": "Noida",
        },
    )

    assert create_response.status_code == 201

    centre_id = create_response.json()["id"]

    response = client.get(
        f"/centres/{centre_id}"
    )

    assert response.status_code == 200
    assert response.json()["id"] == centre_id


def test_invalid_centre(client):
    response = client.get("/centres/999999")

    assert response.status_code == 404


def test_attach_test_to_centre(authenticated_client):
    centre_response = authenticated_client.post(
        "/centres/",
        json={
            "name": "EVE Test Centre",
            "location": "Delhi",
        },
    )

    assert centre_response.status_code == 201

    centre_id = centre_response.json()["id"]

    test_response = authenticated_client.post(
        "/tests/",
        json={
            "name": "CBC Test",
            "description": "Blood test",
        },
    )

    assert test_response.status_code == 201

    test_id = test_response.json()["id"]

    response = authenticated_client.post(
        f"/centres/{centre_id}/tests",
        json={
            "test_id": test_id,
            "price": 500,
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["centre_id"] == centre_id
    assert data["test_id"] == test_id
    assert float(data["price"]) == 500