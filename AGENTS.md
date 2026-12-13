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
5. **No streaks, scores, ranks or leaderboards.** They are deferred on purpose (PRD section 11).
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
core/                permissions.py, shared mixins, base templates
accounts/            custom User (email login), Consent, signup/login/reset
gyms/                Gym, GymRole, invite link, pending approvals, trainer invites
memberships/         MembershipPlan, Membership, Payment, expiring list, owner home
training/            Exercise (+ seed data), Template*, Program*, TrainerAssignment
workouts/            WorkoutSession, SetLog, SessionComment, history, progress
docs/PRD.md          the requirements
```

- **Custom User model from the first migration** (`accounts.User`, `AUTH_USER_MODEL`), with email as the login field. Switching to one later is very painful, which is why it must be there from the start.
- Keep business logic in plain functions in `services.py` inside each app, not in views or templates. Views stay thin.
- Use class-based or function-based views consistently within an app. Pick one per app and say which.

## How to work on a task

1. Restate the task and name the PRD requirement IDs it covers (e.g. O2, M3).
2. Look at the existing code before changing structure. Don't assume what's there.
3. Make the smallest change that meets the acceptance criteria.
4. Write tests for the acceptance criteria. **Permission rules (PRD section 7) always get tests**, including trainer reassignment and a member leaving the gym.
5. Run `python manage.py test` (or `pytest`) and `python manage.py makemigrations --check`. Report the results honestly, including failures.
6. End your reply with: what changed, why, what to check by hand on a phone, and any open question.

One feature per chat/session. Don't refactor unrelated code in the same change.

## Out of scope for the pilot (don't build)

FitScore, ranks, leaderboards, streaks · weeks and progression rules in programs · payment gateway, invoices · automated WhatsApp/SMS · QR attendance · home/independent users · AI features · body measurements, photos, nutrition · multi-gym UI · Schools account linking · bulk import, data export · native app · regional languages.

The data model must still *allow* home users and multiple gyms later. Don't build UI for them.

## Build order (from PRD section 10)

Dec 13 setup + deploy · Dec 14 gyms, invites, approvals, consent · Dec 15 owner operations · Dec 16 exercises, templates, programs, assignments · Dec 17 logging screen · Dec 18 history, progress, trainer views · Dec 19 permission tests, phone walkthrough, backup restore test.
