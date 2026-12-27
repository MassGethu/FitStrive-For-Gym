# Deploying to Vercel + Neon (testing)

The test site runs on **Vercel** (the Django app, as a serverless Python
function) with **Neon** (managed Postgres). Both are on free tiers.

Read the two limits before Dec 20:

- **Backups.** Neon's free plan can only restore to a point a few hours back.
  PRD section 9 asks for daily backups once the real gym's data is in. Before
  the pilot, upgrade Neon or set up a daily `pg_dump`, and test one restore.
- **Commercial use.** Vercel's free Hobby plan is for non-commercial use.
  Testing is fine. Once the real gym runs on it every day, upgrade or move.

## How it fits together

| Piece | File | What it does |
|---|---|---|
| Entry point | `api/index.py` | Hands Vercel the same WSGI app `runserver` uses |
| Routing | `vercel.json` | Sends every URL to that function; runs it in Singapore (`sin1`), next to the database |
| Python version | `.python-version` | 3.12, like local |
| CSS/JS | WhiteNoise (`config/settings.py`) | Django serves `/static/` itself, because Vercel has no static step for Python |
| Errors | `LOGGING` in settings | Tracebacks show in Vercel → project → Logs |

Vercel has no "run after deploy" step, so **you run migrations from your
laptop** against Neon (step 4). Do this before every deploy that adds a
migration. Otherwise the new code meets the old tables and errors.

## One-time setup

### 1. Neon (database)

1. Sign up at neon.tech. Create a project named `fitstrive`, Postgres 16,
   region **AWS Asia Pacific (Singapore)**.
2. On the dashboard, use **Connect** to copy two connection strings:
   - **Pooled** (the host contains `-pooler`): the app uses this one.
   - **Direct** (turn "Connection pooling" off): use this one for migrations.
   Both end in `?sslmode=require`. Keep that part.

### 2. Vercel (app)

1. Sign up at vercel.com with GitHub. Choose **Add New → Project** and import
   `FitStrive-For-Gym`. Framework preset: **Other**. Leave the build settings empty.
2. Before the first deploy, add these under **Settings → Environment Variables**
   (scope: Production):

   | Name | Value |
   |---|---|
   | `SECRET_KEY` | a new one: `.venv/bin/python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"` |
   | `DEBUG` | `False` |
   | `ALLOWED_HOSTS` | `<project>.vercel.app` |
   | `CSRF_TRUSTED_ORIGINS` | `https://<project>.vercel.app` |
   | `DATABASE_URL` | Neon **pooled** string |
   | `CONN_MAX_AGE` | `0` |
   | `DB_POOLED` | `True` |
   | `SUPPORT_EMAIL` | the address members write to for deletion |
   | `LANDING_WHATSAPP` | the number "Bring it to your gym" opens a chat with (public) |
   | `LANDING_EMAIL` | the address it can write to instead (public) |
   | `PILOT_START` | `2026-12-20` |

   Replace `<project>` with the name Vercel shows for your production domain.
   Emails (trainer invites, password resets) use the console backend until we
   set up an email service, so for now they only appear in Vercel's Logs.
3. Deploy. If Vercel refuses the `regions` line in `vercel.json` on your plan,
   set **Settings → Functions → Function Region** to Singapore instead.

### 3. First migration and admin user (from your laptop)

```bash
DATABASE_URL='<neon direct string>' .venv/bin/python manage.py migrate
```

```bash
DATABASE_URL='<neon direct string>' .venv/bin/python manage.py createsuperuser
```

A `DATABASE_URL` typed before the command wins over the one in `.env`, so
your local database is not touched. Put a space before the line so the
password-bearing URL stays out of your shell history (zsh does this when
`HIST_IGNORE_SPACE` is set), or paste it with `read -s`.

Never run `demo_data` against Neon: it is for local fake data only.

### 4. Every later deploy

1. If the change has a migration, run step 3's `migrate` first.
2. `git push` to `main`. Vercel deploys it on its own.
3. Open the site and check the Logs tab if anything returns a 500.

Preview deploys (from other branches) get their own URLs, which
`ALLOWED_HOSTS` rejects with a 400. That's expected, because we only use production.

## Checking it works

- `https://<project>.vercel.app/accounts/login/` loads with styles.
- Log in as the superuser. `/admin/` and `/internal/pilot/` open.
- The first visit after a quiet spell takes a few seconds (function and Neon
  waking up). Later clicks are fast.
