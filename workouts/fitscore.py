"""
FitScore: one number, out of 1000, for where a person stands.

docs/FITSCORE.md explains and tests it; workouts/standing.py feeds it logged
workouts for the member's home page.

    FitScore = 4 x Strength + 4 x Rhythm + 2 x Climb        (each part is 0-100)

Strength  How strong you are *for your body* (sex, age and bodyweight), between
          three marks:  0 = half the Indian benchmark, 50 = the Indian
          benchmark, 100 = the world mark. So the scale starts Indian and
          turns global on the way up.
Rhythm    Sessions done / sessions planned, best 4 of the last 6 weeks.
Climb     Against your own past: how much of the gap between you and 100 you
          closed. Holding steady = 60, closing 5% of the gap = 100.

Why a logarithm: strength grows in percentages, so +5% earns the same points
at 20 kg and at 200 kg. Why "the gap": someone near their limit gains slowly,
so a small gain there is worth as much as a big one for a beginner.

Plain Python, no Django and no database: numbers in, numbers out. That keeps
it easy to test, and nothing is stored (AGENTS.md rule 3).
"""

import datetime
import math
import statistics
from dataclasses import dataclass, field

# --- Benchmarks ----------------------------------------------------------------------------
# WORLD scores 100: what a top-10% drug-tested powerlifter aged 18-35 lifts, as a
# multiple of bodyweight. Source: van den Hoek 2024, https://pubmed.ncbi.nlm.nih.gov/39060209/
WORLD = {
    "male": {"squat": 2.83, "bench": 1.95, "deadlift": 3.25},
    "female": {"squat": 2.26, "bench": 1.35, "deadlift": 2.66},
}
# How much Indian national-level lifters lift compared with American ones of the same
# sex and size. Measured from public results; docs/FITSCORE.md says how.
INDIA = {
    "male": {"squat": 0.88, "bench": 0.83, "deadlift": 0.90},
    "female": {"squat": 0.82, "bench": 0.75, "deadlift": 0.83},
}
# BENCHMARK scores 50: half the world mark, scaled to India. It is the same for every
# member: we never ask anyone's ethnicity. After the pilot, check it against real logs.
BENCHMARK = {sex: {lift: WORLD[sex][lift] / 2 * INDIA[sex][lift] for lift in WORLD[sex]} for sex in WORLD}
# Heavier people lift more, but not in proportion. Bench and squat:
# https://pubmed.ncbi.nlm.nih.gov/10613442/. Deadlift: measured from the same results as
# INDIA, where both countries gave about 0.4.
BODY_EXPONENT = {"squat": 0.60, "bench": 0.57, "deadlift": 0.40}
REFERENCE_KG = {"male": 80, "female": 63}  # our assumption: the weight where the ratio applies as is
AGE_FROM, AGE_LOSS = 35, 0.01  # our estimate: both marks drop 1% a year after 35

# Exercise -> (area, benchmark lift, how much people lift on it compared with that lift).
# Dumbbells are the weight of ONE dumbbell. Only the three main lifts have published
# numbers. The other shares are our estimates, and machines differ between gyms, so a
# trainer should check this table before members see a score.
LIFTS = {
    "Back squat": ("legs", "squat", 1.0), "Front squat": ("legs", "squat", 0.8),
    "Smith machine squat": ("legs", "squat", 1.0), "Hack squat": ("legs", "squat", 1.2),
    "Leg press": ("legs", "squat", 1.9), "Goblet squat": ("legs", "squat", 0.4),
    "Bulgarian split squat": ("legs", "squat", 0.25), "Walking lunge": ("legs", "squat", 0.25),
    "Deadlift": ("legs", "deadlift", 1.0), "Sumo deadlift": ("legs", "deadlift", 1.0),
    "Romanian deadlift": ("legs", "deadlift", 0.75), "Dumbbell Romanian deadlift": ("legs", "deadlift", 0.3),
    "Hip thrust": ("legs", "deadlift", 1.0),
    "Barbell bench press": ("push", "bench", 1.0), "Incline barbell bench press": ("push", "bench", 0.8),
    "Decline barbell bench press": ("push", "bench", 1.0), "Close-grip bench press": ("push", "bench", 0.9),
    "Dumbbell bench press": ("push", "bench", 0.4), "Incline dumbbell press": ("push", "bench", 0.35),
    "Machine chest press": ("push", "bench", 1.0), "Overhead press": ("push", "bench", 0.62),
    "Seated dumbbell shoulder press": ("push", "bench", 0.27), "Machine shoulder press": ("push", "bench", 0.65),
    "Push-up": ("push", "bench", 1.0), "Chest dip": ("push", "bench", 1.25),
    "Barbell row": ("pull", "bench", 0.85), "T-bar row": ("pull", "bench", 0.85),
    "One-arm dumbbell row": ("pull", "bench", 0.4), "Lat pulldown": ("pull", "bench", 0.9),
    "Close-grip lat pulldown": ("pull", "bench", 0.9), "Seated cable row": ("pull", "bench", 0.9),
    "Machine row": ("pull", "bench", 0.9), "Pull-up": ("pull", "bench", 1.2), "Chin-up": ("pull", "bench", 1.2),
}
AREAS = ("legs", "push", "pull")
# Share of your own weight you move, added to any weight you log.
BODYWEIGHT_SHARE = {"Push-up": 0.64, "Chest dip": 1.0, "Pull-up": 1.0, "Chin-up": 1.0}
# The number logged here is help, not load: more kg means easier. Never compare it.
NOT_COMPARABLE = {"Assisted pull-up"}

