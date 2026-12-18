# Deploying AssetGuard IT to Render with Neon PostgreSQL

This guide sets up a **free** deployment:

- **Neon:** a hosted PostgreSQL database. The data lives here permanently.
- **Render:** runs the Flask app with Gunicorn and gives it an HTTPS address.

Nothing in this repository creates cloud resources by itself. You create
every resource yourself in the Neon and Render dashboards by following the
steps below.

> **Keep secrets secret.** Your Neon connection string, `SECRET_KEY` and admin
> password belong only in the Neon/Render dashboards and in your local `.env`
> file (which git ignores). Never paste them into code, commits, issues, pull
> requests or chat messages.

---

## Overview

| Setting | Where it is set | Example (placeholder) |
|---|---|---|
| `APP_ENV` | Render | `production` |
| `SECRET_KEY` | Render (auto-generated) | a long random value |
| `DATABASE_URL` | Render, plus `.env` if you connect locally | `postgresql://USER:PASSWORD@HOST/neondb?sslmode=require` |
| `ADMIN_USERNAME` | Render, for the first deploy | `admin` |
| `ADMIN_PASSWORD` | Render, **first deploy only** | at least 12 characters |
| `PYTHON_VERSION` | Not needed: `.python-version` pins Python 3.14 | |

What happens when the app starts on Render:

1. `gunicorn -c gunicorn.conf.py wsgi:app` starts.
2. The app refuses to start if `SECRET_KEY` is missing or weak, or if
   `DATABASE_URL` is not PostgreSQL. A SQLite file on Render would be
   deleted on every restart, so it is not allowed.
3. Once, before the workers start, the database is initialized:
   - Missing tables are created.
   - Existing tables and data are never dropped or changed.
   - If no administrator exists yet, one is created from `ADMIN_USERNAME` and
     `ADMIN_PASSWORD`.
4. Render calls `/health`. The service goes live only when it returns
   `{"status": "ok", "database": "ok"}`.

---

## Step 1: Create the Neon PostgreSQL database (free)

1. Go to <https://neon.tech> and sign up. The **Free** plan needs no credit card.
2. Click **New project** and fill in:
   - **Project name:** `assetguard-it`
   - **Postgres version:** the default
   - **Region:** pick one close to your Render region, for example
     *AWS US East (Ohio)* if you plan to use Render's *Ohio* region. Being
     close keeps every page fast.
3. Click **Create project**. Neon creates a database named `neondb` and a role
   (user) for you.
4. On the project dashboard, click **Connect**:
   - **Branch:** `main`, **Database:** `neondb`, **Role:** the default role
   - Turn on **Connection pooling**. The host then contains `-pooler`.
   - Copy the connection string. It looks like:
     `postgresql://ROLE:PASSWORD@ep-example-123456-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require`
5. Keep this string somewhere private, such as a password manager. Anyone who
   has it can read and change your data.

Notes:

- The app turns `postgresql://` into `postgresql+psycopg://` automatically, so
  paste the string exactly as Neon shows it.
- Keep `?sslmode=require`: it makes every connection encrypted.
- On the free plan Neon pauses the database after about 5 minutes without
  queries. The first request afterwards wakes it up, which takes a second or
  two. The app retries stale connections automatically (`pool_pre_ping`).
- If your password is ever exposed, reset it in Neon under
  **Roles → Reset password**, then update `DATABASE_URL` in Render.

---

## Step 2 (optional): Connect your local app to Neon

Do this to check the connection string, or to manage the cloud database from
your computer.

1. Copy `.env.example` to `.env` (git ignores `.env`):

   ```powershell
   copy .env.example .env
   ```

