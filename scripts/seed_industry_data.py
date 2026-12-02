"""Seed realistic diagnostic-industry data through the public API.

Works against a local server or a deployed Render URL:

    SEED_BASE_URL=https://your-app.onrender.com python scripts/seed_industry_data.py

Idempotent by name for centres/tests and by booking count for activity.
"""

import os
import uuid
from datetime import datetime, timedelta, timezone

import httpx

BASE_URL = os.getenv("SEED_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
EMAIL = os.getenv("SEED_EMAIL", "demo@eve.health")
PASSWORD = os.getenv("SEED_PASSWORD", "Password123")

CENTRES = [
    ("City Diagnostics Centre", "New Delhi"),
    ("Metro Labs & Imaging", "Mumbai"),
    ("Pulse Diagnostics", "Bengaluru"),
    ("CarePoint Pathology", "Chennai"),
    ("TrueNorth Imaging", "Hyderabad"),
]

# Real diagnostic test names with typical Indian market prices (INR).
TESTS = [
    ("Complete Blood Count (CBC)", "Haemoglobin, RBC, WBC and platelet counts", 450),
    ("Thyroid Profile Total (T3, T4, TSH)", "Thyroid function screening", 1200),
    ("HbA1c (Glycated Haemoglobin)", "Three-month average blood sugar", 650),
    ("Lipid Profile", "Cholesterol and triglyceride panel", 900),
    ("Liver Function Test (LFT)", "Liver enzymes and bilirubin", 1400),
    ("Kidney Function Test (KFT)", "Urea, creatinine and electrolytes", 1300),
    ("Vitamin D (25-OH) Assay", "Serum vitamin D level", 1600),
    ("Urine Routine & Microscopy", "Basic urine examination", 250),
    ("Chest X-Ray (PA View)", "Digital chest radiograph", 500),
    ("ECG (12-Lead)", "Twelve-lead electrocardiogram", 350),
    ("Ultrasound Abdomen", "Abdominal ultrasound scan", 2200),
    ("MRI Brain (Plain)", "Non-contrast brain MRI", 6500),
]

# Which centre indices offer which test indices.
OFFERINGS = [
    (0, [0, 1, 2, 3, 6, 7, 8, 9]),
    (1, [0, 1, 2, 3, 4, 5, 6, 9, 10]),
    (2, [0, 1, 4, 6, 8, 9, 11]),
    (3, [0, 1, 4, 5, 6, 7, 10]),
    (4, [0, 3, 4, 5, 8, 11]),
]

client = httpx.Client(base_url=BASE_URL, timeout=180)


def fail(message):
    raise SystemExit(message)


def get_or_create(path, payload, existing):
    for item in existing:
        if item["name"] == payload["name"]:
            return item, False
    response = client.post(path, json=payload)
    if response.status_code >= 400:
        fail(f"POST {path} failed: {response.status_code} {response.text[:300]}")
    return response.json(), True


def future_iso(hours):
    return (
        datetime.now(timezone.utc) + timedelta(hours=hours)
    ).replace(microsecond=0).isoformat()


def create_payment(booking_id, status=None, event_suffix=""):
    response = client.post("/payments/", json={"booking_id": booking_id})
    if response.status_code >= 400:
        fail(f"payment failed: {response.text[:300]}")
    payment = response.json()
    if status is None:
        return payment
    webhook = {
        "event_id": f"evt_seed_{event_suffix or uuid.uuid4().hex}",
        "provider_payment_id": payment["provider_payment_id"],
        "booking_id": booking_id,
        "amount": payment["amount"],
        "status": status,
    }
    result = client.post("/payments/webhook/", json=webhook)
    if result.status_code >= 400:
        fail(f"webhook failed: {result.text[:300]}")
    return payment


def book(centre_test_id, hours):
    response = client.post(
        "/bookings/",
        json={
            "centre_test_id": centre_test_id,
            "appointment_at": future_iso(hours),
        },
    )
    if response.status_code >= 400:
        fail(f"booking failed: {response.text[:300]}")
    return response.json()


def main():
    print(f"Seeding {BASE_URL} ...")
    try:
        health = client.get("/health")
        health.raise_for_status()
    except httpx.HTTPError as exc:
        fail(f"API is not reachable at {BASE_URL}: {exc}")

    login = client.post(
        "/auth/login", data={"username": EMAIL, "password": PASSWORD}
    )
    if login.status_code == 401:
        signup = client.post(
            "/auth/signup",
            json={"name": "Demo Patient", "email": EMAIL, "password": PASSWORD},
        )
        if signup.status_code not in (200, 201):
            fail(f"signup failed: {signup.text[:300]}")
        login = client.post(
            "/auth/login", data={"username": EMAIL, "password": PASSWORD}
        )
    if login.status_code != 200:
        fail(f"login failed: {login.text[:300]}")
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    print(f"Signed in as {EMAIL}")

    existing_centres = client.get("/centres/").json()
    centres = []
    for name, location in CENTRES:
        centre, created = get_or_create(
            "/centres/", {"name": name, "location": location}, existing_centres
        )
        centres.append(centre)
        print(f"  centre {'+' if created else '='} {centre['name']}")

    existing_tests = client.get("/tests/").json()
    tests = []
    for name, description, _ in TESTS:
        test, created = get_or_create(
            "/tests/", {"name": name, "description": description}, existing_tests
        )
        tests.append(test)
        print(f"  test   {'+' if created else '='} {test['name']}")

    dashboard = client.get("/assistant/dashboard").json()
    existing_prices = set()
    for centre in dashboard["centres"]["data"]["centres"]:
        for test in centre["tests"]:
            existing_prices.add((centre["id"], test["id"]))

    listing_count = 0
    for centre_index, test_indices in OFFERINGS:
        for test_index in test_indices:
            pair = (centres[centre_index]["id"], tests[test_index]["id"])
            if pair in existing_prices:
                continue
            base_price = TESTS[test_index][2]
            price = round(base_price * (1 + 0.08 * centre_index), 2)
            response = client.post(
                f"/centres/{centres[centre_index]['id']}/tests",
                json={"test_id": tests[test_index]["id"], "price": price},
            )
            if response.status_code >= 400:
                fail(f"price listing failed: {response.text[:300]}")
            listing_count += 1
    print(f"  price listings added: {listing_count}")

    bookings = client.get("/bookings/").json()
    if len(bookings) >= 6:
        print(f"  bookings already present ({len(bookings)}), skipping activity seed")
    else:
        dashboard = client.get("/assistant/dashboard").json()
        # Pick specific centre/test pairs for realistic scenarios.
        def listing(centre_index, test_index):
            centre = centres[centre_index]
            for item in dashboard["centres"]["data"]["centres"]:
                if item["id"] == centre["id"]:
                    return next(t["id"] for t in item["tests"] if t["id"] == tests[test_index]["id"])
            fail(f"missing listing for {centre['name']} / {tests[test_index][0]}")

        # Validate all pairs before creating any activity (avoids partial seeds).
        for centre_index, test_index in [(0, 1), (1, 1), (2, 6), (0, 9), (3, 4), (4, 8)]:
            listing(centre_index, test_index)

        # 1. Awaiting payment
        book(listing(0, 1), 72)
        # 2. Confirmed thyroid profile
        paid = book(listing(1, 1), 120)
        create_payment(paid["id"], "SUCCESS", "seed_confirmed")
        # 3. Medical emergency cancellation: full refund
        emergency = book(listing(2, 6), 96)
        create_payment(emergency["id"], "SUCCESS", "seed_emergency")
        client.patch(
            f"/bookings/{emergency['id']}/cancel",
            json={"reason": "Medical emergency — doctor advised immediate admission"},
        )
        # 4. Short-notice change of plans: no refund
        short_notice = book(listing(0, 9), 6)
        create_payment(short_notice["id"], "SUCCESS", "seed_short_notice")
        client.patch(
            f"/bookings/{short_notice['id']}/cancel",
            json={"reason": "Change of plans, no longer need the test"},
        )
        # 5. Failed payment
        failed = book(listing(3, 4), 48)
        create_payment(failed["id"], "FAILED", "seed_failed")
        # 6. Cancelled before payment
        cancelled = book(listing(4, 8), 24)
        client.patch(
            f"/bookings/{cancelled['id']}/cancel",
            json={"reason": "Duplicate booking by mistake"},
        )
        print("  activity scenarios added: 6")

    summary = client.get("/assistant/dashboard").json()
    data = summary["summary"]["data"]
    print("\nFinal summary:", data)
    print(f"Refunds: {summary['refunds']['data']['count']}")
    print("Seed complete.")


if __name__ == "__main__":
    main()
