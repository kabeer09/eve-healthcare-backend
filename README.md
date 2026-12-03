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
* Web dashboard with a right-side AI assistant chat
* Local, free LLM through Ollama (no cloud API key needed)
* Tool-calling assistant with an explicit approval step for every action
* Refunds for cancelled paid bookings, decided by the local model under policy guardrails
* Refund feedback that improves future decisions through few-shot examples
* Realistic diagnostic-industry seed data and integration tests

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
* Ollama (local `qwen2.5:7b` by default)
* Plain HTML/CSS/JS dashboard (no frontend build step)
* `uv` for Python environments and lockfiles (`uv run` for all commands)
* Ruff, pytest-cov and pytest-xdist for linting and coverage
* PowerShell-friendly npm scripts (`npm run check`)
* Mangum (optional AWS Lambda entrypoint)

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
│   ├── assistant/
│   │   ├── llm.py          # local Ollama client
│   │   ├── tools.py        # read/action tools and approval previews
│   │   ├── service.py      # tool loop + confirmation workflow
│   │   └── models.py       # conversations, turns, confirmations
│   ├── refunds/
│   │   ├── policy.py      # deterministic guardrails and time tiers
│   │   ├── agent.py       # local-model decision + few-shot learning
│   │   ├── service.py     # refund creation, history, feedback
│   │   └── models.py
│   ├── static/dashboard/
│   │   ├── index.html
│   │   ├── styles.css
│   │   └── app.js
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

### Refunds

Stores the outcome of cancelling a paid booking: amount, percentage, the reason the
user gave, the local agent's category and rationale, timing, and optional feedback.

Refund statuses:

```text
COMPLETED
REJECTED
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

Only the booking owner can cancel a `PENDING` or `CONFIRMED` booking. An optional
reason can be supplied:

```json
{ "reason": "Medical emergency — admitted to hospital" }
```

Cancelling a `CONFIRMED` booking with a `SUCCESS` payment triggers a refund decision
(see Refunds below). Cancelling an unpaid `PENDING` booking creates no refund.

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

## Refunds

Cancelling a confirmed booking with a successful payment asks the **local refund
agent** (`qwen2.5:7b`) to decide a refund. The user's free-text reason, the amount
and the time before the appointment are sent to the model, together with up to five
previous decisions (helpful feedback first). The agent returns a JSON decision with
a reason category, suggested percentage and one-sentence rationale.

The model cannot exceed deterministic guardrails:

| Condition | Maximum refund |
|---|---|
| 24+ hours before appointment | 100% |
| 12–24 hours before appointment | 50% |
| Under 12 hours / after appointment | 0% |
| Medical emergency, centre error or duplicate booking | 100% (time override) |

Only `SUCCESS` payments are eligible. The agent's suggested percentage is capped by
the applicable maximum and stored alongside the final percentage, so overrides are
auditable. If Ollama is unavailable or returns invalid JSON, the app falls back to a
keyword-based deterministic decision and records that in the rationale.

Endpoints:

```text
GET  /refunds/policy
GET  /refunds/
GET  /refunds/{id}
POST /refunds/{id}/feedback   { "feedback": "helpful" | "unhelpful", "note": "..." }
```

Feedback is shown to the agent on future decisions, so it gradually improves. The
dashboard has a **Refunds** tab showing decisions, rationales, percentages and
👍/👎 buttons. The assistant has `refund_policy`, `list_refunds`, `get_refund` and a
confirmation-gated `request_refund` action tool.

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

## Dashboard and Local Assistant

The backend serves a small dashboard at:

```text
http://localhost:8000/dashboard/
```

It includes an overview with live statistics, centre/test catalogues, the signed-in user's bookings and payments, and a right-side chat panel (the "EVE Assistant"). Sign in on the dashboard page with your API credentials; the JWT is kept in browser local storage.

### Local model

The assistant calls a **local Ollama model** — no API key, no internet and no cloud calls:

```powershell
ollama pull qwen2.5:7b
```

Configuration (in `.env`):

```env
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:7b
```

`GET /assistant/config` reports the configured model and whether Ollama is reachable. Any Ollama model that supports tool calling can be used; change `OLLAMA_MODEL` to switch.

### What the assistant can do

Read tools (run immediately): `dashboard_summary`, `list_centres`, `list_tests`, `find_centres_for_test`, `list_bookings`, `get_booking`, `list_payments`, `list_refunds`, `get_refund`, `refund_policy`.

Action tools (**never** run inline — they create an approval card in the chat): `create_booking`, `cancel_booking`, `create_payment`, `request_refund`. The card shows a plain-English preview; nothing changes in the database until the user clicks **Approve**. **Cancel** leaves data untouched. Tool calls appear as expandable step cards in the chat, and conversations persist across reloads.

Assistant endpoints (all require a bearer token):

```text
GET  /assistant/config
GET  /assistant/dashboard
POST /assistant/conversations
GET  /assistant/conversations
GET  /assistant/conversations/{id}
POST /assistant/conversations/{id}/messages
POST /assistant/confirmations/{id}/answer
```

Only one action per conversation can be awaiting approval at a time; a 409 is returned if you try to chat while a decision is pending.

## Running Locally

### 1. Install dependencies with uv

```powershell
uv sync
```

This creates `.venv` with Python 3.12 and installs everything from `pyproject.toml` / `uv.lock`. Run all Python commands through `uv run` (for example `uv run python -m ...`). `requirements.txt` is kept as a pip-compatible alternative:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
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
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:7b
```

