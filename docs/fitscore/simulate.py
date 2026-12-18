"""
FitScore simulations: which way of scoring a gym member is fair?

A standalone experiment. Nothing in the app imports it, and FitScore is still
deferred (PRD section 11). Run it with:

    python docs/fitscore/simulate.py

It invents members, "trains" them for 26 weeks, scores them with eight
formulas and measures each formula on the things we care about. The members
are made up, so the numbers show how the FORMULAS behave. They say nothing
about how real members will train. Standard library only; the seed is fixed,
so every run prints the same tables.
"""

import math
import random
import statistics as st
from dataclasses import dataclass, field

WEEKS = 26
# Lift -> (muscle group, typical untrained man's 1RM as a share of bodyweight)
LIFTS = {
    "squat": ("legs", 0.90),
    "bench": ("chest", 0.65),
    "row": ("back", 0.60),
    "press": ("shoulders", 0.40),
    "curl": ("arms", 0.30),
    "plank": ("core", None),  # bodyweight: only reps are logged
}
GROUPS = {group for group, _ in LIFTS.values()}


# --- Members and their logs ------------------------------------------------

@dataclass
class Member:
    sex: str = "m"
    bodyweight: float = 75
    level: float = 1.0        # 1.0 = untrained, 2.0 = strong
    gain: float = 0.010       # strength gained per week while training
    planned: int = 3          # sessions a week agreed with the trainer
    adherence: float = 0.85   # chance of doing each planned session
    away: tuple = ()          # weeks not in the gym (illness, holiday)
    lifts: tuple = tuple(LIFTS)
    sets: int = 3
    trick: str = ""           # ways of cheating, see train()


@dataclass
class Entry:
    """One exercise in one session, as the app would log it."""
    week: int
    session: int
    lift: str
    sets: int
    reps: int
    weight: float             # 0 for bodyweight exercises


def train(member, rng):
    """26 weeks of logs for one member."""
    log, session = [], 0
    strength = member.level
    sex_factor = 1.0 if member.sex == "m" else 0.65
    for week in range(WEEKS):
        if week in member.away:
            strength *= 0.99  # a short break costs very little strength
            continue
        done = sum(rng.random() < member.adherence for _ in range(member.planned))
        for _ in range(done):
            session += 1
            day = rng.gauss(1, 0.03)  # good days and bad days
            for lift in member.lifts:
                _, share = LIFTS[lift]
                sets, reps = member.sets, rng.choice([6, 8, 8, 10])
                if share is None:
                    weight, reps = 0, max(3, round(30 * strength * day))
                else:
                    one_rm = member.bodyweight * share * sex_factor * strength * day
                    # Epley backwards, stopping about two reps before failure.
                    weight = round(one_rm / (1 + (reps + 2) / 30) / 2.5) * 2.5
                if member.trick == "junk volume" and share:
                    sets, reps, weight = sets * 3, 20, round(weight * 0.5 / 2.5) * 2.5
                if member.trick == "low start" and week < 20 and share:
                    weight = round(weight * 0.6 / 2.5) * 2.5
                if member.trick == "typo" and week == WEEKS - 2 and lift == "bench":
                    weight *= 10
                log.append(Entry(week, session, lift, sets, reps, max(weight, 0)))
            if member.trick == "one-set visits":
                del log[-len(member.lifts):]
                log.append(Entry(week, session, "curl", 1, 10, 10))
        if member.trick == "one-set visits":  # taps Finish every single day
            for _ in range(7 - done):
                session += 1
                log.append(Entry(week, session, "curl", 1, 10, 10))
        strength *= 1 + member.gain * done / member.planned * 0.97 ** week
    return log


# --- Shared maths ----------------------------------------------------------

def best(entry):
    """Estimated 1RM (Epley), or plain reps for a bodyweight exercise.

    Reps are capped at 12: above that the estimate gets unreliable.
    """
    if not entry.weight:
        return entry.reps
    return entry.weight * (1 + min(entry.reps, 12) / 30)


def window(log, now, weeks=4, gap=0):
    """Entries from the `weeks` weeks that end `gap` weeks before `now`."""
    return [e for e in log if now - gap - weeks < e.week <= now - gap]


