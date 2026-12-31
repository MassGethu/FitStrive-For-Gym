# FitStrive Gym — Agent Instructions

Read this whole file before every task. Then read the parts of `docs/PRD.md` that relate to your task.

## What we are building

FitStrive Gym is a Django web app. On **Dec 20, 2026**, one real gym starts a 2-week pilot with it. It has two loops:

1. **Owner loop:** membership plans, memberships, payment *records*, an expiring list with a WhatsApp link, and member approvals.
2. **Trainer → member loop:** trainers build program templates and assign copies to members; members log workouts on their phones; both see progress.

`docs/PRD.md` is the source of truth for scope. If something isn't in the PRD, don't build it. If the PRD is unclear or contradicts itself, stop and ask. Don't guess.

The developer (Mass) knows Python and Django and is still learning larger-codebase architecture. **Explain every non-obvious decision in a short comment or in your reply.** He needs to understand the code, not just receive it.

## Rules that must never be broken

1. **The person comes first.** Workout data (`WorkoutSession`, `SetLog`, `Program`) belongs to the `User`, never to the `Gym`. `gym` on a session only records where it happened, and it can be null.
2. **Access follows active relationships.** A trainer sees a member's workouts only while a `TrainerAssignment` between them has `ended_at = NULL`. The owner sees only the last workout date and sessions per week, never sets or weights. Every query that returns workout data must go through the permission helpers in `core/permissions.py`. Never filter only by gym.
3. **Status is calculated, not stored.** Membership status (active / expiring / expired) and personal bests are derived from dates and `SetLog`.
4. **Assigning a template creates a copy.** Editing a template never changes programs already assigned, and editing a member's program never changes the template.
5. **Every member has a FitScore, private unless they join the leaderboard, and never stored.** Mass approved the score on Dec 22 (PRD M13), made it automatic on Dec 28, and approved the opt-in leaderboard on Dec 24 (M14). Nobody is on the leaderboard by default, and only people on it can see it. It shows the name they chose, score, rank and planned days, nothing else, and only through `leaderboard_visible_to` in `core/permissions.py`. Someone who hasn't joined must leave no trace on it. Bodyweight is never shown to anyone else, and no trainer or owner page shows a score. The score is calculated from logs in `workouts/standing.py` with the formula in `workouts/fitscore.py`. Still no streaks.
6. **No new dependencies or services** without saying why in your reply. Prefer what Django already provides.

## Tech stack

