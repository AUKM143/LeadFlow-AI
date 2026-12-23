# LeadFlow AI — HVAC Lead Follow-Up Demo

A working, locally runnable lead-capture and follow-up demo built for a fictional US HVAC contractor (**Northstar Heating & Air**).

> **Important:** This is a **demo**, not a production CRM or a guarantee of increased sales. The dashboard has **no authentication** and must **not** be exposed publicly. Do not enter real customer data, payment details, Social Security numbers, or emergency service requests.

---

## Purpose and limitations

- Demonstrates an end-to-end flow:
  1. Visitor submits an HVAC enquiry on `/`.
  2. FastAPI validates, trims, normalizes, and saves the lead in SQLite (or PostgreSQL via `DATABASE_URL`).
  3. A `lead_created` activity event is recorded in UTC.
  4. Default console mode logs a clearly labeled `[SIMULATED BUSINESS NOTIFICATION]` without sending email or logging unnecessary personal details.
  5. When optional SMTP is configured, a business notification is sent and a customer acknowledgement email is sent **only if the visitor checked the consent box**.
  6. The business views, searches, and filters leads on `/dashboard`, opens `/dashboard/leads/{lead_id}`, and updates follow-up status (`new`, `contacted`, `estimate_sent`, `booked`, `closed`) with an activity timeline.
- **Included duplicate prevention:** Both UI double-click protection and optional server-side `Idempotency-Key` header support (stored uniquely on `leads.idempotency_key`; replays return HTTP 200 with `X-Idempotent-Replay: true` without duplicating rows or notifications).
- **Intentionally excluded:** LLMs, paid email APIs, SMS, phone integrations, Redis/worker queues, authentication, appointment scheduling, emergency triage, marketing messages, and frontend frameworks.

---

## Prerequisites

- **Python 3.11+**
- **pip** (included with Python)

---

## Setup & Installation

### 1. Create and activate a virtual environment

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 3. Configure environment variables (optional for default demo)

The app runs out of the box with no `.env` file. To customize settings or enable SMTP:

**Windows (PowerShell):**

```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**

```bash
cp .env.example .env
```

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | Environment label |
| `APP_HOST` | `127.0.0.1` | Bind host (keep local for demo) |
| `APP_PORT` | `8000` | Server port |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `DATABASE_URL` | `sqlite:///./data/leadflow_demo.db` | SQLAlchemy DB URL (SQLite default; supports PostgreSQL URLs) |
| `SMTP_HOST` | *(empty)* | Optional SMTP server hostname |
| `SMTP_PORT` | `587` | Optional SMTP port |
| `SMTP_USERNAME` | *(empty)* | Optional SMTP username |
| `SMTP_PASSWORD` | *(empty)* | Optional SMTP password |
| `SMTP_FROM_EMAIL` | *(empty)* | Sender email address for SMTP mode |
| `BUSINESS_NOTIFICATION_EMAIL` | *(empty)* | Recipient email address for business notifications |
| `SMTP_USE_TLS` | `true` | Enable STARTTLS |
| `SMTP_TIMEOUT_SECONDS` | `10` | SMTP socket timeout in seconds |

---

## Database initialization

No manual migration command is required for the demo. On startup, FastAPI's lifespan hook calls `app.database.init_db()`, which:

- Creates the parent directory for file-backed SQLite databases (default: `data/leadflow_demo.db`).
- Enables SQLite `PRAGMA foreign_keys=ON`.
- Runs `Base.metadata.create_all()` safely to create `leads` and `lead_activities` if they do not exist.

To reset the local demo database, stop the server and delete `data/leadflow_demo.db`.

For PostgreSQL later, set `DATABASE_URL` (for example `postgresql+psycopg://user:pass@host:5432/leadflow`) and install the PostgreSQL driver (`psycopg[binary]`). Before production use, introduce versioned migrations (e.g., Alembic).

---

## Run the application

```bash
python run.py
```

`run.py` binds to `127.0.0.1:8000` by default (never `0.0.0.0` unless explicitly overridden).

### Local URLs

- **Enquiry form:** http://127.0.0.1:8000/
- **Dashboard:** http://127.0.0.1:8000/dashboard
- **API docs (Swagger UI):** http://127.0.0.1:8000/docs
- **Health check:** http://127.0.0.1:8000/health

### API endpoints

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/` | Public HVAC enquiry form |
| `POST` | `/api/leads` | Validate & save lead (supports optional `Idempotency-Key` header) |
| `GET` | `/dashboard` | Business lead dashboard (`status`, `q`, `limit`, `offset`) |
| `GET` | `/dashboard/leads/{lead_id}` | Lead details & status history |
| `GET` | `/api/leads` | Paginated lead list (`status`, `q`, `limit`, `offset`; newest first) |
| `GET` | `/api/leads/{lead_id}` | Single lead with activity timeline |
| `PATCH` | `/api/leads/{lead_id}/status` | Update status (`new`, `contacted`, `estimate_sent`, `booked`, `closed`) |
| `GET` | `/health` | Health & DB connectivity check |

---

## Running automated tests

Tests use an isolated temporary SQLite database and never send real emails:

```bash
pytest -v
```

---

## Optional SMTP setup

SMTP mode activates only when **all three** of these variables are non-empty:

- `SMTP_HOST`
- `SMTP_FROM_EMAIL`
- `BUSINESS_NOTIFICATION_EMAIL`

If any of those are blank, the app stays in **simulated console mode** and logs:

```text
[SIMULATED BUSINESS NOTIFICATION] Lead ID=... | Customer=... | Service=... | ZIP=...
```

In SMTP mode:
- Business notifications go to `BUSINESS_NOTIFICATION_EMAIL`.
- Customer acknowledgements use a fixed, reviewed template stating receipt only (not a confirmed appointment) and are sent **only** when `consent_to_acknowledgement` is `true`.
- Any SMTP failure is caught and logged safely (without secrets or tracebacks); **the saved lead is never deleted or rolled back**.
- Both API responses and the enquiry form UI distinguish between **lead saved** and **email sent / simulated / skipped / failed**.

---

## Production-readiness checklist

Before using anything derived from this demo with real customer data:

- [ ] Add authentication and role-based authorization for the dashboard and lead APIs.
- [ ] Enforce HTTPS/TLS termination and secure reverse proxy headers.
- [ ] Move from SQLite to a managed PostgreSQL database with automated backups and restore testing.
- [ ] Add database migrations (e.g., Alembic) instead of `create_all()`.
- [ ] Add rate limiting, CAPTCHA/bot protection, and CSRF protection where applicable.
- [ ] Configure structured audit logging with PII redaction and access monitoring.
- [ ] Define data-retention, deletion, and export policies.
- [ ] Publish an accurate privacy notice, consent language, and customer agreement.
- [ ] Move email delivery to a reliable transactional email provider with retries and bounce handling.
- [ ] Run security testing, dependency auditing, and legal/compliance review.