2. Open `.env` and set `DATABASE_URL=` to your Neon connection string.
3. Create the tables and your administrator in Neon. The password prompt is
   hidden, and nothing appears on screen while you type:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   flask --app run init-db
   flask --app run create-admin
   ```

   `init-db` prints `Database: PostgreSQL at ep-...neon.tech`, which confirms
   the app reached Neon. It never prints your password.
4. Optional: add the fictional demo equipment to Neon with
   `flask --app run seed-demo`.
5. **Switch back to local SQLite** afterwards by emptying `DATABASE_URL=` in
   `.env`, so day-to-day development does not touch the cloud data.

If you created the administrator in this step, you do not need
`ADMIN_USERNAME` and `ADMIN_PASSWORD` in Step 4.

### Optional: run the PostgreSQL tests

The tests in `tests/test_postgres.py` **delete their tables when they finish**,
so they need a separate, empty database whose name contains `test`:

1. In Neon, open **Databases → New database** and name it `assetguard_test`.
2. Run the tests in PowerShell, then remove the variable:

   ```powershell
   $env:TEST_DATABASE_URL = "<connection string for assetguard_test>"
   python -m pytest tests/test_postgres.py -v
   Remove-Item Env:TEST_DATABASE_URL
   ```

Never point `TEST_DATABASE_URL` at `neondb`, the database the live app uses.

---

## Step 3: Get the code onto `main`

Render deploys the `main` branch, which is the production branch. When the
features you want are merged into `dev`, open a pull request from `dev` into
`main` on GitHub, review it, and merge it yourself.

---

## Step 4: Create the Render web service (free)

1. Go to <https://render.com> and sign up with GitHub.
2. Click **New → Web Service**. Under **Git Provider**, choose the GitHub
   repository `DataRedundancyRemoval`. If it's not listed, click
   **Configure account** and allow Render to access that repository only.
3. Fill in the form:

   | Field | Value |
   |---|---|
   | Name | `assetguard-it`, which becomes part of the URL |
   | Language | `Python 3` |
   | Branch | `main` |
   | Region | the same area as your Neon database, e.g. *Ohio* |
   | Root Directory | leave empty |
   | Build Command | `pip install -r requirements.txt` |
   | Start Command | `gunicorn -c gunicorn.conf.py wsgi:app` |
   | Instance Type | **Free**. Check this carefully: the other types are paid. |

4. Under **Environment Variables**, click **Add Environment Variable** for each
   of these:

   | Key | Value |
   |---|---|
   | `APP_ENV` | `production` |
   | `SECRET_KEY` | click **Generate** to get a random value |
   | `DATABASE_URL` | your Neon connection string from Step 1 |
   | `ADMIN_USERNAME` | your admin username, e.g. `admin` (skip if you did Step 2) |
   | `ADMIN_PASSWORD` | a strong password of 12+ characters (skip if you did Step 2) |

   If **Generate** isn't offered, create a value locally and paste it in:
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`

5. Open **Advanced** and set:
   - **Health Check Path:** `/health`
   - **Auto-Deploy:** your choice. *Off* means you deploy each time by hand.
6. Click **Create Web Service**. Render starts the first deploy straight away.

**Alternative:** `render.yaml` in the repository describes the same service.
In Render, **New → Blueprint** reads it and asks you for the secret values.
It also uses the free plan and stores no secrets.

---

## Step 5: Deploy and watch the logs

1. On the service page, open **Logs**. A successful start shows:

   ```
   Database ready: PostgreSQL at ep-...-pooler...neon.tech (5 tables)
   Created the first administrator 'admin'.      <- first deploy only
   Listening at: http://0.0.0.0:10000
   ```

2. When the status shows **Live**, open the URL at the top of the page, such
   as `https://assetguard-it.onrender.com`. You should see the sign-in page.
3. Sign in with your admin username and password.
4. **Remove `ADMIN_PASSWORD` from Render** (**Environment → delete →
   Save changes**). The administrator already exists, so the variable is no
   longer needed, and leaving a password in the settings is a risk. Removing
   it does not change your account.

Common problems:

| Log message | Fix |
|---|---|
| `SECRET_KEY must be set ...` | Add `SECRET_KEY` (Generate) and redeploy. |
| `DATABASE_URL must point to PostgreSQL ...` | `DATABASE_URL` is missing or isn't a `postgresql://` URL. |
| `password authentication failed` / `could not translate host name` | The connection string was copied incompletely. Copy it again from Neon. |
| `Password must be at least 12 characters long.` | Choose a longer `ADMIN_PASSWORD`. |
| `The database schema is older than the application code` | A table in Neon is missing new columns. Back up the data and add the columns. The app never changes existing tables by itself. |
| Health check failing | Open `https://<your-app>.onrender.com/health`. If it shows `database: unavailable`, check `DATABASE_URL` and that the Neon project is active. |

Free-plan behaviour: Render stops a free service after about 15 minutes
without visitors. The next visit takes up to a minute to start it again. Your
data is unaffected because it is stored in Neon.

---

## Step 6: Verify that data persists

1. Sign in on the Render URL and register a test item, for example
   `PERSIST-0001`. It appears in the inventory.
2. In Render, click **Manual Deploy → Restart service** (or **Deploy latest
   commit**) and wait until it's **Live** again.
3. Reload the inventory page and sign in again if asked. `PERSIST-0001` should
   still be there.
4. Check the database directly in Neon: open **SQL Editor**, choose `neondb`,
   and run:

   ```sql
   SELECT asset_id, equipment_name, serial_number, created_at
   FROM equipment
   ORDER BY created_at DESC
   LIMIT 5;
   ```

   `PERSIST-0001` is listed.
5. Also check `https://<your-app>.onrender.com/health`, which returns
   `{"database":"ok","status":"ok"}`.
6. Delete the test item in the app (**Inventory → Delete → confirm**).

---

## Day-to-day operations

- **Add another administrator or reset a password.** Point your local `.env`
  at Neon (Step 2), then run `flask --app run create-admin` or
  `flask --app run reset-admin-password`. A reset signs that user out
  everywhere. Switch `.env` back to SQLite afterwards.
- **Sign everyone out.** Generate a new `SECRET_KEY` in Render and redeploy.
- **Back up.** Neon keeps a restore window on every plan, which you can find
  under **Branches → Restore**. You can also export with `pg_dump` from your
  computer.
- **Costs.** Both services stay free as long as you keep the **Free** instance
  type in Render and the **Free** plan in Neon. Neither service upgrades
  automatically.
