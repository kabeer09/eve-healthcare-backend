# EVE Healthcare Backend

A FastAPI backend for diagnostic centre discovery, test booking, authentication, simulated payments, and payment webhook processing.

## Features

* JWT-based authentication
* User signup, login, and profile endpoint
* Diagnostic centre management
* Diagnostic test management
* Centre-specific test pricing
* Authenticated test bookings
* Booking ownership and authorization checks
* Simulated payment processing
* Payment success/failure handling
* Idempotent payment webhooks
* PostgreSQL database
* SQLAlchemy ORM
* Alembic database migrations
* Swagger/OpenAPI documentation
* Automated API tests
* Docker and Docker Compose support

## Tech Stack

* Python 3.12
* FastAPI
* PostgreSQL
* SQLAlchemy
* Alembic
* Pydantic
* JWT
* Argon2 password hashing
* Pytest
* Docker

## Project Structure

```text
eve-backend/
├── app/
│   ├── api/
│   │   ├── auth.py
│   │   ├── bookings.py
│   │   ├── centres.py
│   │   ├── payments.py
│   │   └── tests.py
│   ├── core/
│   │   └── security.py
│   ├── dependencies/
│   │   └── auth.py
│   ├── models/
│   ├── schemas/
│   ├── database.py
│   └── main.py
├── alembic/
│   └── versions/
├── tests/
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── README.md
```

## Database Design

The application uses six main tables:

### Users

Stores registered users and securely hashed passwords.

### Diagnostic Centres

Stores diagnostic centre name and location.

### Diagnostic Tests

Stores available diagnostic tests.

### Centre Tests

Bridge table between centres and tests.

It stores the price of each test at a particular diagnostic centre.

A unique constraint prevents the same test from being added to the same centre more than once.

### Bookings

Stores:

* User
* Centre/test combination
* Appointment date and time
* Booking amount
* Booking status

Booking statuses:

```text
PENDING
CONFIRMED
FAILED
CANCELLED
```

### Payments

Stores simulated payment information, provider payment ID, webhook event ID, amount, and payment status.

Payment statuses:

```text
PENDING
SUCCESS
FAILED
```

## Authentication

Authentication uses JWT bearer tokens.

### Signup

```http
POST /auth/signup
```

Example:

```json
{
  "name": "John Doe",
  "email": "john@example.com",
  "password": "Password123"
}
```

### Login

```http
POST /auth/login
```

The login endpoint uses OAuth2-compatible form fields:

```text
username=john@example.com
password=Password123
```

The response contains an access token.

Use the token in protected endpoints:

```text
Authorization: Bearer <access_token>
```

### Current User

```http
GET /auth/me
```

## Diagnostic Centres

### Create Centre

```http
POST /centres/
```

Requires authentication.

### List Centres

```http
GET /centres/
```

### Get Centre

```http
GET /centres/{centre_id}
```

### Add Test to Centre

```http
POST /centres/{centre_id}/tests
```

Example:

```json
{
  "test_id": 1,
  "price": 500
}
```

The endpoint validates that both the centre and test exist and prevents duplicate centre/test combinations.

## Diagnostic Tests

### Create Test

```http
POST /tests/
```

Requires authentication.

Example:

```json
{
  "name": "Complete Blood Count",
  "description": "Basic blood test for evaluating overall health"
}
```

### List Tests

```http
GET /tests/
```

### Get Test

```http
GET /tests/{test_id}
```

## Booking Flow

A booking requires an authenticated user and a valid centre/test combination.

### Create Booking

```http
POST /bookings/
```

Example:

```json
{
  "centre_test_id": 1,
  "appointment_at": "2026-10-10T10:30:00+05:30"
}
```

The booking amount is obtained from the centre/test pricing stored in the database.

New bookings start with:

```text
PENDING
```

The API also validates:

* Centre/test combination exists
* Appointment is in the future
* Duplicate active booking is not created
* User is authenticated

### List My Bookings

```http
GET /bookings/
```

Only the authenticated user's bookings are returned.

### Get Booking

