"""
Tests the FitScore in workouts/fitscore.py on invented members.

    python docs/fitscore/standing.py        (standard library only, fixed seed)

To avoid marking our own homework, the members do NOT follow the formula's
assumptions: how strength depends on size, sex and age is drawn at random for
every person from a wider range than the formula uses.
"""

import datetime
import math
import pathlib
import random
import statistics as st
import sys
from dataclasses import dataclass, replace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from workouts import fitscore as fs  # noqa: E402

DAY0 = datetime.date(2026, 1, 5)
MAIN = {"Back squat": 1.0, "Barbell bench press": 1.0, "Barbell row": 0.85, "Overhead press": 0.62, "Romanian deadlift": 0.75}


@dataclass
class Person:
    sex: str = "male"
    age: int = 28
    kg: float = 75
    level: float = 1.0       # strength against the Indian benchmark at the start
    trained: float = 0.3     # years of training already done: gains slow with ln(time)
    speed: float = 0.13      # how fast they respond (0.13 is about +35% in the first year)
    planned: int = 3
    shows_up: float = 0.85
    kg_per_week: float = 0.0
    lifts: tuple = tuple(MAIN)
    exponent: float = 0.6
    age_loss: float = 0.01
    away: tuple = ()
    trick: str = ""


def bodyweight(p, week):
    return p.kg + p.kg_per_week * week


def train(p, weeks, rng):
    out, done_years = [], 0.0
    for week in range(weeks):
        if week in p.away:
            continue
        n = sum(rng.random() < p.shows_up for _ in range(p.planned))
        if p.trick == "daily":
            n = 7
        gain = p.speed * math.log(1 + done_years / (p.trained + 0.08))
        done_years += min(n / p.planned, 1) / 52
        for i in range(n):
            entries = []
            for name in p.lifts:
                area, lift, share = fs.LIFTS[name]
                ref = fs.REFERENCE_KG[p.sex]
                exponent = p.exponent - 0.2 * (lift == "deadlift")  # size helps less on a deadlift
                one = (fs.BENCHMARK[p.sex][lift] * ref * (p.kg / ref) ** exponent * share
                       * (1 - p.age_loss * max(p.age - 35, 0)) * p.level * math.exp(gain) * rng.gauss(1, 0.03))
                reps = rng.choice((5, 8, 8, 10))
                kg = round(one / (1 + (reps + 2) / 30) / 2.5) * 2.5
                sets = 3
                if p.trick == "junk":
                    reps, kg, sets = 20, round(kg / 2 / 2.5) * 2.5, 9
                if p.trick == "low start" and week < weeks - 6:
                    kg *= 0.6
                if p.trick == "typo" and week == weeks - 2 and name == "Barbell bench press":
                    kg *= 10
                entries.append(fs.Entry(name, ((reps, max(kg, 2.5)),) * sets))
            out.append(fs.Workout(DAY0 + datetime.timedelta(days=7 * week + min(i * 2, 6) if n < 5 else 7 * week + i), tuple(entries)))
        if p.trick == "one set":
            done = {w.day for w in out}
            for d in range(7):
                day = DAY0 + datetime.timedelta(days=7 * week + d)
                if day not in done:
                    out.append(fs.Workout(day, (fs.Entry("Barbell curl", ((10, 10),)),), 5))
    return out


def score(p, log, week):
    today = DAY0 + datetime.timedelta(days=7 * week + 6)
    now, before = bodyweight(p, week), bodyweight(p, max(week - 8, 0))
    return fs.fitscore(log, fs.Body(p.age, now, p.sex), p.planned, today, before)


def average(p, week=25, runs=60):
    r = [score(p, train(p, week + 1, random.Random(i)), week) for i in range(runs)]
    return [st.mean(getattr(x, a) or 0 for x in r) for a in ("total", "strength", "rhythm", "climb")]


def ranks(v):
    order = sorted(range(len(v)), key=v.__getitem__)
    out = [0.0] * len(v)
    for i, k in enumerate(order):
        out[k] = i
    return out


def follow(a, b):
    return st.correlation(ranks(a), ranks(b))


