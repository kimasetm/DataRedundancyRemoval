# Video demonstration script (LinkedIn, about 2 minutes)

A short screen-recording script for presenting AssetGuard IT. The timings are
a guide; trim freely. Everything shown uses the fictional `DEMO-` data.

## Before recording

1. Start from a clean local database with demo data:
   ```powershell
   flask --app run remove-demo
   flask --app run seed-demo
   python run.py
   ```
2. Sign in before you start recording, so you never type a password on
   camera, then sign out again if you want to show the sign-in page.
3. **Never show** `.env`, the Render *Environment* page, the Neon connection
   string, terminal history with secrets, or your browser's saved passwords.
4. Use a browser window around 1280 px wide. Zoom to 110–125% so text is
   readable on phones.
5. Only mention the live URL if the app has actually been deployed and you
   have checked it works.

---

## Script

| Time | On screen | Voice-over |
|---|---|---|
| 0:00–0:12 | Dashboard | "Duplicate IT equipment records cause wasted budget, wrong audits and lost devices. For my CodeAlpha Cloud Computing internship I built AssetGuard IT: an asset management system that stops duplicates *before* they reach the database." |
| 0:12–0:25 | Sign-in page, then the dashboard | "It's a Flask application with SQLAlchemy, built for PostgreSQL on Neon and hosting on Render. Every page sits behind an administrator login with hashed passwords, secure sessions and CSRF protection." |
| 0:25–0:45 | Register Equipment → enter `DEMO-PRN-0002`, `laser printer`, `inkwell imaging`, `LaserPro 400`, a new serial → Register | "Here I'm registering a printer that's typed differently from an existing one: lowercase, different Asset ID, new serial number. The system normalizes the text and compares manufacturer, model and name, and flags it as a *possible false positive*. Nothing is saved yet. I can see the similar record side by side." |
| 0:45–0:58 | Click **Same equipment: don't register** → inventory with the message | "If it's the same printer entered twice, I reject it. It's not stored, and it's counted as a prevented duplicate." |
| 0:58–1:12 | Register again with the serial `iwi-lp4-90877` (an existing serial, in lowercase with spaces) | "Exact identifiers are stricter. This serial number already belongs to another asset. Even typed in lowercase with extra spaces it's caught as *conflicting data* and blocked, and no confirmation can override it. The database enforces the same rule with unique constraints." |
| 1:12–1:25 | Register a second identical-model device with new identifiers → tick the confirmation → **Confirm and register** | "Two devices of the same model are legitimate, though. After a human check, I confirm it's a different physical device, and it's saved as a verified unique record." |
| 1:25–1:40 | Audit Log, then the dashboard counters | "Every decision is in the audit log: blocked duplicates, conflicts, rejections and confirmations. The dashboard counts come straight from the database." |
| 1:40–1:50 | Resize the browser narrow, or use device mode: the inventory turns into cards | "It's fully responsive, from desktop down to a phone screen." |
| 1:50–2:00 | README on GitHub (architecture diagram, test results) | "Under the hood there are 153 automated tests covering detection, security and deployment. The code and documentation are on GitHub. Thanks to CodeAlpha for the opportunity!" |

---

## LinkedIn post text (draft)

> I just completed **Project 1 of my CodeAlpha Cloud Computing internship:
> a Data Redundancy Removal System**.
>
> **AssetGuard IT** stops organizations from registering the same IT
> equipment twice:
> ✅ Blocks exact duplicates and conflicting serial numbers / Asset IDs
> 🔍 Flags look-alike records as possible false positives for human review
> 🗄️ Stores only unique, verified records, with unique constraints in the
> database as a second line of defence
> 📋 Audit log and live dashboard of every prevented duplicate
> 🔐 Secure admin login, hashed passwords, CSRF protection
>
> **Stack:** Python · Flask · SQLAlchemy · PostgreSQL (Neon) · Render ·
> Pytest (153 automated tests)
>
> GitHub: https://github.com/kimasetm/DataRedundancyRemoval
>
> #CodeAlpha #CloudComputing #Python #Flask #PostgreSQL #Internship

Add the live demo link to the post only after the Render deployment is live
and you have checked it.
