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
- Duplicate prevention on Asset ID and serial number (ignores case and
  surrounding spaces), enforced by database `UNIQUE` constraints as well
- Inventory search across all text fields, with department and status
  filters and sorting
- Transactions with rollback and clear error messages if the database fails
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

Open http://127.0.0.1:5000. The SQLite database is created automatically at
`instance/assets.db` (not committed to git).

### Demo data

Ten fictional equipment records (Asset IDs start with `DEMO-`) can be added
and removed at any time. Removal only deletes `DEMO-` records.

```powershell
flask --app run seed-demo
flask --app run remove-demo
```

## Database

| Table | Purpose |
|---|---|
| `equipment` | One row per registered item. `asset_id` and `serial_number` are stored uppercase and are `UNIQUE`. `status` is `verified` or `pending` (enforced by a `CHECK` constraint). `department` and `status` are indexed for filtering. |
| `duplicate_attempts` | One row per blocked duplicate registration or edit. The dashboard counts these rows. |

Set `DATABASE_URL` to use PostgreSQL instead of SQLite. `postgres://` URLs
are converted automatically. The PostgreSQL driver is added in the
deployment feature.

## Run tests

```powershell
python -m pytest
```

## Project structure

```
app/
  __init__.py           application factory, CSRF protection, error pages
  config.py             settings (DATABASE_URL, SECRET_KEY)
  extensions.py         SQLAlchemy instance with portable constraint names
  models.py             Equipment and DuplicateAttempt tables
  commands.py           seed-demo / remove-demo CLI commands
  services/equipment.py validation, duplicate checks, transactions, queries
  routes/dashboard.py   dashboard page
  routes/equipment.py   inventory, register, edit and delete pages
  templates/            Jinja HTML templates
  static/               CSS and JavaScript
tests/                  pytest suite
run.py                  local entry point
```
