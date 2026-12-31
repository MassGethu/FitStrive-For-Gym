# FitStrive Gym — Lean PRD (Dec 20 pilot)

Dec 13, 2026 · @MassGethu

**Status, Dec 22:** the gym pilot hasn't started. A small group of friends tests the app first; the pilot follows, and its dates below move with it.

One real gym starts using FitStrive on Dec 20, 2026 for a 2-week pilot. It covers two loops: the owner tracks memberships and payments, and trainers assign programs that members log on their phones. Everything else waits until the pilot shows these two loops get used.

## 1. Pilot goal and success criteria

The pilot tests one thing: do trainers and members at a real gym keep using a shared program + logging loop for 2 weeks, and does the owner find the membership view useful enough to keep?

| # | Measure | Target | How it's measured |
| --- | --- | --- | --- |
| S1 | Members logging at least 2 workouts a week in week 2 | 50% or more of pilot members | Workout sessions per member per week (internal count) |
| S2 | Trainers assigning a program without help | Every pilot trainer, at least once | Programs created by each trainer. Counts only programs a trainer assigned, never member-made ones (M9–M12) |
| S3 | Owner using the expiring list to follow up | At least once | WhatsApp-link taps on the expiring list |
| S4 | Rethink trigger | Fewer than 3 members still logging in week 2 | Same count as S1 |

Feedback: a 10-minute conversation with the owner, 2 trainers and 3 members on day 3 and day 14.

## 2. Confirm with the owner before Dec 20

The design below doesn't change with these answers. What can change is which screen gets polished first. Ask them in a 15-minute call while the build runs.

- [ ] **How do trainers give workouts today?** (paper, WhatsApp, verbally, not at all). If it's "not at all", the member logging screen is the priority and the trainer program builder can stay basic.
- [ ] **What is your biggest problem right now?** If it's renewals, polish the owner's expiring list. If it's members dropping off, polish member logging.
- [ ] **Who uses it on day 1, and how many members?** This sets how much testing the logging screen needs on real phones.
- [ ] **What would make you keep using this after 2 weeks?** Add the answer to section 1 as S5.
- [ ] **Any members under 18?** If yes, they need a parent's consent, or they sit out the pilot.

## 3. Users, roles and onboarding

An account belongs to a person. A gym only holds roles and memberships linked to that person.

| Role | Who | Main job in the pilot |
| --- | --- | --- |
| Owner | Gym owner (also covers front desk) | Approve members, manage plans, memberships and payments, assign trainers |
| Trainer | Gym's trainers | Build programs, assign them to their members, review logs |
| Member | Gym members | Follow the program, log workouts, see progress |

**Rules**

- One person can hold several roles at the same gym. An owner or trainer who also trains there is also a member, with their own logs.
- Login is by email + password. Password reset is by email.
- There is no bulk import of existing members.

**Onboarding flow**

1. You create the gym and the owner account yourself before Dec 20 (Django admin is fine).
2. The owner shares a separate trainer link with their trainers (changed Dec 31; it was an invite by email). A trainer signs up the same way as a member, agrees to the trainers' consent screen, and waits for the owner's approval. No plan or dates are needed to approve one.
3. The owner shares the member invite link (in their WhatsApp group, or as a QR at the front desk).
4. A member opens the link, signs up (name, email, phone, date of birth, gender, password) and accepts the consent screen.
5. The member lands in **Pending approval**. The link can be forwarded to anyone, so approval is the gate.
6. The owner approves them, attaches a membership plan and dates, and optionally assigns a trainer.
7. The owner can switch either link off or regenerate it at any time, without affecting the other.
8. The owner can remove a trainer (added Dec 31). Their access to clients ends at once, and doesn't come back by itself if they rejoin.

**Acceptance**

- A pending member or trainer can log in but sees only a "waiting for approval" screen.
- A rejected request removes only the link to the gym. The person's account stays.
- Registering a second time with the same email shows a log-in option, not a duplicate account.

## 4. Owner operations

The owner side records what already happens at the gym. It moves no money, sends no messages on its own and tracks no attendance.

