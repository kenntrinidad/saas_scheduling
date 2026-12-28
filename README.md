
Run environment
python -m venv venv
venv\Scripts\activate
# pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8001

# credentials
admin@example.com
password@123

# To Test in Pytest
pytest tests/test_booking.py -v
pytest tests/test_client.py -v

# To check where running
netstat -ano | findstr :8001

# Sample Curl
curl.exe -X POST "http://127.0.0.1:8001/api/v1/auth/register" -H "Content-Type: application/json" -d '{\"email\":\"trinidad@example.com\",\"full_name\":\"rstrinidad\",\"password\":\"12345678\",\"mobile_number\":\"+639171234567\"}'

curl.exe -X POST "http://127.0.0.1:8001/api/v1/auth/login" -H "Content-Type: application/x-www-form-urlencoded" -d "grant_type=password&username=trinidad@example.com&password=12345678"

Token:
$token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ0cmluaWRhZEBleGFtcGxlLmNvbSIsImV4cCI6MTc4ODM0MDEwNX0._QyDVDGB4ol8iq4oMCNspWPk5Op-wejYSsftIAXc73A"

curl.exe -X POST "http://127.0.0.1:8001/api/v1/services" -H "Content-Type: application/json" -H "Authorization: Bearer $token" -d '{\"name\":\"Haircut\",\"duration_minutes\":30,\"price\":200,\"is_active\":true}'

127.0.0.1:8001/docs

Python Version should be 3.12 only

Phase 1
> created core
    > config.py
    > database.py
    > security.py
    > services.py
    > staff.py
    > user.py
> main.py

Issue:
> IR1 - Issue in running the environment
  - Findings: 
  -- recommended: Python 3.12
  -- config.py is config,py


Phase 1 Continuation
Step 7: Pydantic Schemas + Authentication
1. Pydantic Schemas
app/schemas/user.py
app/schemas/staff.py
app/schemas/client.py
app/crud/user.py


##Update from Claude
> app/models/user.py

Phase 2 - Staff Scheduling
done app/models/staff_schedule.py
done app/schemas/schedule.py
done app/services/availability.py
done app/api/v1/availability.py

#Return to Step 7
update app/models/client.py
done the Step7

Proceed Phase 3

# Salon / Barbershop / Spa Scheduling SaaS

A multi-tenant-ready appointment scheduling API for salons, barbershops, and
spas — appointment booking, staff scheduling, client management, and (soon)
payments. Built manually, phase by phase, to learn the architecture rather
than having it generated wholesale.

## Tech Stack

- **Python 3.14**
- **FastAPI** — web framework
- **PostgreSQL** — database
- **SQLAlchemy** — ORM
- **Pydantic v2** — request/response validation
- **passlib + bcrypt** — password hashing
- **python-jose** — JWT auth
- **pytest** — testing

## Architecture

```
saas_scheduling/                 <- project root
├── app/
│   ├── core/
│   │   ├── config.py            <- Settings (reads .env)
│   │   ├── database.py          <- SQLAlchemy engine/session/Base
│   │   └── security.py          <- password hashing, JWT create/decode
│   ├── models/                  <- SQLAlchemy models (DB tables)
│   │   ├── user.py
│   │   ├── staff.py
│   │   ├── client.py
│   │   ├── service.py
│   │   ├── staff_schedule.py    <- StaffSchedule + StaffTimeOff
│   │   └── appointment.py       <- Appointment + AppointmentService + AppointmentStatus enum
│   ├── schemas/                 <- Pydantic request/response models
│   │   ├── user.py
│   │   ├── staff.py
│   │   ├── client.py
│   │   ├── service.py
│   │   ├── schedule.py          <- StaffSchedule + StaffTimeOff schemas, TimeSlot
│   │   └── appointment.py
│   ├── crud/                    <- DB access functions, one file per model
│   │   ├── user.py
│   │   ├── staff.py
│   │   ├── client.py
│   │   ├── service.py
│   │   ├── schedule.py
│   │   └── appointment.py
│   ├── services/                <- business logic that doesn't fit a single CRUD file
│   │   ├── availability.py      <- computes open time slots for staff+service+date
│   │   └── booking.py           <- appointment creation + double-booking conflict checks
│   ├── api/
│   │   ├── deps.py              <- get_db, get_current_user, get_current_owner
│   │   └── v1/
│   │       ├── auth.py          <- register / login / me
│   │       ├── availability.py
│   │       ├── services.py
│   │       ├── clients.py
│   │       ├── staff.py
│   │       ├── schedule.py      <- staff-schedules, staff-time-off
│   │       └── appointments.py  <- book appointment, update status
│   └── main.py                  <- FastAPI app, router registration, table creation
├── tests/
│   └── test_booking.py          <- pytest suite for booking.py conflict logic
├── pytest.ini                   <- sets pythonpath = . so tests can import app.*
└── .env                         <- SECRET_KEY, DATABASE_URL (not committed)
```