def sessions_per_week(entries, now, weeks=4, min_sets=1):
    sets = {}
    for e in entries:
        sets[(e.week, e.session)] = sets.get((e.week, e.session), 0) + e.sets
    counted = [week for (week, _), n in sets.items() if n >= min_sets]
    return [counted.count(now - i) for i in range(weeks)]


# --- Eight ways to score ---------------------------------------------------

def volume(member, log, now):
    """A. Total kilos lifted in 4 weeks (sets x reps x weight)."""
    return sum(e.sets * e.reps * e.weight for e in window(log, now)) / 1000


def strength_level(member, log, now):
    """B. Best lifts against bodyweight (needs data we don't collect)."""
    recent = window(log, now)
    ratios = []
    for lift, (_, share) in LIFTS.items():
        if share:
            tops = [best(e) for e in recent if e.lift == lift]
            ratios.append(max(tops, default=0) / member.bodyweight / share)
    return 50 * st.mean(ratios)


def attendance(member, log, now):
    """C. Sessions done / sessions planned over 4 weeks. Strict."""
    done = sum(sessions_per_week(window(log, now), now))
    return 100 * min(done / (4 * member.planned), 1)


def improvement(member, log, now):
    """D. Only getting stronger counts: 0% = 0 points, +10% = 100."""
    changes = []
    for lift in LIFTS:
        new = [best(e) for e in window(log, now) if e.lift == lift]
        old = [best(e) for e in window(log, now, gap=8) if e.lift == lift]
        if new and old:
            changes.append(max(new) / max(old) - 1)
    return 100 * min(max(st.mean(changes) / 0.10, 0), 1) if changes else 0


def experience_points(member, log, now):
    """E. Points that only go up, as in a game."""
    seen = [e for e in log if e.week <= now]
    return 10 * len({e.session for e in seen}) + sum(e.sets for e in seen)


def simple_blend(member, log, now):
    """F. The obvious mix: 40% attendance, 40% improvement, 20% variety."""
    groups = {LIFTS[e.lift][0] for e in window(log, now)}
    return (
        0.4 * attendance(member, log, now)
        + 0.4 * improvement(member, log, now)
        + 20 * len(groups) / len(GROUPS)
    )


MIN_SETS = 6  # a visit with fewer sets than this doesn't count as a session


def habit_part(member, log, now, weeks=4, keep=3):
    """The best `keep` of the last `weeks` weeks, each capped at the plan (0 to 1).

    Dropping the worst weeks forgives an illness or a wedding, and the cap
    means training more than the plan never scores more. A new member is
    judged only on the weeks since they joined.
    """
    weeks = min(weeks, now + 1)
    counts = sessions_per_week(window(log, now, weeks), now, weeks, min_sets=MIN_SETS)
    kept = sorted((min(n / member.planned, 1) for n in counts), reverse=True)[:keep]
    return sum(kept) / len(kept)


def progress_part(member, log, now):
    """Each exercise against the member's own past (0 to 1).

    Holding steady earns 0.7, +2.5% or more earns 1, and -10% earns 0.
    It uses the second-best session on both sides, so one typo or one lucky
    day can't move it. With nothing to compare yet it stays at 0.7.
    """
    def typical_top(entries, lift):
        tops = {}
        for e in entries:
            if e.lift == lift:
                tops[e.session] = max(tops.get(e.session, 0), best(e))
        ranked = sorted(tops.values(), reverse=True)
        return ranked[1] if len(ranked) > 1 else None

    parts = []
    for lift in LIFTS:
        new = typical_top(window(log, now), lift)
        old = typical_top(window(log, now, weeks=8, gap=4), lift)
        if new and old:
            change = new / old - 1
            part = 0.7 + (change / 0.025 * 0.3 if change > 0 else change / 0.10 * 0.7)
            parts.append(min(max(part, 0), 1))
    return st.mean(parts) if parts else 0.7


def balance_part(member, log, now, weeks=4, keep=4):
    """Muscle groups trained at least `keep` times in `weeks` weeks, out of six.

    The target is once a week, not the guideline's twice, so a member on a
    2-day plan can still reach it.
    """
    hits = {}
    for e in window(log, now, weeks):
        hits.setdefault(LIFTS[e.lift][0], set()).add(e.session)
    target = min(keep, now + 1)
    return sum(min(len(s) / target, 1) for s in hits.values()) / len(GROUPS)