| ID | Requirement | Acceptance criteria |
| --- | --- | --- |
| O1 | Membership plans | The owner creates, edits and archives plans: name, duration in days, price in ₹. An archived plan can't be chosen for new memberships, but existing memberships keep it. |
| O2 | Memberships | Each membership holds a member, plan, start date and end date. The end date fills in automatically from the plan's duration and can be edited. Status is calculated, not stored: **active**, **expiring** (7 days or fewer left) or **expired**. |
| O3 | Renewal | "Renew" creates a new membership that starts the day after the current one ends, or today if it has already expired. Old memberships stay in the member's history. |
| O4 | Payment records | Each payment holds membership, amount (₹), date, mode (cash / UPI / card / other) and an optional note. A membership shows paid vs plan price. There is no gateway. |
| O5 | Approvals | A pending list with approve (attach plan + dates, optional trainer) and reject. People who came through the trainer link are under their own heading, "Asking to be a trainer", and are approved in one tap. |
| O6 | Expiring list + WhatsApp nudge | Lists members expiring within 7 days and those expired within the last 30 days. Each row has a button that opens `wa.me` with the member's phone and a prefilled renewal message. |
| O7 | Trainer assignment | The owner assigns or changes a member's trainer. The change takes effect at once: the old trainer loses access and the new trainer gains it. |
| O8 | Owner home | Counts of active, expiring this week, expired and pending, plus clients per trainer. Each count opens its list. |
| O9 | Member list | Search by name or phone. Each row shows membership status, trainer and last workout date (not workout details, see section 7). |
| O10 | Renewals ahead (added Dec 28) | On the owner home, under the counts: how many current memberships end in each of the next 8 weeks. It opens on the busiest week; tapping another shows who. The first bar always matches "Expiring this week", and its names have the WhatsApp button. Someone who has renewed counts at their new end date. With fewer than 8 ending, it lists the next five by name instead. |

Gateway payments are planned for the real product, after the pilot.

## 5. Trainer loop

A program is a set of days that repeats. For example: Day A Push, Day B Pull, Day C Legs. Each day lists exercises with target sets × reps × weight. There are no weeks and no automatic progression in the pilot; the trainer edits targets by hand.

| ID | Requirement | Acceptance criteria |
| --- | --- | --- |
| T1 | Exercise library | Ships with about 80 seeded gym exercises (name, muscle group, equipment). Trainers can add custom exercises that only their gym sees. A custom name that duplicates a seeded one shows a warning. Each exercise is listed by name with a link to a how-to video on YouTube below it; custom ones can have a link too (added Dec 18). |
| T2 | Templates | A trainer creates a template: name, then days, then exercises with target sets / reps / weight (weight optional). Templates belong to the trainer. |
| T3 | Assign a program | Assigning a template to a member creates **that member's own copy**. Editing the copy never changes the template, and editing the template never changes copies already assigned. A member has at most one active program. Assigning a new one archives the old. |
| T4 | Edit a member's program | The trainer edits the targets of a program a trainer assigned (a member's own plan is view-only for them, M9–M12) directly, for example to raise squat to 45 kg. Past logs are not affected. |
| T5 | Client list | Shows the trainer's assigned members with days since their last workout and a small bar for each of the last 5 weeks (changed Dec 28). A week here is 7 days ending today, so nobody looks like they stopped on a Monday; weeks before someone started are blank. Three groups: **Check in with** (nothing in the last two weeks, or less than half their usual), **On track** and **Just started** (first 14 days). Longest since their last workout first in each. |
| T6 | Client detail | Shows the member's recent sessions with all sets, and the best set per exercise. |
| T7 | Comment on a session | The trainer can leave one short text comment on a logged session, which the member sees on that session. |
| T8 | Log on behalf | A trainer can start and log a session for their client. The session records who logged it. |
| T9 | Starter programs (added Dec 18) | Trainers can browse ready-made programs, each with who it's for, rest, how to progress and its sources. Adding one copies it into the trainer's own templates, where they can change anything. |
| T10 | React to a session (added Dec 27) | One tap on a client's logged session: 💪, 👏 or 🔥. Tapping another changes it, and tapping the same one takes it back. The member sees it on their home ("Karan saw your workout") until they log their next workout, and on that workout for good. One per trainer per session, only while assigned. |

