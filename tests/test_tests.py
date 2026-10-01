def test_create_diagnostic_test(authenticated_client):
    response = authenticated_client.post(
        "/tests/",
        json={
            "name": "Complete Blood Count",
            "description": "Basic blood test",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["name"] == "Complete Blood Count"
    assert data["description"] == "Basic blood test"


def test_list_diagnostic_tests(client, authenticated_client):
    authenticated_client.post(
        "/tests/",
        json={
            "name": "Lipid Profile",
            "description": "Cholesterol test",
        },
    )

    response = client.get("/tests/")

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 1
    assert data[0]["name"] == "Lipid Profile"


def test_get_diagnostic_test(client, authenticated_client):
    create_response = authenticated_client.post(
        "/tests/",
        json={
            "name": "Thyroid Profile",
            "description": "Thyroid hormone test",
        },
    )

    assert create_response.status_code == 201

    test_id = create_response.json()["id"]

    response = client.get(
        f"/tests/{test_id}"
    )

    assert response.status_code == 200
    assert response.json()["id"] == test_id


def test_invalid_diagnostic_test(client):
    response = client.get("/tests/999999")

    assert response.status_code == 404