## Setup

```powershell
# from project root
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install fastapi uvicorn sqlalchemy psycopg2-binary "pydantic[email]" pydantic-settings passlib python-jose pytest
pip install "bcrypt==4.0.1"   # newer bcrypt breaks passlib's version detection
```

Create `.env` in the project root:
```dotenv
SECRET_KEY=<a real random value — generate with: python -c "import secrets; print(secrets.token_hex(32))">
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60
DATABASE_URL=postgresql://<user>:<password>@localhost:5432/<dbname>
```

Run the server:
```powershell
python -m uvicorn app.main:app --reload --port 8001
```
Swagger UI: `http://127.0.0.1:8001/docs`

In a separate terminal, start the scheduling web UI from the repository root:

```powershell
npm --prefix saassched-frontend run dev -- --hostname 127.0.0.1 --port 3000
```

Open [the scheduling UI](http://127.0.0.1:3000/). Port `8001` serves the API only; port `8000` is left available for the AI Webtool.

The frontend uses `NEXT_PUBLIC_API_URL` from `saassched-frontend/.env.local`.
For a browser on another device, the API URL must use the development machine's
LAN address, and Uvicorn must listen on that interface. If you use a different
frontend address or port, add its full origin to `ADDITIONAL_FRONTEND_ORIGINS`
in the backend `.env`. Use commas to separate multiple origins.

Run tests:
```powershell
pytest tests/test_booking.py -v
```

## Auth Model

- From the sign-in page, choose **Create a business account**. The API accepts
  `business_name`, `email`, `mobile_number`, and `password` at `POST /api/v1/auth/register`.
  Signup creates the first owner and a dedicated PostgreSQL schema in one
  transaction. User accounts and workspace memberships live in the `saas_sched` schema.
- The backend resolves the workspace from the signed-in account and qualifies
  business queries with its schema. For local setup, the database role needs
  permission to create schemas in the configured database.
- Each business can open its own public booking page from **Booking Requests**.
  Share the `/book/{slug}` link with customers. The workspace slug is also
  returned by `GET /api/v1/auth/me`.
- Staff profiles can be created without a login. A staff login must have a
  workspace membership and can only be linked within that workspace.
- JWT bearer tokens, 60-minute expiry by default.
- `get_current_owner` dependency enforces owner-only actions (creating staff
  profiles, services, staff schedules).

### Account settings and SMS sign-in

Owners can edit their business name, sign-in email, and mobile number in
**Account settings**. Platform administrators can edit their own email and mobile number.
Existing sessions require a fresh sign-in after the upgrade. Changes to an email,
mobile number, or password also revoke the account's prior sessions.

To roll out SMS verification, keep `SMS_OTP_REQUIRED=false` while existing
owners and admins add their mobile numbers. For a verified owner or admin who
needs support enrollment or recovery, confirm identity and number ownership
before running this command against the intended database:

```powershell
python -m app.platform_admin --enroll-mobile --email owner@example.com --mobile +639171234567
```

Configure the backend secrets `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and
`TWILIO_VERIFY_SERVICE_SID` from your [Twilio Verify service](https://www.twilio.com/docs/verify/api).
Enable SMS for the countries your users are in and configure Verify's rate
limits and fraud protection. Then set `SMS_OTP_REQUIRED=true` and restart the API.
Owner and admin sign-ins require an approved SMS code before the API issues an
access token. Accounts without a number need support enrollment once enforcement
is on. Mobile changes from Account settings require an SMS code sent to the new number.

### SaaS subscriptions and Platform Admin

Set the following in the backend `.env` before you accept customer payments.

| Setting | Value |
|---|---|
| `SAAS_MONTHLY_PLAN_NAME` | The customer-facing plan name. Defaults to `Monthly`. |
| `SAAS_MONTHLY_AMOUNT` | Your monthly price as a positive decimal, with at most two decimal places. There is no default price. |
| `SAAS_CURRENCY` | A three-letter currency code. Defaults to `PHP`. |
| `SAAS_PAYMENT_INSTRUCTIONS` | Instructions for paying and finding the transaction reference. |
| `SAAS_SUPPORT_EMAIL` | The support address shown to business owners on the billing page. |

The API applies the shared PostgreSQL migrations on startup. Back up the
database before upgrading. The
configured database role needs permission to create the shared tables as
well as workspace schemas. Restart after changing the plan configuration.
Existing payment submissions retain the price and currency quoted when they
were submitted.

On older deployments with text user IDs, the app uses the existing ID type for
new account references. The subscription migration preserves those IDs.
The `0002_legacy_account_fields` migration adds missing account fields and
keeps legacy users active only when their existing status is `active`.
Accounts with no recorded status require explicit activation.

Grant Platform Admin access to a trusted, existing active account from the
backend environment. Public registration only grants business owner access.

```powershell
python -m app.platform_admin --email admin@example.com
```

To create a separate platform account without a business, add
`--create-account`. The command prompts for its password.

Sign in and open `/admin`. Search for a business and select it to see its
payments and admin activity. Compare each reference and amount with the
payment you actually received before selecting **Review and confirm**. To
renew, the owner submits a new reference from `/billing`. Early renewals add
one calendar month after the current access end. Use **Reject** with a reason
if the owner needs to correct a submission.

**Suspend workspace** pauses scheduling and public booking immediately
for new requests. The business owner can still sign in to billing. Restoring
the workspace resumes scheduling if its paid period or trial is still valid.

#### Rollout for existing businesses

Businesses present before the revision keep their access and are marked
**Rollout access**. Review them from Platform Admin and confirm a payment or
grant a fixed trial to move each one onto a subscription with an end date.
New registrations enter the pending billing flow immediately. The migration
preserves workspace IDs, booking links, and existing scheduling records.

#### Verify on a disposable database

Create an empty PostgreSQL database for this check. Set both variables to
its connection URL and supply a test secret, then run the targeted suite.
The billing acceptance check refuses a database with existing public tables.

```powershell
$env:DATABASE_URL = '<empty local PostgreSQL database URL>'
$env:SAAS_TEST_DATABASE_URL = $env:DATABASE_URL
$env:SECRET_KEY = '<test secret>'
python -B -m pytest -q tests/test_saas_subscriptions.py tests/test_auth.py tests/test_client.py tests/test_booking.py
```

### Upgrade an existing single-business database

Fresh databases provision a schema automatically for each signup. To keep
existing data, stop the old app and back up the database, then run the following
against a database that contains the original single business. Use the email
of its existing owner and list each staff login that should retain access.
The database role must be able to move the original tables.

```powershell
python -m app.migrate_legacy_workspace --owner-email owner@example.com --business-name "Example Salon" --staff-email staff@example.com
```

The command moves the existing scheduling tables and their records into one
workspace in a transaction. It preserves record IDs and prints the new booking
path. For existing databases that already contain more than one business in
the same tables, establish record ownership before migrating.

## API Surface (Phases 1–3)

| Area | Endpoints |
|---|---|
| **Auth** | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| **Services** | `POST /services` (owner), `GET /services`, `GET /services/{id}` |
| **Clients** | `POST /clients`, `GET /clients`, `GET /clients/{id}`, `PATCH /clients/{id}` |
| **Staff** | `POST /staff` (owner), `GET /staff`, `GET /staff/{id}`, `PATCH /staff/{id}` (owner) |
| **Schedule** | `POST /staff-schedules` (owner), `POST /staff-time-off` (owner) |
| **Availability** | `GET /availability?staff_id=&service_id=&target_date=` |
| **Appointments** | `POST /appointments`, `PATCH /appointments/{id}/status` |

## Key Business Rules Implemented

- A staff member cannot be double-booked at an overlapping time.
- A client cannot be double-booked at an overlapping time (across different staff).
- Service duration determines slot size and appointment length.
- An appointment must have at least one service.
- Manually scheduled staff time-off removes that staff member's availability
  for that date entirely.
- Booked appointments are excluded from the availability engine's returned slots.

## Known Gaps / Deferred Work

- **No staff invitation endpoint.** The owner can create a staff profile without
  a login. The API has no self-service way to add an existing account to a workspace.
- **No appointment listing endpoints** (by date / staff / client) — only
  create and status-update exist so far.
- **Double-booking check has a small race-condition window** — two
  simultaneous requests could theoretically both pass the conflict check
  before either commits. Fine at normal booking traffic; a full fix would
  use a Postgres `EXCLUDE USING gist` constraint.
- **Pydantic v1-style `class Config` deprecation warnings** — should migrate
  to `model_config = ConfigDict(...)` across schema files.
- **`declarative_base()` deprecation warning** — should import from
  `sqlalchemy.orm` instead of the legacy path.
- **Schema changes for existing tenants require migrations.** Provisioning creates
  new schemas from the models. Future changes to scheduling tables must also
  be applied to each existing workspace.

## Roadmap

- [x] **Phase 1** — Foundation (project setup, base models, JWT auth, CRUD basics)
- [x] **Phase 2** — Staff Scheduling (working hours, manual time-off, availability engine)
- [x] **Phase 3** — Appointment Booking (booking, double-booking prevention, status workflow)
- [ ] **Phase 4** — Client Management / CRM (full profile, appointment history, notes/preferences/tags, search & filter)
- [ ] **Phase 5** — Payment Processing (record payments, multiple methods, totals from services, basic sales reports)
- [ ] **Phase 6** — Polish & Safety (error handling, input validation, role-based access, dashboard endpoints)


# UI
download and install the node.js
npx create-next-app@latest saassched-frontend