- Python 3.12, Django 5.x, PostgreSQL (SQLite only for quick local runs if Postgres isn't set up).
- Server-rendered Django templates, mobile-first CSS. JavaScript only where the PRD needs it (the logging screen: local save + sync).
- Settings come from environment variables (`django-environ` or `os.environ`). Never commit secrets.
- Weights are stored in kg; money in ₹ as `DecimalField(max_digits=10, decimal_places=2)`.
- Time zone: `Asia/Kolkata`, `USE_TZ = True`.

## Project layout

```
config/              settings, urls, wsgi
core/                permissions.py, shared mixins, base templates, staff-only pilot numbers (/internal/pilot/), the public landing page (templates/core/landing.html, static/core/landing/; its 3D films are made in docs/design/landing/)
accounts/            custom User (email login), Consent, signup/login/reset
gyms/                Gym, GymRole, the member and trainer invite links, pending approvals, removing trainers
memberships/         MembershipPlan, Membership, Payment, expiring list, owner home
training/            Exercise (+ seed data, YouTube links), starters.py (ready-made programs), Template*, Program*, TrainerAssignment
workouts/            WorkoutSession, SetLog, SessionComment, SessionReaction, history, progress; the FitScore: ScoreProfile, BodyWeight, fitscore.py (formula), standing.py (reads logs, draws); leaderboard.py (LeaderboardEntry, opt-in); coaching.py (weight suggestions, light days, warm-up), body.py (muscles trained), moments.py (the greeting, the message after Finish)
docs/PRD.md          the requirements
```

- **Custom User model from the first migration** (`accounts.User`, `AUTH_USER_MODEL`), with email as the login field. Switching to one later is very painful, which is why it must be there from the start.
- Keep business logic in plain functions in `services.py` inside each app, not in views or templates. Views stay thin.
- Use class-based or function-based views consistently within an app. Pick one per app and say which.
  Chosen so far: `accounts` class-based (Django's auth views are), `core`, `gyms`, `memberships`, `training` and `workouts` function-based.
- Owner pages use `@owner_required` (`core/permissions.py`), which passes the owner's `gym` to the view. Never take a gym id from the URL.
- Signup happens only through a gym's invite links, one for members and one for trainers (`gyms.views.join`; the link decides the role, and the owner approves both); there is no plain signup page. Under-18s can't join during the pilot (`accounts/services.py` says why).
- Templates live in each app (`<app>/templates/<app>/`). Pages extend `base.html` (in `core`) and render fields with `core/includes/field.html`. Styles are in `core/static/core/app.css`.

## Local setup

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env          # then set SECRET_KEY
createdb fitstrive            # once
LC_ALL=en_US.UTF-8 /opt/homebrew/opt/postgresql@16/bin/pg_ctl -D /opt/homebrew/var/postgresql@16 start
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver
.venv/bin/python manage.py demo_data --reset   # optional: a demo gym with someone in every state (local only)
```

`LC_ALL` avoids a macOS Postgres startup error ("postmaster became multithreaded"). Emails print in the `runserver` terminal locally.

## How to work on a task

1. Restate the task and name the PRD requirement IDs it covers (e.g. O2, M3).
2. Look at the existing code before changing structure. Don't assume what's there.
3. Make the smallest change that meets the acceptance criteria.
4. Write tests for the acceptance criteria. **Permission rules (PRD section 7) always get tests**, including trainer reassignment and a member leaving the gym.
5. Run `python manage.py test` (or `pytest`) and `python manage.py makemigrations --check`. Report the results honestly, including failures.
6. End your reply with: what changed, why, what to check by hand on a phone, and any open question.

One feature per chat/session. Don't refactor unrelated code in the same change.

## Out of scope for the pilot (don't build)

Streaks · leaderboards beyond the opt-in one (M14) · weeks and progression rules in programs · payment gateway, invoices · automated WhatsApp/SMS · QR attendance · home/independent users · AI features · body measurements (except bodyweight for the FitScore), photos, nutrition · multi-gym UI · Schools account linking · bulk import, data export · native app · regional languages.

The data model must still *allow* home users and multiple gyms later. Don't build UI for them.

## Build order

This replaces the day-by-day plan in PRD section 10. Build the features in this order, as fast as time allows: several can land on one day. Each one's "done when" is still the one in PRD section 10.

1. ✅ Setup: repository, settings, User model, email login (done Dec 13)
2. ✅ Gyms, invites, approvals, consent (done Dec 13).
3. ✅ Owner operations: plans, memberships, payments, expiring list (done Dec 13).
4. ✅ Exercises, templates, programs, assignments (done Dec 13), plus O7 trainer assignment.
5. ✅ Logging screen (done Dec 13): Today screen, logging saved on the phone and sent once on Finish (`workouts/static/workouts/log.js`), summary with personal bests.
6. ✅ History, progress, trainer views (done Dec 13): M5–M7, T5–T8 and the O9 last-workout column. Who sees workouts is decided in `core/permissions.py` (`own_sessions`, `sessions_visible_to`, `owner_activity`).
   Added Dec 18: starter programs (T9), exercise videos (T1) and the member's exercise guide (M8).
   Added Dec 25: the greeting, the feeling start, weight suggestions, warm-up and ending (M15–M18). Only `WorkoutSession.light` is stored, never the feeling, and no trainer or owner page may show it.
   Added Dec 27: the trainer's reaction (T10), the rest ring (M21) and the last set (M22). The last two live only in `log.js`; nothing about rest is stored on the server. The rest length someone picks is remembered per exercise in the phone's localStorage.
   Added Dec 27: adding a past workout (M19) and drop sets (M20).
   Added Dec 28: renewals ahead on the owner home (O10, `renewals_ahead`), the trainer's client weeks and groups (T5, `client_rows`) and muscles trained on Progress (M23, `workouts/body.py`). Everything is calculated, nothing new is stored. "Week" in T5 and M23 means the last 7 days.
7. Permission tests and a real-phone walkthrough in every role. Tests done Dec 13: `core/tests.py` checks PRD section 7 row by row over HTTP, plus reassignment, leaving (the owner's "Remove from gym") and every private URL refusing logged-out visitors. Still to do: the real-phone walkthrough in `docs/WALKTHROUGH.md`.
8. **Deploy** (moved from day 1): host, managed Postgres with daily backups, HTTPS, email service, backup restore test. Testing host chosen Dec 15: Vercel (app) + Neon (Postgres), free tiers; steps and limits in `docs/DEPLOY.md`. Still to do: email service, and daily backups before the real gym's data goes in. Must be done by **Dec 18**, leaving Dec 19 to create the real gym and owner account and fix what the live site shows.

Until deploy, test on phones through a Cloudflare tunnel (see below).

## Testing on a phone before deploy

With `runserver` running, in a second terminal:

```bash
cloudflared tunnel --url http://localhost:8000
```

Open the `https://<random>.trycloudflare.com` address it prints on the phone. `.env` already allows that host (`ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`); without them Django answers 400 or rejects form posts with a CSRF error.

The tunnel puts your laptop's app on the public internet with `DEBUG=True` (error pages show code and settings). Share the address only with testers, and stop the tunnel (Ctrl+C) when you're done.