WEIGHTS = {"strength": 4, "rhythm": 4, "climb": 2}
STARTING_DAYS = 28  # of an exercise: the best in them is where Climb starts counting (_starting_point)
PLACEMENT = 3       # workouts before the rank is shown; the score itself comes after the first
MIN_SETS = 6        # a smaller visit isn't a session...
MIN_CARDIO_MIN = 20  # ...unless it's at least this long and has cardio in it
TYPO_OVER = 1.5
STEADY = 60         # Climb when you hold your level

RANKS = (  # (from this score, name): the Schools ladder, same names
    (0, "Bronze 3"), (300, "Bronze 2"), (360, "Bronze 1"), (420, "Silver 3"), (470, "Silver 2"),
    (520, "Silver 1"), (570, "Gold 3"), (620, "Gold 2"), (670, "Gold 1"), (730, "Elite"),
    (800, "Champion"), (880, "Unreal"),
)
RANK_HOLD_WEEKS = 4


# --- Input and output ------------------------------------------------------------------------


@dataclass(frozen=True)
class Body:
    age: int
    bodyweight: float
    sex: str = ""  # "male", "female"; anything else is compared with the middle of the two


@dataclass(frozen=True)
class Entry:
    """One exercise in one workout: its sets as (reps, kg or None)."""

    exercise: str
    sets: tuple
    cardio: bool = False


@dataclass(frozen=True)
class Workout:
    day: datetime.date
    entries: tuple
    minutes: int = 45
    light: bool = False  # a tired day (M16); the score doesn't use it, the "next step" does


@dataclass
class FitScore:
    total: int | None  # None before there's enough to go on
    strength: float
    rhythm: float
    climb: float
    areas: dict = field(default_factory=dict)  # legs / push / pull -> 0-100, or None if never done
    waiting_for: str = ""  # why total is None, in words for the member

    @property
    def rank(self) -> str | None:
        return None if self.total is None else rank_for(self.total)


# --- Strength ----------------------------------------------------------------------------------


def clamp(value, low=0.0, high=100.0):
    return max(low, min(high, value))


def estimated_max(reps, kg, max_reps=12):
    """One-rep max by Epley's formula. Above about 12 reps it gets unreliable, so stop there."""
    return kg * (1 + min(reps, max_reps) / 30) if reps else 0


def _mark(table, lift: str, body: Body) -> float:
    """A table's bodyweight multiple, turned into kg for this body."""

    def for_sex(sex):
        reference = REFERENCE_KG[sex]
        return table[sex][lift] * reference * (body.bodyweight / reference) ** BODY_EXPONENT[lift]

    if body.sex in table:
        kg = for_sex(body.sex)
    else:
        kg = math.sqrt(for_sex("male") * for_sex("female"))
    return kg * max(1 - AGE_LOSS * max(body.age - AGE_FROM, 0), 0.5)