## 6. Member loop

The logging screen is where the pilot succeeds or fails. Logging a set should take about as long as not logging it: one tap in most cases.

| ID | Requirement | Acceptance criteria |
| --- | --- | --- |
| M1 | Today screen | Shows the active program's days with the suggested next day (the one after the last one logged). A "Start empty workout" option is always there. |
| M2 | Fast set logging | Each set is pre-filled with last time's reps and weight for that exercise, or the target if there's no history. One tap marks it done. Tapping the numbers lets you edit them. You can add or remove sets and add exercises mid-session. A line above the sets says the numbers can be tapped, until the first one is ticked. |
| M3 | Survives bad network | An in-progress session is saved on the phone after every change and sent to the server on Finish. Closing the browser and reopening it resumes the session. If the network is down on Finish, it retries and shows "saved on this phone, not yet synced". |
| M4 | Finish and summary | Finishing records start/end time and shows the session summary plus any new personal bests. An unfinished session older than 12 hours is closed automatically, keeping what was logged. |
| M5 | History | A list of past sessions. Each opens with its sets and any trainer comment. A member can edit or delete their own sessions, and add a set they forgot to an exercise in it. |
| M6 | Progress | Per exercise: best weight × reps, a simple chart of the best set per session, and "vs your first session". Weekly: sessions this week and the last 4 weeks. No streaks, and a rest day is never shown as a miss. |
| M7 | My trainer / my gym | Shows the trainer's name, the membership plan and end date. |
| M8 | Exercise guide (added Dec 18) | The exercise library, read-only, with the how-to videos: the seeded list plus the member's own gym's exercises. |
| M13 | FitScore (added Dec 22) | Every member has one, with nothing to turn on (changed Dec 28; only the leaderboard is a choice). Until they enter their weight and planned days, it uses a typical weight and 3 days, and says so. Home shows a score out of 1000, a rank, and the next useful step. The first score comes after one workout of 6 or more sets, whatever they trained; if a lift was logged without its kg, the page says which and links to it. the rank is revealed after three ("placement" workouts, changed Dec 24 so a 2-week pilot gets to see it). Two views, switched on the page: Ascent (the default) and Loaded bar. Only the member sees the score, the rank and the weight, unless they join the leaderboard (M14), which never shows the weight. They can delete the weights they entered. Gains count from the best of someone's first month of an exercise, so starting light on purpose doesn't pay. The formula and its tests are in `docs/FITSCORE.md`. |
| M14 | Leaderboard (added Dec 24) | Opt-in, one per gym. A member whose rank is revealed and who has entered their weight can join with a name they choose, on a screen that says what others will see: that name, their FitScore, rank and planned days a week. Never weight, lifts or workouts. Only members who joined can see it; being a trainer or the owner gives no access. Someone who hasn't joined leaves no trace, not even a count. The list opens at 5 people and shows the top ten; anyone lower sees their own place privately. Leaving takes effect at once. Deleting their weights or leaving the gym also leaves it, and coming back doesn't rejoin. |
| M15 | Greeting (added Dec 25) | A member's home opens with one line about something true: the next workout, a new best from the last 7 days, a welcome back after 14 days or more, or that today's workout is done. Never a popup, never a missed day, never a streak. |
| M16 | How are you feeling? (added Dec 25) | The question *is* the start button, so it adds no tap: Strong, Normal, or Tired or slept badly. Home's Start button means Normal, with the other two under it. **Tired** fills in weights about 10% lighter and one set fewer, and one tap puts the usual workout back. It never cuts a workout below the 6 sets the FitScore needs to count a visit. A light day is never used to fill in the next workout. Only "this was a light day" is stored, never the feeling, and no trainer or owner page shows it. |
| M17 | "Try 42.5 kg today" (added Dec 25) | A suggestion on the exercise. On a Strong day it's already filled in, because the member has just seen it on the bar and chosen it, and one tap undoes it. On a Normal day it's only offered: one tap to use, one to undo, and ignoring it changes nothing. It adds 2.5 kg after every target rep was done last time (Strong) or two workouts in a row (Normal). None on a tired day, after 14 days or more without the exercise, below 12.5 kg, or when a trainer logs for the member. **The trainer's weight wins:** if they set a target weight, that is the only weight suggested, and never more than it. |
| M18 | Warm-up, barbell and finish (added Dec 25) | A workout from the plan opens with a warm-up line that goes away at the first ticked set; warm-ups aren't logged. Barbell exercises show the plates to load, counting a 20 kg bar. The summary after Finish opens with a message that fits the day: went heavier, tired but came, or done. A new personal best comes right after it, large and in gold; if there are several, one is large and the rest are listed. Everything works without motion for people who turn it off. |
| M19 | Add a past workout (added Dec 27) | For a workout done but not logged. A quiet link on Today asks which day (today or the last 7), which workout, and about how long, then opens the usual logging screen, with no feeling question, suggestions or warm-up. It counts like any other workout, on the day it was done. Its page says "Added later" and shows no clock time, to the member and their trainer. Members only: a trainer can't add one for a client. |
| M20 | Drop sets (added Dec 27) | "+ Drop set" next to "+ Add set": a set done straight after another with less weight. It goes under the last ticked set, starts about 20% lighter with the same reps, and can be changed. It's marked "Drop" and counts as a set, but isn't used to fill in the next workout, in "Try 42.5 kg today", or in the targets of a saved plan day. Trainers can't plan them. |
| M21 | Rest ring (added Dec 27) | Ticking a set starts a rest: 2:30 after a barbell exercise, 1:30 after any other. A ring fills around the next set's tick, with the time left next to Finish, and pulses once when it's over. Nothing to set up: tapping the time shows −30 sec and +30 sec (from 0:30 to 5:00), and the phone remembers the choice for that exercise. It never blocks: ticking early just moves it on. It keeps the right time if the phone locks or the page reloads. None before a drop set (M20) or for a past workout (M19). Rest times aren't stored on the server. |
| M22 | Last set (added Dec 27) | On a planned day, the last set left says "Last one". Ticking it takes the plates off the bar, and Finish glows once. Unticking it puts them back. Not in an empty workout, where every finished exercise would look like the end, or for a past workout. |
| M23 | Muscles trained (added Dec 28) | At the top of Progress: a front and back body, lit by the sets logged in the last 7 days (1 to 4, 5 to 9, 10 or more). Tapping a muscle shows which exercises trained it. Each exercise counts for its one main muscle; full-body and cardio are listed in words. It names what the next workout trains, never what was missed. With nothing in the last 7 days, the next workout's muscles are outlined instead. |