To run without PostgreSQL/Docker, use a local SQLite file instead:

```env
DATABASE_URL=sqlite:///./eve.db
```

### 4. Run database migrations

```powershell
uv run python -m alembic upgrade head
```

### 5. Start the API

```powershell
uv run python -m uvicorn app.main:app --reload
```

Or use the npm script:

```powershell
npm run dev
```

The API will be available at:

```text
http://localhost:8000
```

The dashboard (and assistant chat) is at:

```text
http://localhost:8000/dashboard/
```

Make sure Ollama is running locally before starting a chat.

### Optional OpenRouter provider

By default `LLM_PROVIDER=ollama`. To use OpenAI-compatible OpenRouter chat
completions instead, set `LLM_PROVIDER=openrouter`, `OPENROUTER_MODEL=openrouter/free`,
`OPENROUTER_BASE_URL=https://openrouter.ai/api/v1`, and `OPENROUTER_API_KEY`.
Do not commit real keys; on Render set `OPENROUTER_API_KEY` only in the service
Environment. Existing Ollama settings, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, and
optional `OLLAMA_AUTH_USERNAME`/`OLLAMA_AUTH_PASSWORD` Basic Auth remain available
with `LLM_PROVIDER=ollama`. API errors, timeouts, rate limits, and unavailable
models are returned as graceful assistant failures; keys are never exposed.

### Seed realistic industry data

`scripts/seed_industry_data.py` loads production-like data through the public API
(idempotent by name for centres/tests, and by booking count for activity):

* 5 diagnostic centres across Indian cities
* 24 real test names (CBC, Thyroid Profile, HbA1c, Lipid Profile, LFT, KFT,
  Vitamin D, Urine Routine, Chest X-Ray, ECG, Ultrasound, MRI Brain, Vitamin B12,
  Iron Profile, blood sugar, CRP, ESR, blood group, urine/stool culture, PSA, CT)
  with sample Indian market prices in INR
* 88 centre/test price listings with location-based variation
* 6 booking scenarios: awaiting payment, confirmed, medical-emergency full refund,
  short-notice rejected refund, failed payment, and pre-payment cancellation

```powershell
npm run seed:industry
```

For a deployed instance:

```powershell
$env:SEED_BASE_URL='https://your-app.onrender.com'
$env:SEED_EMAIL='demo@eve.health'
$env:SEED_PASSWORD='Password123'
python scripts/seed_industry_data.py
```

The demo login `demo@eve.health` / `Password123` is created automatically if it
does not exist. Refund decisions during seeding fall back to the deterministic
policy when Ollama is unavailable, so the script works on Render too.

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

The assistant runs a model on the host machine through Ollama (`http://host.docker.internal:11434`); start Ollama with `qwen2.5:7b` pulled before chatting. The rest of the dashboard works without it.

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
* Assistant tool loop, action approvals and dashboard data

Run:

```powershell
pytest -q
```

Current test result:

```text
49 passed
```

Tests use a separate PostgreSQL test database and do not use the normal development database. Without a local PostgreSQL server, point them at SQLite:

```powershell
$env:TEST_DATABASE_URL='sqlite:///./eve_test.db'
pytest -q
```

Assistant tests replace the local model with a scripted response, so Ollama is not required to run the suite.

### One-command checks

`.npmrc` sets `script-shell=powershell`, so the npm scripts work in Windows PowerShell (including 5.1, which has no `&&`):

```powershell
npm run check           # ruff + pytest with an 80% coverage gate + JS syntax check
npm run test:coverage   # coverage report with term-missing, fails below 80%
npm run test:parallel   # pytest-xdist across all cores
npm run lint:python     # ruff check
npm run check:js        # node --check on the dashboard script
```

To include the real-model industry query test, run with Ollama up:

```powershell
$env:OLLAMA_LIVE='1'
pytest -q tests/test_industry_flow.py
```


Current result: `49 passed`, `86.76% coverage`, ruff clean, JS syntax valid. `app/lambda_handler.py` exposes a Mangum handler if the app is deployed to AWS Lambda.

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

The dashboard assistant described above is an addition to the core assignment; it uses the same booking/payment rules through its action tools and never bypasses the approval step.