def habit_first(member, log, now, weights=(60, 25, 15), weeks=4, keep=3):
    """G. 60 habit + 25 progress + 15 balance. Best 3 of 4 weeks."""
    if not window(log, now, weeks):
        return 0
    parts = (
        habit_part(member, log, now, weeks, keep),
        progress_part(member, log, now),
        balance_part(member, log, now, weeks, 4),
    )
    return sum(w * p for w, p in zip(weights, parts))


def habit_first_forgiving(member, log, now, weights=(60, 25, 15)):
    """H. The same as G, but the best 4 of the last 6 weeks count."""
    return habit_first(member, log, now, weights, weeks=6, keep=4)


FORMULAS = {
    "A volume": volume,
    "B strength level": strength_level,
    "C attendance": attendance,
    "D improvement": improvement,
    "E points": experience_points,
    "F simple blend": simple_blend,
    "G habit first": habit_first,
    "H forgiving habit": habit_first_forgiving,
}


# --- Measuring -------------------------------------------------------------

def ranks(values):
    order = sorted(range(len(values)), key=values.__getitem__)
    out, i = [0.0] * len(values), 0
    while i < len(order):  # ties share their average rank
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2
        i = j + 1
    return out


def spearman(a, b):
    """-1 to 1: do two lists put people in the same order? 0 = unrelated."""
    return st.correlation(ranks(a), ranks(b))


def population(size, rng):
    """Random members whose effort has nothing to do with size, sex or level."""
    people = []
    for _ in range(size):
        sex = rng.choice("mf")
        weight = rng.gauss(76, 12) if sex == "m" else rng.gauss(63, 10)
        level = rng.uniform(1.0, 2.0)
        people.append(Member(
            sex=sex, bodyweight=min(max(weight, 42), 120), level=level,
            gain=0.016 * (2.1 - level),  # beginners improve fastest
            planned=rng.choice([2, 3, 3, 4]), adherence=rng.uniform(0.35, 1.0),
        ))
    return people


def scaled(formula, scale):
    """Puts A, B and E on a 0-100 scale so points can be compared."""
    return lambda m, log, now: min(100 * formula(m, log, now) / scale, 100)


def average(member, formula, now=WEEKS - 1, runs=200):
    return st.mean(formula(member, train(member, random.Random(i)), now) for i in range(runs))


def table(title, head, rows):
    print(f"\n### {title}\n")
    print("| " + " | ".join(head) + " |")
    print("|" + "---|" * len(head))
    for row in rows:
        print("| " + " | ".join(f"{c:.0f}" if isinstance(c, float) and abs(c) >= 2 else f"{c:.2f}" if isinstance(c, float) else str(c) for c in row) + " |")