The consent screen at signup says in plain words who sees what (section 7). The member taps "I agree", which is stored with a timestamp and a version number.

### Member-made plans (added Dec 22)

Experienced members often don't want a trainer's plan, and logging an empty workout means picking every exercise again each time. Members can make their own plan, the same kind of program a trainer assigns: days that repeat, each with exercises and target sets × reps × weight. It should take under a minute to set up.

| ID | Requirement | Acceptance criteria |
| --- | --- | --- |
| M9 | Save a workout as a plan day | The summary after Finish offers "Save as a plan day". It creates a day in the member's own plan (creating the plan if they have none) with the exercises they did, in order, and targets taken from their logged sets (set count, most common reps, and the top weight lifted at those reps). The name is filled in from the muscles trained (e.g. "Push") and can be changed. Nothing else to type. If a trainer's program is active it asks first, then switches to the member's latest own plan and adds the day there. |
| M10 | Build a plan | From Today or My program: "Make my own plan". Either copy a ready-made plan (the starter programs, T9), or tap the days wanted (Push, Pull, Legs, Upper, Lower, Full body, Core, Arms, Cardio, CrossFit, or "Other" with a name they type). Then tick exercises for each day from one list and add them together: that day type's muscle groups come first, and search covers the whole library. Each added exercise starts at 3 × 10 with no weight, and both can be changed. Days and exercises can be reordered, edited and removed later. |
| M11 | Add a missing exercise | In the picker: "Can't find it? Add it" (name, muscle group, equipment). It's private to that member: no one else's picker shows it, including their trainer's when logging for them (T8). A name matching a library exercise shows a warning and the existing one, as in T1. |
| M12 | One active plan | A member has at most one active program, theirs or a trainer's. Making or copying a plan while one is active asks first, then archives the old one (never deletes). Today, history and progress work the same for both kinds. |

