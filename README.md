# AssetGuard IT: Data Redundancy Removal System

A cloud-ready **IT Asset Management System** that stops organizations from
registering the same IT equipment twice. Every new record is checked against
the database before it is saved. Exact duplicates and conflicting identifiers
are blocked, look-alike records go to a person for review, and only unique,
verified records are stored.

Built for the **CodeAlpha Cloud Computing internship, Project 1: Data
Redundancy Removal System**.

![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.1-D71F00)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-4169E1?logo=postgresql&logoColor=white)
![Tests](https://img.shields.io/badge/tests-153%20passed%2C%204%20skipped-success)

---

## Contents

- [Internship requirements](#internship-requirements)
- [Features](#features)
- [Screenshots and live demo](#screenshots-and-live-demo)
- [Architecture](#architecture)
- [Application workflow](#application-workflow)
- [How duplicate detection works](#how-duplicate-detection-works)
- [Database design](#database-design)
- [Security](#security)
- [Installation (local)](#installation-local)
- [Deployment (Neon + Render)](#deployment-neon--render)
- [Testing results](#testing-results)
- [Known limitations](#known-limitations)
- [Future improvements](#future-improvements)
- [Project structure](#project-structure)

---

## Internship requirements

| Requirement | How AssetGuard IT meets it |
|---|---|
| **Identify redundant data** | The Asset ID and serial number are normalized (trimmed, uppercased) and looked up before saving. When both match the same record, the attempt is classified as **Duplicate data** and blocked. |
| **Identify false positives** | Equipment with a similar manufacturer, model and name, but new identifiers, is flagged as a **Possible false positive**. A person decides: a different device of the same model, or the same device typed differently. |
| **Validate new records against existing records** | Every registration and every edit is checked against all other records: exact identifiers first, then similarity (registrations only, see [limitations](#known-limitations)). |
| **Prevent duplicate entries in the cloud database** | The application checks first, and the database `UNIQUE` constraints enforce the same rules again, so simultaneous requests can't slip through. One-time form tokens stop double submissions. The same code runs on SQLite locally and PostgreSQL (Neon) in the cloud. |
| **Store only unique and verified records** | A record is saved only when it is **Unique**, or after a reviewer confirms it is a different physical device. Duplicate, conflicting and invalid records are never saved. |
| **Maintain database accuracy and efficiency** | Server-side validation, consistent spelling reuse ("dell" is saved as the existing "Dell"), single-transaction writes with rollback, indexed filter columns, an append-only audit log, and a similarity search that reads only the columns it compares. |

## Features

- **Dashboard** with real database counts: total assets, duplicate attempts
  prevented, verified unique assets, assets requiring verification, recent
  registrations, detection activity and equipment by department. All counts
  start at zero; nothing is invented.
- **Register, edit and delete equipment.** Deleting asks for confirmation
  first.
- **Five-way classification** of every new record: unique, duplicate,
  conflicting, possible false positive or invalid. Each result comes with a
  clear message and the matching records.
- **Review step** for possible false positives: *Confirm and register* or
  *Same equipment: don't register*.
- **Audit log** of every detection decision, with filters.
- **Inventory** search across all text fields, with department and status
  filters and sorting.
- **Administrator authentication** with hashed passwords, account lockout,
  secure sessions and CSRF protection.
- **Cloud-ready:** PostgreSQL on Neon, Gunicorn on Render, a `/health`
  endpoint, and safe automatic table creation.
- **Responsive layout** from 320 px phones to desktop. On phones, tables turn
  into cards and the sidebar becomes a slide-in menu.

---

## Screenshots and live demo

**Live demo:** *not deployed yet.* The app is ready for Neon + Render (see
[Deployment](#deployment-neon--render)). Add the Render URL here once it is
live and verified.

| Screen | Image |
|---|---|
| Dashboard | *to be added:* `docs/screenshots/dashboard.png` |
| Possible false positive review | *to be added:* `docs/screenshots/review.png` |
| Duplicate / conflict blocked | *to be added:* `docs/screenshots/blocked.png` |
| Inventory (desktop and mobile) | *to be added:* `docs/screenshots/inventory.png` |
| Audit log | *to be added:* `docs/screenshots/audit-log.png` |
| Sign-in page | *to be added:* `docs/screenshots/login.png` |

To add a screenshot, save it in `docs/screenshots/` and replace the text in
the table with `![Dashboard](docs/screenshots/dashboard.png)`. Use the
fictional demo data (`flask --app run seed-demo`), and never show `.env`, the
Render environment page or the Neon connection string.

---

## Architecture

```mermaid
flowchart LR
    user(["Administrator<br/>browser (desktop / mobile)"])

    subgraph render["Render web service (free plan)"]
        gunicorn["Gunicorn<br/>gunicorn.conf.py"]
        subgraph flask["Flask application (app/)"]
            security["security.py<br/>CSRF + security headers"]
            auth["auth.py<br/>login guard, sessions"]
            routes["routes/<br/>dashboard · equipment · audit"]
            service["services/equipment.py<br/>validation, transactions, audit log"]
            detection["services/detection.py<br/>duplicate-detection algorithm"]
            orm["SQLAlchemy models<br/>models.py"]
        end
        health["GET /health"]
    end

    subgraph data["Database"]
        neon[("PostgreSQL on Neon<br/>(cloud)")]
        sqlite[("SQLite<br/>instance/assets.db (local)")]
    end

    user -- "HTTPS" --> gunicorn --> security --> auth --> routes
    routes --> service --> detection
    service --> orm
    detection --> orm
    orm -- "DATABASE_URL set" --> neon
    orm -.->|"DATABASE_URL empty (development)"| sqlite
    health --> orm
```

| Layer | Responsibility |
|---|---|
| `wsgi.py` / `gunicorn.conf.py` | Production entry point. Creates missing tables once, before the workers start. |
| `app/__init__.py` | Application factory: configuration, security, authentication, blueprints, `/health`, error pages. |
| `app/config.py` | Development, production and test settings. Production refuses to start without a strong `SECRET_KEY` and PostgreSQL. |
| `app/security.py`, `app/auth.py` | CSRF tokens, security headers, login, logout and the login guard. |
| `app/routes/` | Thin HTTP layer: reads the request, calls a service, renders a template. |
| `app/services/detection.py` | The classification algorithm, independent of HTTP. |
| `app/services/equipment.py` | Validation, normalization, transactions, audit logging, queries and statistics. |
| `app/models.py` | Tables, `UNIQUE`/`CHECK` constraints and indexes. |

---

## Application workflow

1. **Sign in.** Every page except `/login` and `/health` needs an
   administrator session. Visitors who aren't signed in are sent to the
   sign-in page, then returned to the page they asked for.
2. **Register equipment.** The form asks for Asset ID, equipment name,
   manufacturer, model, serial number, department and registration date. The
   browser checks the fields instantly, and the server checks them again.
3. **Classify.** The server normalizes the data and runs the detection
   algorithm (below).
4. **Act on the result:**
   - **Unique:** saved as *verified* and shown in the inventory.
   - **Duplicate / Conflicting:** blocked. The message names the existing
     record and the event is written to the audit log.
   - **Invalid:** the form comes back with the problem fields highlighted.
   - **Possible false positive:** the similar records are shown side by side,
     and the administrator chooses:
     - *Confirm and register* (after ticking "this is a different physical
       device"): saved as verified, and logged as *confirmed as different
       equipment*.
     - *Same equipment: don't register*: nothing is saved, and the attempt is
       logged as *rejected after review*, a prevented duplicate.
5. **Maintain.** Records can be searched, filtered, edited (identifiers are
   checked again) and deleted after confirmation. An administrator can mark a
   record *pending* (needs review) while editing it.
6. **Monitor.** The dashboard and audit log show how many duplicates and
   conflicts were prevented and every decision taken.

```mermaid
flowchart TD
    A["Submit registration form"] --> T{"One-time form token<br/>already used?"}
    T -- yes --> R["Ignored: repeated submission<br/>(logged)"]
    T -- no --> V{"All fields valid?"}
    V -- no --> I["INVALID<br/>show field errors"]
    V -- yes --> N["Normalize<br/>trim, collapse spaces, uppercase IDs"]
    N --> E{"Asset ID or serial number<br/>already in the database?"}
    E -- "both on the same record" --> D["DUPLICATE<br/>blocked + logged"]
    E -- "one, or two different records" --> C["CONFLICT<br/>blocked + logged"]
    E -- no --> S{"Similar manufacturer,<br/>model and name?"}
    S -- no --> U["UNIQUE<br/>saved as verified"]
    S -- yes --> P["POSSIBLE FALSE POSITIVE<br/>show similar records"]
    P -- "Confirm: different device" --> RC{"Any new similar record<br/>since the review?"}
    RC -- no --> UV["Saved as verified<br/>logged: confirmed"]
    RC -- yes --> P
    P -- "Same equipment" --> X["Not saved<br/>logged: rejected after review"]
```

---

## How duplicate detection works

Every new record goes through these steps. The first one that applies decides
the result.

1. **Validate.** Every field is required, with length limits. IDs may only
   use letters, digits and `- _ . /`. The date must be real, from 1990 or
   later, and not in the future. Any failure gives **Invalid data**.
2. **Normalize.** Spaces are trimmed and collapsed in every field. Asset IDs
   and serial numbers are uppercased, so `" sn-001 "` and `"SN-001"` are the
   same value.
3. **Exact check.** The Asset ID and serial number are looked up:
   - Both belong to the same record: **Duplicate data**, blocked.
   - Only one matches, or they belong to two different records:
     **Conflicting data**, blocked.
4. **Similarity check.** Manufacturer, model and name are compared with
   every record:
   - Case, spaces and punctuation are ignored (`Latitude-5440` =
     `LATITUDE 5440`). Company suffixes are ignored too (`Dell Inc.` = `Dell`).
   - The **digits in the model must be identical**: `Latitude 5440` is not
     `Latitude 5450`.
   - Model similarity must be at least 0.90 and manufacturer similarity at
     least 0.80. The weighted score (model 40%, manufacturer 35%, name 25%)
     must be at least 0.75. Small typos such as `Lattitude` are tolerated.
   - A match gives a **Possible false positive**, which needs review.
5. Otherwise the record is **Unique data** and is saved.

**Guarantees**

- No confirmation can override the Asset ID or serial-number rules. The
  database `UNIQUE` constraints enforce them a second time, so if two
  requests arrive at the same moment with the same identifiers, only one is
  saved.
- A confirmation covers only the records that were reviewed. If a new
  similar record appears in the meantime, the user must review again.
- A "same equipment" decision is checked again on the server and counted
  only once, even after a double click or a hand-made request.
- Every form carries a one-time token saved in the same transaction as the
  data, so a double click or a second tab can never save it twice.

**Example** (from the test suite)

| Step | Input | Result |
|---|---|---|
| 1 | `LT-1001`, `SN001`, Dell Latitude 5440 | Unique, saved |
| 2 | `LT-1001`, `SN001` again | Duplicate, blocked |
| 3 | `LT-1001`, `SN999` | Conflict (Asset ID taken), blocked |
| 4 | `LT-1002`, `SN002`, dell latitude 5440 | Possible false positive, review |
| 5 | Step 4, confirmed as a different device | Saved as verified |
| 6 | `LT-1003`, `SN003`, Dell Latitude 5450 | Unique (different model number) |

---

## Database design

```mermaid
erDiagram
    EQUIPMENT {
        int id PK
        string asset_id UK "uppercase, UNIQUE"
        string serial_number UK "uppercase, UNIQUE"
        string equipment_name
        string manufacturer
        string model
        string department "indexed"
        date registration_date
        string status "verified or pending (CHECK), indexed"
        datetime created_at
        datetime updated_at
    }
    AUDIT_LOG {
        int id PK
        string event "5 allowed values (CHECK), indexed"
        string action "register or edit"
        string asset_id
        string serial_number
        string matched_asset_ids
        string details
        datetime created_at "indexed"
    }
    SUBMISSION_TOKENS {
        int id PK
        string token UK "one-time form token"
        string equipment_asset_id
        datetime created_at
    }
    ADMIN_USERS {
        int id PK
        string username UK
        string password_hash "salted scrypt"
        bool is_active
        int session_version
        int failed_logins
        datetime locked_until
        datetime last_login_at
    }
```

- The audit log only ever has rows added. It stores the attempted values and
  the Asset IDs that matched, rather than foreign keys, so the history stays
  intact when equipment is later edited or deleted.
- Constraint names follow a fixed naming convention, so the schema behaves
  the same on SQLite and PostgreSQL.
- Every write is a single transaction. On any database error it is rolled
  back and the user sees a clear message. Nothing is half-saved.

---

## Security

- **Authentication:** every route except `/login`, `/health` and static files
  requires a signed-in administrator.
- **Passwords:** salted **scrypt** hashes, at least 12 characters, and must not
  contain the username. After **5 failed logins** the account is locked for 15
  minutes. Wrong usernames and wrong passwords get the same message and the
  same timing.
- **Sessions:**
  - The session is regenerated at sign-in (prevents session fixation).
  - Cookies are `HttpOnly`, `SameSite=Lax` and `Secure` in production, and
    expire after 8 hours.
  - Changing a password signs that user out everywhere.
  - Redirects after sign-in only go to pages on this site.
- **CSRF:** a token is required on every POST, PUT, PATCH and DELETE.
  Sign-out is POST-only.
- **Headers:** Content-Security-Policy with no inline scripts,
  `X-Frame-Options: DENY`, `nosniff`, Referrer-Policy, Permissions-Policy,
  HSTS on HTTPS, and `Cache-Control: no-store` on pages.
- **Configuration:**
  - Secrets come from environment variables only. `.env` is git-ignored and
    `.env.example` contains placeholders.
  - Production refuses to start with a weak or missing `SECRET_KEY`, or
    without PostgreSQL.
  - `/health` never reveals connection details.

---

## Installation (local)

Requirements: Python 3.14 and Git. Commands are for Windows PowerShell; on
macOS or Linux, use `source .venv/bin/activate` and `cp`.

```powershell
git clone https://github.com/kimasetm/DataRedundancyRemoval.git
cd DataRedundancyRemoval
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env        # leave DATABASE_URL empty to use SQLite

flask --app run create-admin  # choose a username and a 12+ character password
flask --app run seed-demo     # optional: 10 fictional DEMO- records
python run.py
```

Open <http://127.0.0.1:5000> and sign in. The SQLite database is created at
`instance/assets.db`, which is not committed.

| Command | Purpose |
|---|---|
| `flask --app run init-db` | Create missing tables. Never changes or deletes existing data. |
| `flask --app run create-admin` | Create an administrator (hidden password prompt). |
| `flask --app run reset-admin-password` | Set a new password and sign that user out everywhere. |
| `flask --app run seed-demo` / `remove-demo` | Add or remove the fictional `DEMO-` records only. |

## Deployment (Neon + Render)

The full step-by-step guide is in **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**.
In short:

1. Create a free **Neon** project and copy its pooled connection string.
2. Merge `dev` into `main`. Render deploys `main`.
3. Create a free **Render** web service from this repository:
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn -c gunicorn.conf.py wsgi:app`
   - Health check path: `/health`
4. Set the environment variables in the Render dashboard: `APP_ENV=production`,
   `SECRET_KEY` (use **Generate**), `DATABASE_URL` (Neon), and, for the first
   deploy only, `ADMIN_USERNAME` / `ADMIN_PASSWORD`.
5. Deploy, sign in, then remove `ADMIN_PASSWORD` from Render.
6. Check that data persists: register an item, restart the service, and
   confirm the item is still there and appears in the Neon SQL editor.

| Variable | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | Production | Neon PostgreSQL URL. Leave empty locally to use SQLite. |
| `SECRET_KEY` | Production | Signs session cookies. At least 32 random characters. |
| `APP_ENV` | Production | `production`. Detected automatically on Render. |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | First deploy only | Create the first administrator if none exists. |

---

## Testing results

Results from running the test suite locally on **18 December 2026**
(Windows 11, Python 3.14.5, pytest 9.2.0, in-memory SQLite):

```text
$ python -m pytest
153 passed, 4 skipped in 6.45s
```

| Test file | Tests | What it covers |
|---|---:|---|
| `test_detection.py` | 40 | Every classification category, normalization, similarity rules, review confirm/reject, re-review when a new similar record appears, simultaneous submissions, repeated submissions, audit log, statistics |
| `test_auth.py` | 40 | Route protection, login/logout, lockout, cookie flags, session fixation, password change, open-redirect protection, CLI commands |
| `test_database.py` | 36 | Validation, `UNIQUE`/`CHECK` constraints, create/update/delete, rollback on errors, search and filters, demo data |
| `test_deployment.py` | 22 | Production safety checks, HTTPS cookies and HSTS, health check, safe initialization, schema check, persistence across restarts, Gunicorn hook, no secrets in config files |
| `test_dashboard.py` | 15 | Pages render, real (zero) statistics, CSRF enforcement, security headers |
| `test_postgres.py` | 4 | **Skipped:** these tests run only when `TEST_DATABASE_URL` points to a PostgreSQL test database |

Manual checks done in Chrome against the local development server:

- **Sign-in:** redirect to sign-in, wrong password rejected, sign-in, sign-out.
  No console errors with the Content Security Policy active.
- **Duplicate detection:**
  - A lowercase look-alike of an existing printer was flagged as a possible
    false positive (100% similar).
  - "Same equipment" was double-clicked, and exactly one *rejected after
    review* entry was logged.
  - A serial number typed in lowercase with extra spaces was blocked as a
    conflict.
- **Layout:** all pages were measured at widths from 320 to 1536 px with no
  horizontal page overflow. This review fixed an overflow on tablet widths.

**Not yet verified:** the app has not been deployed. Gunicorn (which doesn't
run on Windows), a live Neon connection and Render hosting have not been
tested end to end. The Gunicorn startup hook and the production configuration
are covered by automated tests; the PostgreSQL tests are ready to run against
a Neon test database.

Run the tests yourself:

```powershell
python -m pytest
```

---

## Known limitations

- **Similarity search scans every record** (four columns each) in Python. This
  is fast for thousands of assets, but would need a database-side search
  (e.g. PostgreSQL `pg_trgm`) for very large inventories.
- **Edits only re-check identifiers.** Changing an existing record's
  manufacturer or model does not run the similarity review.
- **No MAC address field.** Uniqueness is enforced on the Asset ID and serial
  number only.
- **Single role.** Every signed-in user is a full administrator. There is no
  read-only role, self-service sign-up or password reset by email.
- **No migrations tool.** New tables are created automatically, but changes to
  existing tables need manual SQL. The app detects an outdated schema and
  stops with a clear message instead of guessing.
- **Free-tier cold starts.** Render's free service sleeps after about 15
  minutes without visitors, and Neon's free database pauses after about 5
  minutes. The first request afterwards is slow.
- **Login lockout is per account, not per IP address,** so someone could keep
  an account locked by repeatedly guessing its password.

## Future improvements

- Database migrations with Flask-Migrate (Alembic).
- MAC address and other unique hardware identifiers.
- Bulk CSV import with a duplicate report before anything is saved.
- PostgreSQL trigram similarity search for large inventories.
- Roles (viewer, editor, administrator) and per-user audit attribution.
- Rate limiting by IP address, and multi-factor authentication.
- Running the edit form through the full similarity review.
- CSV/PDF export of the inventory and the audit log.
- Continuous integration (GitHub Actions) running the tests on SQLite and
  PostgreSQL for every pull request.

---

## Project structure

```
app/
  __init__.py            application factory, /health, error pages
  config.py              development / production / test settings
  extensions.py          SQLAlchemy instance with portable constraint names
  models.py              Equipment, AuditLog, SubmissionToken, AdminUser
  auth.py                login, logout, sessions, password hashing, lockout
  security.py            CSRF protection and security headers
  database.py            safe initialization, schema check, health check
  commands.py            init-db, create-admin, reset-admin-password, demo data
  services/detection.py  duplicate-detection algorithm
  services/equipment.py  validation, transactions, audit log, queries
  routes/                dashboard, equipment (inventory/register/edit/delete), audit log
  templates/             Jinja templates and partials
  static/                css/style.css, js/app.js
tests/                   pytest suite (see Testing results)
docs/
  DEPLOYMENT.md          Neon + Render deployment guide
  DEMO_SCRIPT.md         short video demonstration script
run.py                   local development server
wsgi.py                  production entry point (Gunicorn)
gunicorn.conf.py         Gunicorn settings for Render
render.yaml              optional Render Blueprint (free plan, no secrets)
.env.example             placeholder settings (copy to .env, never commit .env)
```

---

Built by **kimasetm** for the CodeAlpha Cloud Computing internship.