def main():
    rng = random.Random(7)
    people = population(500, rng)
    logs = [train(p, rng) for p in people]
    now = WEEKS - 1

    formulas = {}
    for name, f in FORMULAS.items():
        if name[0] in "ABE":
            values = sorted(f(p, l, now) for p, l in zip(people, logs))
            f = scaled(f, values[int(0.95 * len(values))])
        formulas[name] = f

    rows = []
    for name, f in formulas.items():
        s = [f(p, l, now) for p, l in zip(people, logs)]
        men = st.mean(v for v, p in zip(s, people) if p.sex == "m")
        women = st.mean(v for v, p in zip(s, people) if p.sex == "f")
        rows.append([
            name,
            spearman(s, [p.adherence for p in people]),
            spearman(s, [p.bodyweight for p in people]),
            spearman(s, [p.level for p in people]),
            f"{men - women:+.0f}",
            f"{spearman(s, [p.planned for p in people]):.2f}",
        ])
    table("1. What does the score actually measure? (500 members)",
          ["Formula", "Follows effort (want 1)", "Follows bodyweight (want 0)",
           "Follows experience (want 0)", "Men minus women (want 0)", "Follows days in plan (want 0)"], rows)

    base = Member()
    cheats = {
        "junk volume": Member(trick="junk volume"),
        "low start": Member(trick="low start"),
        "one-set visits": Member(adherence=0.0, trick="one-set visits"),
        "typo": Member(trick="typo"),
        "7 days a week": Member(adherence=1.0, planned=7),
    }
    rows = []
    for name, f in formulas.items():
        honest = average(base, f)
        row = [name, honest]
        for label, m in cheats.items():
            if label == "7 days a week":
                # Trains daily, but is still scored against a 3-day plan.
                scored = lambda mm, log, now, f=f: f(Member(planned=3), log, now)
                row.append(f"{average(m, scored) - honest:+.0f}")
            else:
                row.append(f"{average(m, f) - honest:+.0f}")
        rows.append(row)
    table("2. Can it be cheated? (points gained over an honest member)",
          ["Formula", "Honest score", *cheats], rows)

    rows = []
    for name, f in formulas.items():
        moves, drops, waits = [], [], []
        for i in range(200):
            log = train(base, random.Random(i))
            path = [f(base, log, w) for w in range(14, WEEKS)]
            moves += [abs(a - b) for a, b in zip(path, path[1:])]
            away = Member(away=(16, 17), adherence=0.95)
            log = train(away, random.Random(i))
            before = st.mean(f(away, log, w) for w in (14, 15))
            after = [f(away, log, w) for w in range(16, WEEKS)]
            drops.append(before - min(after[:4]))
            waits.append(next((k - 1 for k, v in enumerate(after) if k >= 2 and v >= before - 5), 9))
        one = Member(away=(20,), adherence=0.95)
        single = []
        for i in range(200):
            log = train(one, random.Random(i))
            single.append(f(one, log, 19) - f(one, log, 20))
        rows.append([name, st.mean(moves), st.mean(single), st.mean(drops), st.mean(waits)])
    table("3. Is it calm and forgiving? (points)",
          ["Formula", "Normal weekly wobble", "Drop after 1 week off", "Drop after 2 weeks off", "Weeks to recover"], rows)

    cast = {
        "Beginner, regular": Member(gain=0.018),
        "Strong lifter, plateaued, regular": Member(level=2.0, gain=0.0, bodyweight=90),
        "Light woman, regular": Member(sex="f", bodyweight=48, gain=0.015),
        "Heavy man, regular": Member(bodyweight=110),
        "Age 62, 2 days, no gains": Member(planned=2, gain=0.0, adherence=0.95, bodyweight=68),
        "Heavy man, comes 1 time in 3": Member(bodyweight=110, level=1.8, adherence=0.33),
        "Only trains chest and arms": Member(lifts=("bench", "curl"), sets=6),
        "Only does planks": Member(lifts=("plank",), sets=8),
    }
    rows = [[who, *(average(m, f) for f in formulas.values())] for who, m in cast.items()]
    table("4. Eight familiar members", ["Member", *formulas], rows)

    rows = []
    for w in [(100, 0, 0), (80, 10, 10), (70, 20, 10), (60, 25, 15), (50, 30, 20), (40, 40, 20), (25, 50, 25)]:
        f = lambda m, log, now, w=w: habit_first_forgiving(m, log, now, w)
        s = [f(p, l, now) for p, l in zip(people, logs)]
        moves = []
        for i in range(60):
            log = train(base, random.Random(i))
            path = [f(base, log, k) for k in range(14, WEEKS)]
            moves += [abs(a - b) for a, b in zip(path, path[1:])]
        rows.append([
            "/".join(map(str, w)),
            spearman(s, [p.adherence for p in people]), spearman(s, [p.level for p in people]),
            st.mean(moves),
            average(cast["Beginner, regular"], f, runs=60) - average(cast["Strong lifter, plateaued, regular"], f, runs=60),
            average(base, f, runs=60) - average(cast["Only trains chest and arms"], f, runs=60),
        ])
    table("5. Tuning H: habit / progress / balance weights",
          ["Weights", "Follows effort", "Follows experience", "Weekly wobble",
           "Beginner minus plateaued", "Full body minus chest-and-arms"], rows)

    rows = []
    for name, f in formulas.items():
        fresh = Member(gain=0.018, adherence=1.0)
        rows.append([name, *(average(fresh, f, now=w - 1, runs=60) for w in (1, 2, 4, 8, 16, 26))])
    table("6. A new member who never misses", ["Formula", "Week 1", "Week 2", "Week 4", "Week 8", "Week 16", "Week 26"], rows)


if __name__ == "__main__":
    main()