```http
GET /bookings/{booking_id}
```

Users cannot access another user's booking.

### Cancel Booking

```http
PATCH /bookings/{booking_id}/cancel
```

Only the booking owner can cancel a pending booking.

## Payment Flow

Payments are simulated for the assignment.

### Create Payment

```http
POST /payments/
```

Example:

```json
{
  "booking_id": 1
}
```

The API:

1. Validates the booking.
2. Checks booking ownership.
3. Requires the booking to be `PENDING`.
4. Prevents duplicate active payments.
5. Creates a simulated provider payment ID.
6. Creates the payment with `PENDING` status.

## Payment Webhook

```http
POST /payments/webhook/
```

Example:

```json
{
  "event_id": "evt_001",
  "provider_payment_id": "pay_example",
  "booking_id": 1,
  "amount": 500,
  "status": "SUCCESS"
}
```

For a successful payment:

```text
Payment: SUCCESS
Booking: CONFIRMED
```

For a failed payment:

```text
Payment: FAILED
Booking: FAILED
```

### Webhook Idempotency

Each webhook contains an `event_id`.

If the same event is received again, the API detects the previously processed event and does not apply the payment state transition again.

The webhook also validates:

* Payment exists
* Booking exists
* Payment belongs to the booking
* Payment amount matches
* Booking is still pending

## API Documentation

When the application is running:

Swagger UI:

```text
http://localhost:8000/docs
```

OpenAPI JSON:

```text
http://localhost:8000/openapi.json
```

Health check:

```text
GET /health
```

## Running Locally

### 1. Create virtual environment

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
```

Activate it:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure environment variables

Create `.env`:

```env
APP_NAME=EVE Healthcare Backend
DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/eve_healthcare
JWT_SECRET_KEY=change-this-to-a-long-random-secret
JWT_ALGORITHM=HS256
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=60
```

### 4. Run database migrations

```powershell
alembic upgrade head
```

### 5. Start the API

```powershell
uvicorn app.main:app --reload
```

The API will be available at:

```text
http://localhost:8000
```

## Running with Docker

Start the services:

```powershell
docker compose up --build
```

The API will be available at:

```text
http://localhost:8000
```

PostgreSQL is exposed on host port:

```text
5433
```

The API container connects to PostgreSQL through the Docker service name:

```text
db:5432
```

Database migrations are automatically executed when the API container starts.

Stop the services:

```powershell
docker compose down
```

## Running Tests

The project includes automated tests for:

* Authentication
* Diagnostic centres
* Diagnostic tests
* Bookings
* Payments
* Payment webhooks
* Authorization
* Invalid requests
* Duplicate operations
* Webhook idempotency

Run:

```powershell
pytest -q
```

Current test result:

```text
33 passed
```

Tests use a separate PostgreSQL test database and do not use the normal development database.

## Important Assumptions

* Payments are simulated and do not connect to a real payment provider.
* Diagnostic centre/test creation endpoints are authenticated but no separate admin role is implemented because role-based administration was not required by the assignment.
* Booking availability is represented through validation of booking state; a full scheduling/slot inventory system is outside the assignment scope.
* Webhook authentication/signature verification is not implemented because the assignment specifies a simulated payment provider.
* Email/SMS notifications are outside the current scope.

## Future Improvements

Possible production enhancements include:

* Role-based access control
* Redis caching
* Background jobs with Celery
* Real payment gateway integration
* Webhook signature verification
* Rate limiting
* Structured logging
* Appointment slot management
* Pagination and filtering
* Email/SMS notifications
* Monitoring and observability
* CI/CD pipeline
* Cloud deployment

## Assignment Scope

The submitted backend focuses on the core healthcare booking workflow:

```text
Authentication
      ↓
Diagnostic Centres
      ↓
Diagnostic Tests + Centre Pricing
      ↓
Booking
      ↓
Simulated Payment
      ↓
Payment Webhook
      ↓
Confirmed / Failed Booking
```

The repository also contains experimental AI assistant code that is intentionally outside the current assignment scope and is not part of the submitted application routes.