**Trainer assigns while the member has their own plan:** the trainer sees "\<Name\> has their own plan" before assigning. Assigning archives the member's plan; the member can restore it from My program (which archives the trainer's). They can switch back to the trainer's program too, while that trainer is still theirs.

**Not in scope:** sharing plans between members, weeks or progression rules (section 11), members editing a trainer-assigned program, AI suggestions (M17 is a fixed rule, not AI).

## 7. Permissions and data ownership

Workout data belongs to the member. Membership and payment records belong to the gym. Access follows an active relationship and ends when that relationship ends.

| Data | Member (self) | Assigned trainer | Owner |
| --- | --- | --- | --- |
| Profile (name, email, phone, DOB, gender) | View, edit | Name only | View |
| Memberships and payments | View own | No | Full |
| Program (member's copy, from a trainer) | View | Full, while assigned | No |
| Program (member-made) | Full | View, while assigned | No |
| Member's private exercises | Full | See them, with their sets, where they appear in the member's sessions or plan; can't edit or reuse them | No |
| Workout sessions and sets | Full | View + comment + log on behalf, while assigned | Last workout date and sessions per week only |
| Trainer's reaction to a session (T10) | View | Add, change and remove their own, while assigned | No |
| "This was a light day" (M16) | On their own summary | No | No |
| Personal bests and progress | View | View, while assigned | No |
| Trainer templates | No | Own templates only | No |
| Leaderboard entry (chosen name, FitScore, rank, planned days) | Full; also seen by members who joined | No | No |

**When relationships end**

- **Trainer reassigned:** the old trainer loses access immediately. The member keeps everything, including the program copy, the comments and the reactions.
- **Trainer removed** (owner ends their trainer role): the same, for all their clients at once. Those members have no trainer until the owner picks one.
- **Member leaves the gym** (owner ends their membership role): the member keeps all their sessions, a read-only copy of programs from trainers, and their own plans in full. The gym keeps membership and payment records. The trainer and owner lose access to workout data.
- **Member-made plans** belong to the member like everything else: they keep them when they leave or change trainer, and the trainer's view ends with the assignment.
- **Deletion:** in the pilot, deletion happens on request by email to you. Export comes later.

**Enforcement rule for the code:** every query for workout data is filtered by the requesting user's *active* relationship, never only by gym. Write tests for the reassignment and leaving cases before Dec 20. India's DPDP Act applies; review its obligations before any rollout beyond this pilot.

## 8. Data model (person-first)

Workout data hangs off the **User**, not the Gym. That one choice is what lets home users, gym changes and the Schools account link be added later without moving data. The names below are conceptual; adjust them in code.

| Entity | Key fields | Belongs to |
| --- | --- | --- |
| User | email, password, name, phone, dob, gender | — (the person) |
| Consent | user, version, accepted\_at | User |
| Gym | name, invite\_code, invite\_enabled, trainer\_invite\_code, trainer\_invite\_enabled | — |
| GymRole | user, gym, role (owner / trainer / member), status (pending / active / ended), started\_at, ended\_at | User + Gym |
| MembershipPlan | gym, name, duration\_days, price, archived | Gym |
| Membership | user, gym, plan, start\_date, end\_date | Gym |
| Payment | membership, amount, paid\_on, mode, note | Gym |
| TrainerAssignment | trainer (user), member (user), gym, started\_at, ended\_at | Gym |
| Exercise | name, muscle\_group, equipment, gym, owner (both null = seeded; gym = that gym's; owner = private to that member) | Global, Gym or User |
| Template → TemplateDay → TemplateExercise | trainer, name / order / targets | Trainer |
| Program → ProgramDay → ProgramExercise | user, assigned\_by, source\_template, gym, status (active / archived), targets | User |
| WorkoutSession | user, program\_day (nullable), gym (nullable, context only), started\_at, ended\_at, logged\_by, light, added\_later | User |
| LeaderboardEntry | user, gym, name, terms (wording version), joined\_at | User + Gym |
| SetLog | session, exercise, set\_no, reps, weight\_kg, drop | User (via session) |
| SessionComment | session, author, text | User (via session) |
| SessionReaction | session, author, kind, created\_at | User (via session) |

Notes:

- `gym` on WorkoutSession records where the session happened. It does not decide who owns it. A null gym later means a home workout.
- Status like "expiring" is calculated from dates, never stored.
- Personal bests are calculated from SetLog, not stored, at pilot scale.
- Weights are stored in kg.

## 9. Tech, hosting and support

| Area | Decision |
| --- | --- |
| App | Django with server-rendered templates, mobile-first. Only the logging screen gets real JavaScript (local save + sync). No native app. |
| Repository | New repository for the gym product, separate from Schools. Schools V1 is not reused. |
| Database | PostgreSQL, managed by the host, with daily automatic backups. Test one restore before Dec 20. |
| Hosting | A simple host (Render, Railway or a small VPS) for the pilot. Move to AWS after validation. |
| Domain | A cheap domain or subdomain with HTTPS. The owner gets one bookmarkable link. |
| Email | A transactional email service on a free tier, for password resets. |
| Errors and usage | Sentry free tier (or Django error emails), plus an internal page showing sessions logged per day and per member, for the section 1 measures. |
| Support | You, through a WhatsApp group with the owner and trainers. Aim for same-day fixes. Never change the database by hand without a backup first. |
| AI agents | Claude Code / Codex read the project context and this PRD before each feature, in separate chats per feature. |

## 10. Build plan, Dec 13–19

Seven build days is tight. Deploy on day 1 so hosting problems show up early, not on Dec 19.

| Day | Build | Done when |
| --- | --- | --- |
| Sun Dec 13 | Repository, settings, User model, email login, deploy an empty app with Postgres + HTTPS | You can sign up on the live URL from your phone |
| Mon Dec 14 | Gym, GymRole, invite link, pending approval, consent, trainer invites | A test member joins through the link and the owner approves them |
| Tue Dec 15 | Plans, memberships, renewals, payments, expiring list + WhatsApp link, owner home | O1–O9 pass with fake data |
| Wed Dec 16 | Exercise seed, templates, assign as member copy, trainer assignment, client list | A trainer builds a template and assigns it to two members |
| Thu Dec 17 | Logging screen: pre-fill, one-tap, local save + sync, finish, auto-close | A full workout logs on a phone with Wi-Fi switched off mid-session |
| Fri Dec 18 | History, PRs, progress, trainer client detail + comments, log on behalf, owner's last-workout view | M5–M7 and T5–T8 pass |
| Sat Dec 19 | Permission tests, real-phone walkthrough in every role, backup restore test, create the real gym + owner account | Section 7 tests pass; restore works |
| Sun Dec 20 | Onboard the gym in person: owner, then trainers, then members | First real workout logged |

**If you fall behind, cut in this order:**

1. T8 log on behalf
2. T7 session comments
3. M6 charts (keep the personal-best numbers, drop the chart)
4. O3 renew shortcut (the owner just adds a new membership)
5. Custom exercises in T1 (seed list only)

Never cut M2 (fast logging), M3 (survives bad network), approvals, or the permission rules.

## 11. Out of scope and deferred decisions

| Item | Status | Revisit when |
| --- | --- | --- |
| Other leaderboards (most improved, between gyms), prizes | Deferred (the opt-in FitScore one is M14) | People lower down lose interest, or members ask |
| Weeks and progression rules in programs | Deferred | After the pilot shows programs get followed |
| Payment gateway, invoices, receipts | Deferred | After the pilot, for the real product |
| Automated WhatsApp/SMS reminders | Deferred | After the pilot; needs cost and DLT registration checks |
| QR attendance | Deferred | Only if the owner asks for it |
| Home / independent users | Deferred | After the gym pilot |
| AI coaching or insights | Deferred | Safety rules defined |
| Body measurements (except weight for M13), photos, nutrition | Deferred | A clear user need appears |
| Multi-gym UI, Schools account linking | Deferred (the data model already allows it) | After the pilot |
| Bulk member import, data export | Deferred | A second gym joins |
| Native app, regional languages | Deferred | After the pilot |
