def test_signup_success(client):
    response = client.post(
        "/auth/signup",
        json={
            "name": "Kabeer Test",
            "email": "kabeer.test@example.com",
            "password": "Password123",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["email"] == "kabeer.test@example.com"
    assert data["name"] == "Kabeer Test"
    assert "id" in data


def test_duplicate_signup(client):
    payload = {
        "name": "Kabeer Test",
        "email": "duplicate@example.com",
        "password": "Password123",
    }

    first_response = client.post(
        "/auth/signup",
        json=payload,
    )

    assert first_response.status_code == 201

    second_response = client.post(
        "/auth/signup",
        json=payload,
    )

    assert second_response.status_code == 409


def test_login_success(client):
    payload = {
        "name": "Login Test",
        "email": "login@example.com",
        "password": "Password123",
    }

    signup_response = client.post(
        "/auth/signup",
        json=payload,
    )

    assert signup_response.status_code == 201

    response = client.post(
        "/auth/login",
        data={
            "username": payload["email"],
            "password": payload["password"],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert "access_token" in data
    assert data["token_type"] == "bearer"


def test_login_wrong_password(client):
    payload = {
        "name": "Wrong Password",
        "email": "wrong@example.com",
        "password": "Password123",
    }

    client.post(
        "/auth/signup",
        json=payload,
    )

    response = client.post(
        "/auth/login",
        data={
            "username": payload["email"],
            "password": "WrongPassword",
        },
    )

    assert response.status_code == 401


def test_protected_endpoint_without_token(client):
    response = client.get("/auth/me")

    assert response.status_code == 401