def table(title, head, rows):
    print(f"\n### {title}\n\n| {' | '.join(head)} |\n|{'---|' * len(head)}")
    for r in rows:
        print("| " + " | ".join(f"{c:.0f}" if isinstance(c, float) and abs(c) >= 1.5 else f"{c:.2f}" if isinstance(c, float) else str(c) for c in r) + " |")


def main():
    # 1. Real people who were NOT used to build the benchmarks: group averages from papers.
    rows = []
    for who, sex, age, kg, bench in (
        ("Bengaluru men, never trained (120)", "male", 23, 64.5, 52.7),
        ("Bengaluru men, after 8 weeks (48, no supplement)", "male", 23, 66.1, 64.0),
        ("Vijayawada men, 6+ months of gym (40)", "male", 23, 72.2, 43.7),
        ("Vijayawada men, 8 weeks later (20, no supplement)", "male", 23, 72.2, 49.4),
        ("American men 20-29 (Cooper median)", "male", 25, 80, 1.06 * 80),
        ("American women 20-29 (Cooper median)", "female", 25, 63, 0.65 * 63),
        ("American men 60+ (Cooper median)", "male", 65, 80, 0.68 * 80),
        ("American women 60+ (Cooper median)", "female", 65, 63, 0.45 * 63),
    ):
        body = fs.Body(age, kg, sex)
        old = 50 + 50 * math.log2(bench / (fs.world_mark("bench", body) / 2))
        rows.append([who, f"{kg:.0f} kg", f"{bench:.0f} kg", old, fs.lift_points(bench, "bench", body)])
    table("1. Real groups on the bench press", ["Group", "Bodyweight", "Bench", "Old scale (world only)", "Indian scale"], rows)

    # 2. Fairness, 1000 people who break our assumptions.
    rng = random.Random(11)
    people = []
    for _ in range(1000):
        sex = rng.choice(("male", "female"))
        people.append(Person(
            sex, round(rng.triangular(18, 70, 28)), max(42, rng.gauss(76, 12) if sex == "male" else rng.gauss(63, 10)),
            level=math.exp(rng.gauss(math.log(0.75), 0.22)), trained=rng.choice((0, 0.1, 0.5, 1, 3)),
            speed=max(0.03, rng.gauss(0.13, 0.04)), planned=rng.choice((2, 3, 3, 4)), shows_up=rng.uniform(0.3, 1),
            exponent=rng.uniform(0.45, 0.75), age_loss=rng.uniform(0.006, 0.014)))
    logs = [train(p, 26, rng) for p in people]
    full = [score(p, log, 25) for p, log in zip(people, logs)]

    def bench_ratio(log, p):
        return fs._typical_best(log[-30:], p.kg).get("Back squat", 0) / p.kg

    def lifted(log):
        return sum(r * k for w in log[-12:] for e in w.entries for r, k in e.sets)

    ways = {"Total kg lifted": [lifted(l) for l in logs], "Squat / bodyweight": [bench_ratio(l, p) for l, p in zip(logs, people)],
            "Strength part": [f.strength for f in full], "Rhythm part": [f.rhythm for f in full],
            "Climb part": [f.climb for f in full], "**FitScore**": [f.total or 0 for f in full]}
    rows = []
    for name, v in ways.items():
        sd = st.pstdev(v)
        gap = (st.mean(x for x, p in zip(v, people) if p.sex == "male") - st.mean(x for x, p in zip(v, people) if p.sex == "female")) / sd
        rows.append([name, follow(v, [p.kg for p in people]), follow(v, [p.age for p in people]), f"{gap:+.2f}",
                     follow(v, [p.planned for p in people]), follow(v, [p.shows_up for p in people]), follow(v, [p.level for p in people])])
    table("2. What does it follow? 1000 people", ["Score", "Bodyweight (want 0)", "Age (want 0)", "Men minus women, in spreads (want 0)", "Days in plan (want 0)", "Showing up (want +)", "Strength for body (want +)"], rows)

    # 3. Goals: the same person type, one year apart.
    goals = {
        "Lose fat: -9 kg, lifts creep up": Person(kg=88, level=0.7, speed=0.06, kg_per_week=-0.17),
        "Build muscle: +5 kg": Person(kg=65, level=0.7, speed=0.15, kg_per_week=0.10),
        "Get strong": Person(kg=78, level=0.9, speed=0.15, trained=1),
        "Stay healthy at 62": Person(age=62, kg=70, level=0.75, speed=0.08, planned=2, shows_up=0.9),
        "Start from zero (woman, 52 kg)": Person(sex="female", kg=52, level=0.5, speed=0.15),
        "Advanced, already near the top": Person(kg=85, level=1.5, trained=6, speed=0.13),
    }
    rows = []
    for name, p in goals.items():
        a, b = average(p, 3), average(p, 51)
        rows.append([name, a[0], b[0], f"{b[0] - a[0]:+.0f}", b[1], b[2], b[3], fs.rank_for(b[0])])
    table("3. Different goals, one formula", ["Goal", "Week 4", "Week 52", "Change", "Strength", "Rhythm", "Climb", "Rank"], rows)

    # 4. Familiar members.
    cast = {
        "Beginner, regular": Person(level=0.6, trained=0), "Strong, regular, plateaued": Person(kg=90, level=1.5, trained=8),
        "Strong, comes 1 time in 3": Person(kg=100, level=1.5, trained=8, shows_up=0.33),
        "Light woman, regular": Person(sex="female", kg=48, level=0.8), "Heavy man, regular": Person(kg=110, level=0.8),
        "Only chest": Person(lifts=("Barbell bench press", "Overhead press")),
    }
    table("4. Familiar members at week 26", ["Member", "FitScore", "Strength", "Rhythm", "Climb"], [[n, *average(p)] for n, p in cast.items()])

    # 5. Cheats, against an honest twin.
    honest = average(Person())[0]
    rows = [["Honest", honest, "0"]]
    for t in ("junk", "low start", "typo", "one set", "daily"):
        v = average(Person(trick=t, shows_up=0.0 if t == "one set" else 0.85))[0]
        rows.append([t, v, f"{v - honest:+.0f}"])
    table("5. Cheating", ["Trick", "FitScore", "Gain"], rows)

    # 6. Calm, and kind about time off.
    wobble, drops = [], {0: [], 1: [], 2: [], 4: []}
    for i in range(60):
        log = train(Person(), 26, random.Random(i))
        path = [score(Person(), log, w).total for w in range(12, 26)]
        wobble += [abs(a - b) for a, b in zip(path, path[1:])]
        for off in drops:
            p = Person(away=tuple(range(20, 20 + off)))
            log = train(p, 28, random.Random(i))
            path = [score(p, log, w).total for w in range(18, 26)]
            drops[off].append(path[1] - min(path[2:]))
    table("6. Calm and forgiving (points out of 1000; drops compare with an identical twin who didn't stop)", ["Normal week", "1 week off", "2 weeks off", "4 weeks off"], [[st.mean(wobble), *(st.mean(drops[n]) - st.mean(drops[0]) for n in (1, 2, 4))]])

    # 7. The weights, and the rank ladder.
    rows = []
    for w in ((3, 5, 2), (4, 4, 2), (5, 3, 2), (6, 2, 2), (7, 2, 1)):
        v = [w[0] * f.strength + w[1] * f.rhythm + w[2] * f.climb for f in full]
        mix = lambda n: sum(a * b for a, b in zip(w, average(cast[n])[1:]))  # noqa: E731
        rows.append(["/".join(str(10 * x) for x in w), follow(v, [p.shows_up for p in people]), follow(v, [p.level for p in people]),
                     f"{mix('Strong, comes 1 time in 3') - mix('Light woman, regular'):+.0f}"])
    table("7. Why 40/40/20", ["Strength/Rhythm/Climb", "Follows showing up", "Follows strength", "Strong skipper minus light regular (want below 0)"], rows)
    named = [f.rank for f in full if f.total]
    table("8. Where 1000 people land", ["Rank", "From", "Share"], [[n, s, f"{100 * named.count(n) / len(named):.0f}%"] for s, n in fs.RANKS])


if __name__ == "__main__":
    main()