def benchmark(lift: str, body: Body) -> float:
    """The kg that scores 50 on squat, bench or deadlift for this body (India)."""
    return _mark(BENCHMARK, lift, body)


def world_mark(lift: str, body: Body) -> float:
    """The kg that scores 100 (the world's top 10%)."""
    return _mark(WORLD, lift, body)


def lift_points(kg: float, lift: str, body: Body) -> float:
    """
    0 to 100 for one lift. Below the benchmark, 50 points per doubling. Above
    it, the last 50 points stretch from the Indian benchmark to the world mark,
    so the higher you score, the less "Indian" the comparison is.
    """
    mark = benchmark(lift, body)
    doublings = math.log2(kg / mark)
    if doublings > 0:
        doublings /= math.log2(world_mark(lift, body) / mark)
    return clamp(50 + 50 * doublings)


def _best(entry: Entry, bodyweight: float) -> float:
    own = BODYWEIGHT_SHARE.get(entry.exercise, 0) * bodyweight
    cap = 30 if own else 12  # push-ups are done for long sets
    return max((estimated_max(reps, own + float(kg or 0), cap) for reps, kg in entry.sets), default=0)


def _typical_best(workouts, bodyweight) -> dict:
    """
    exercise -> the second-best session (the best if there's only one), so
    one lucky day can't move the score.

    Typos need more than that: the logging screen fills in last time's
    numbers, so 400 typed for 40 comes back next time. With 4 or more sessions
    to compare, anything over 1.5 times the person's usual is left out.
    """
    tops = {}
    for w in workouts:
        for e in w.entries:
            if not e.cardio and e.exercise not in NOT_COMPARABLE:
                tops.setdefault(e.exercise, []).append(_best(e, bodyweight))
    typical = {}
    for name, values in tops.items():
        if len(values) >= 4:
            usual = statistics.median(values)
            values = [v for v in values if v <= TYPO_OVER * usual]
        values = sorted(values, reverse=True)
        if values and values[0] > 0:
            typical[name] = values[min(1, len(values) - 1)]
    return typical


def exercise_points(name: str, kg: float, body: Body) -> float:
    """0 to 100 for an estimated one-rep max on any exercise in LIFTS."""
    _, lift, share = LIFTS[name]
    return lift_points(kg / share, lift, body)


def best_lifts(workouts, body: Body, skip=()) -> dict:
    """legs / push / pull -> (points, exercise) for its best exercise, or None if never done."""
    best = {area: None for area in AREAS if area not in skip}
    for name, kg in _typical_best(workouts, body.bodyweight).items():
        if name not in LIFTS or LIFTS[name][0] not in best:
            continue
        area = LIFTS[name][0]
        found = (exercise_points(name, kg, body), name)
        best[area] = max(found, best[area] or found)
    return best


def strength(workouts, body: Body, skip=()) -> tuple[float, dict]:
    """
    The average of legs, push and pull over the last 12 weeks, each from its
    best exercise. An area never trained counts as 0, unless it's in `skip`
    (an injury, say), which a trainer would set.
    """
    areas = {area: best and best[0] for area, best in best_lifts(workouts, body, skip).items()}
    return sum(p or 0 for p in areas.values()) / max(len(areas), 1), areas


# --- Rhythm and climb -----------------------------------------------------------------------------


def _counts(w: Workout) -> bool:
    return sum(len(e.sets) for e in w.entries) >= MIN_SETS or (
        w.minutes >= MIN_CARDIO_MIN and any(e.cardio for e in w.entries)
    )


