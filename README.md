# DataRedundancyRemoval

**AssetGuard IT**: a cloud-based IT Asset Management System that stops
organizations from registering duplicate IT equipment.

Built for the CodeAlpha Cloud Computing internship (Project 1: Data Redundancy
Removal System).

## Features

- Dashboard with live counts: registered assets, duplicate attempts prevented,
  verified unique assets, and assets requiring verification
- Equipment registration form with client-side and server-side validation
- Duplicate prevention on Asset ID and serial number (ignores case and
  surrounding spaces), enforced by the database as well
- Searchable equipment inventory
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
`instance/assets.db`.

## Run tests

```powershell
python -m pytest
```

## Project structure

```
app/
  __init__.py        application factory, CSRF protection, error pages
  config.py          settings (DATABASE_URL, SECRET_KEY)
  extensions.py      SQLAlchemy instance
  models.py          Asset and DuplicateAttempt tables
  services/assets.py validation, duplicate checks, dashboard statistics
  routes/main.py     page routes
  templates/         Jinja HTML templates
  static/            CSS and JavaScript
tests/               pytest suite
run.py               local entry point
```
