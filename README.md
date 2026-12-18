# DataRedundancyRemoval

**AssetGuard IT**: a cloud-based IT Asset Management System that stops
organizations from registering duplicate IT equipment.

Built for the CodeAlpha Cloud Computing internship (Project 1: Data Redundancy
Removal System).

## Features

- Dashboard with live database counts: registered assets, duplicate attempts
  prevented, verified unique assets, assets requiring verification, and
  equipment by department
- Register, edit and delete equipment (deleting asks for confirmation first)
- Server-side validation of every field, plus instant checks in the browser
- Duplicate detection that classifies every new record as unique, duplicate,
  possible false positive (needs review) or conflicting/invalid
- Review step for similar equipment: confirm it is a different device, or
  reject it as the same one
- Protection against double submissions (one-time form tokens)
- Audit log of every detection decision
- Inventory search across all text fields, with department and status
  filters and sorting
- Transactions with rollback and clear error messages if the database fails
- Administrator sign-in with hashed passwords, secure sessions, lockout after
  repeated failures, and CSRF protection on every form
- Ready for Render (Gunicorn) and Neon PostgreSQL, with a `/health` endpoint
- Responsive layout for desktop and mobile

## Tech stack

Python · Flask · SQLAlchemy · HTML/CSS/JavaScript · SQLite (local) ·
PostgreSQL on Neon (cloud) · Render (hosting) · Pytest

## Run locally (Windows / PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # optional: set SECRET_KEY
python run.py
```

Create your administrator account once. The password prompt is hidden:

```powershell
flask --app run create-admin
```

Open http://127.0.0.1:5000 and sign in. The SQLite database is created
automatically at `instance/assets.db`, which is not committed to git.

### Demo data

Ten fictional equipment records (Asset IDs start with `DEMO-`) can be added
and removed at any time. Removal only deletes `DEMO-` records.

```powershell
flask --app run seed-demo
flask --app run remove-demo
```

## How duplicate detection works

Every new record goes through these steps. The first one that applies decides
the result.

1. **Validate.** Missing or badly formatted fields make it **Invalid data**.
2. **Normalize.** Asset IDs and serial numbers are uppercased and trimmed, and
   extra spaces are removed from every field.
3. **Exact check.** The Asset ID and serial number are looked up in the
   database.
   - Both belong to the same record: **Duplicate data**, blocked.
   - Only one matches, or they belong to two different records:
     **Conflicting data**, blocked.
4. **Similarity check.** Manufacturer, model and name are compared with every
   record, ignoring case, spaces, punctuation and company suffixes such as
   "Inc.".
   - Model numbers must be identical (5440 is not 5450).
   - Small typos are tolerated ("Lattitude").
   - A close match makes it a **Possible false positive**, which needs review.
5. Otherwise it is **Unique data** and is saved.

A possible false positive is never saved automatically. The user sees the
similar records and chooses one of two options:

- **Confirm and register**, after ticking "this is a different physical
  device". It is saved as verified.
- **Same equipment: don't register.** Nothing is saved, and the attempt counts
  as a prevented duplicate.

If another similar record appears before the user confirms, they must review
again.

No confirmation can override the Asset ID or serial-number rules, which the
database also enforces with `UNIQUE` constraints. Every registration form
carries a one-time token saved in the same transaction as the equipment, so a
double click or a second tab can never save the same form twice. Every
decision is written to the audit log (`/audit-log/`).

## Database

| Table | Purpose |
|---|---|
| `equipment` | One row per registered item. `asset_id` and `serial_number` are stored uppercase and are `UNIQUE`. `status` is `verified` or `pending` (enforced by a `CHECK` constraint). `department` and `status` are indexed for filtering. |
| `audit_log` | One row per detection decision: duplicate blocked, conflict blocked, rejected after review, confirmed as different equipment, repeated submission ignored. Rows are only ever added. |
| `submission_tokens` | One-time form tokens (`UNIQUE`) that stop the same form from being saved twice. |

| `admin_users` | Administrators: username, salted scrypt password hash, lockout counters and session version. |

Set `DATABASE_URL` to use PostgreSQL (Neon) instead of SQLite. Neon's
`postgresql://` URL is used as-is through the psycopg 3 driver.

## Deployment

See **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** for step-by-step instructions
covering Neon, Render, environment variables, deploying, and checking that
data persists.

| File | Purpose |
|---|---|
| `wsgi.py` | Production entry point |
| `gunicorn.conf.py` | Gunicorn settings; creates missing tables once before the workers start |
| `render.yaml` | Optional Render Blueprint (free plan, no secrets) |
| `.python-version` | Python 3.14 for Render |
| `.env.example` | Placeholder settings. Copy it to `.env`, which is never committed |

## Security

- Every page except `/login` and `/health` requires an administrator to be
  signed in.
- Passwords are stored as salted scrypt hashes. Five wrong passwords lock the
  account for 15 minutes.
- Session cookies are signed, HttpOnly, SameSite=Lax, Secure on HTTPS, and
  expire after 8 hours. Signing in starts a new session, and changing a
  password signs out that user's existing sessions.
- Every form carries a CSRF token. Pages send security headers (CSP, HSTS,
  X-Frame-Options and others).
- In production the app refuses to start without a strong `SECRET_KEY` and a
  PostgreSQL `DATABASE_URL`.

## Run tests

```powershell
python -m pytest
```

The PostgreSQL tests in `tests/test_postgres.py` are skipped unless
`TEST_DATABASE_URL` points to a separate test database. See
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#optional-run-the-postgresql-tests).

## Project structure

```
app/
  __init__.py           application factory, health check, error pages
  config.py             development / production / test settings
  auth.py               administrator login, logout, sessions, passwords
  security.py           CSRF protection and security headers
  database.py           safe initialization, schema check, health check
  extensions.py         SQLAlchemy instance with portable constraint names
  models.py             Equipment and DuplicateAttempt tables
  commands.py           init-db, create-admin, reset-admin-password, demo data
  services/detection.py duplicate-detection algorithm (classification)
  services/equipment.py validation, saving, audit log, queries
  routes/dashboard.py   dashboard page
  routes/equipment.py   inventory, register, edit and delete pages
  routes/audit.py       audit log page
  templates/            Jinja HTML templates
  static/               CSS and JavaScript
tests/                  pytest suite
run.py                  local entry point (development server)
wsgi.py                 production entry point (Gunicorn)
docs/DEPLOYMENT.md      Neon + Render deployment guide
```