def rhythm(workouts, planned: int, today: datetime.date, weeks: int = 6, keep: int = 4) -> float:
    """
    Best 4 of the last 6 weeks, so a holiday costs little. Weeks are 7-day
    blocks ending today: a new week never starts at zero on a Monday.

    The first 4 weeks can't have a "best 4" yet. There it's the days trained
    out of the days due by now, so each workout of week one lifts it and day 8
    doesn't take it away again from someone who is on plan.
    """
    visits = {w.day for w in workouts if _counts(w)}  # two workouts in one day are one visit
    if not visits:
        return 0
    days_in = (today - min(visits)).days + 1
    if days_in < 7 * keep:
        return 100 * min(len(visits) / max(planned, planned * days_in // 7), 1)
    done = [0] * weeks
    for day in visits:
        ago = (today - day).days // 7
        if 0 <= ago < weeks:
            done[ago] += 1
    known = min(weeks, days_in // 7)  # whole weeks only: the first one may be cut short by where today falls
    kept = sorted((min(n / planned, 1) for n in done[:known]), reverse=True)[:keep]
    return 100 * sum(kept) / len(kept)


def placement(workouts, today: datetime.date) -> int:
    """How many of the placement workouts are done. The rank is revealed after the last one."""
    return min(len({w.day for w in workouts if w.day <= today and _counts(w)}), PLACEMENT)


def _starting_point(workouts, bodyweight) -> dict:
    """
    exercise -> its best in the first 4 weeks of doing it. Without this,
    holding back in the first workouts would look like a big climb a month
    later. Now that pays only after a whole month of lower scores.
    """
    first, best = {}, {}
    for w in sorted(workouts, key=lambda w: w.day):
        for e in w.entries:
            top = 0 if e.cardio or e.exercise in NOT_COMPARABLE else _best(e, bodyweight)
            if top and (w.day - first.setdefault(e.exercise, w.day)).days < STARTING_DAYS:
                best[e.exercise] = max(best.get(e.exercise, 0), top)
    return best


def climb(recent, earlier, level: float, bodyweight: float, bodyweight_before=None, start=None) -> float:
    """
    Every exercise done in both periods, against yourself. Works for any
    exercise, custom ones too. Losing weight while keeping your lifts counts
    as a gain, because you're stronger for your size.

    Changes count 50 points per doubling for everyone. Above the benchmark
    Strength moves a little slower than that (lift_points), so there "5% of the
    gap" is really about 4%.

    `start` is _starting_point: gains only count above it. It can cancel a gain
    but never make a loss, so a typo in the first days can't cost anyone points.
    """
    before = bodyweight_before or bodyweight
    new, old = _typical_best(recent, bodyweight), _typical_best(earlier, before)
    lighter = (before / bodyweight) ** 0.6
    for name in new.keys() & old.keys():
        old[name] = max(old[name], min((start or {}).get(name, 0), new[name]))
    changes = [50 * math.log2(new[n] / old[n] * lighter) for n in new if n in old]
    if not changes:
        return STEADY
    change = sum(clamp(c, -15, 15) for c in changes) / len(changes)
    if change < 0:
        return clamp(STEADY + change * STEADY / 8)  # 8 points is about 10% weaker
    return clamp(STEADY + (100 - STEADY) * change / (0.05 * max(100 - level, 10)))


# --- The score ----------------------------------------------------------------------------------------


def fitscore(workouts, body: Body, planned: int, today: datetime.date, bodyweight_before=None, skip=()) -> FitScore:
    past = [w for w in workouts if w.day <= today]
    age_in_weeks = lambda w: (today - w.day).days / 7  # noqa: E731
    level, areas = strength([w for w in past if age_in_weeks(w) < 12], body, skip)
    moving = climb(
        [w for w in past if age_in_weeks(w) < 4],
        [w for w in past if 4 <= age_in_weeks(w) < 12],
        level, body.bodyweight, bodyweight_before, _starting_point(past, bodyweight_before or body.bodyweight),
    )
    regular = rhythm(past, planned, today)

    waiting = ""
    if not any(_counts(w) for w in past):
        waiting = f"Your first score comes after your first workout of {MIN_SETS} sets or more."
    # Nobody trains, nobody climbs: with no recent workout, Climb fades with Rhythm.
    if not any(age_in_weeks(w) < 4 for w in past):
        moving = min(moving, regular)
    total = round(WEIGHTS["strength"] * level + WEIGHTS["rhythm"] * regular + WEIGHTS["climb"] * moving)
    return FitScore(None if waiting else total, level, regular, moving, areas, waiting)


# --- Ranks -----------------------------------------------------------------------------------------------


def rank_for(score: float) -> str:
    return [name for start, name in RANKS if score >= start][-1]


def held_rank(weekly_scores) -> str | None:
    """
    The rank to show: from the best score of the last 4 weeks (oldest first).
    You go up at once, and one bad week never takes a rank away.
    """
    recent = [s for s in weekly_scores[-RANK_HOLD_WEEKS:] if s is not None]
    return rank_for(max(recent)) if recent else None
