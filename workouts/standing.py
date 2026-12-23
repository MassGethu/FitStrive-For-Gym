"""
M13: where a member stands. Turns logged workouts into the FitScore and the
picture of it on their home page.

The formula itself is in workouts/fitscore.py (plain Python, no database).
This module reads the logs, runs the formula once for each of the last ten
weeks, and works out the drawing: "ascent" (the score as altitude) or "bar"
(the score as plates). Nothing is stored (AGENTS.md rule 3).

Only the member sees any of this, so everything here starts from their own
sessions and is called with request.user only.
"""

import datetime
import math
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from accounts.services import age_on
from core.permissions import own_sessions
from training.models import Exercise

from . import fitscore as fs
from .models import BodyWeight, ScoreProfile, SetLog

WEEKS_SHOWN = 10
# The oldest point shown is 9 weeks ago and looks back 12 weeks from there.
WEEKS_READ = WEEKS_SHOWN - 1 + 12
WEIGHT_OLD_AFTER = datetime.timedelta(days=30)
STEP_KG = 2.5  # the smallest jump most gyms' plates and dumbbells allow
AGE_UNKNOWN = 30  # no birth date: compare with an adult whose age changes nothing


@dataclass
class NextStep:
    """The quickest way up, for the templates to put into words. `kind`: rhythm, area, lift or hold."""

    kind: str
    points: int = 0
    area: str = ""
    exercise: str = ""
    now: str = ""
    then: str = ""


@dataclass
class Standing:
    profile: ScoreProfile
    weight: BodyWeight
    score: fs.FitScore
    rank: str = ""
    next_rank: str = ""
    to_next: int = 0
    change: int = 0
    change_weeks: int = 0
    step: NextStep | None = None
    parts: list = field(default_factory=list)
    drawing: dict = field(default_factory=dict)

    @property
    def change_down(self) -> int:
        return -self.change

    @property
    def weight_is_old(self) -> bool:
        return timezone.localdate() - self.weight.date > WEIGHT_OLD_AFTER


# --- Settings -----------------------------------------------------------------------------------


@transaction.atomic
def save_settings(user, *, kg, days_per_week, view) -> ScoreProfile:
    """Turn the score on, or change what it uses. A weight saved twice in a day keeps the last one."""
    profile, _ = ScoreProfile.objects.update_or_create(
        user=user, defaults={"days_per_week": days_per_week, "view": view}
    )
    BodyWeight.objects.update_or_create(user=user, date=timezone.localdate(), defaults={"kg": kg})
    return profile


@transaction.atomic
def turn_off(user):
    """Remove everything collected for the score. The workouts stay."""
    BodyWeight.objects.filter(user=user).delete()
    ScoreProfile.objects.filter(user=user).delete()


# --- Reading the logs -----------------------------------------------------------------------------


def _workouts(user, today) -> list[fs.Workout]:
    """The person's logged workouts, in the shape the formula takes."""
    since = today - datetime.timedelta(weeks=WEEKS_READ)
    rows = (
        SetLog.objects.filter(session__in=own_sessions(user), session__started_at__date__gte=since)
        .order_by("session__started_at", "session_id", "position", "set_no")
        .values(
            "session_id", "session__started_at", "session__ended_at", "exercise_id", "exercise__name",
            "exercise__muscle_group", "exercise__gym", "exercise__owner", "reps", "weight_kg",
        )
    )
    sessions = {}
    for r in rows:
        day, minutes, entries = sessions.setdefault(
            r["session_id"],
            (
                timezone.localtime(r["session__started_at"]).date(),
                (r["session__ended_at"] - r["session__started_at"]).total_seconds() / 60,
                {},
            ),
        )
        # Benchmarks are found by name, and only library exercises have them. A
        # gym's or member's own exercise gets a name that can't match one; it
        # still counts for Rhythm and Climb.
        seeded = r["exercise__gym"] is None and r["exercise__owner"] is None
        name = r["exercise__name"] if seeded else f"#{r['exercise_id']}"
        cardio = r["exercise__muscle_group"] == Exercise.Muscle.CARDIO
        kg = None if r["weight_kg"] is None else float(r["weight_kg"])
        entries.setdefault((name, cardio), []).append((r["reps"], kg))
    return [
        fs.Workout(day, tuple(fs.Entry(name, tuple(sets), cardio) for (name, cardio), sets in entries.items()), minutes)
        for day, minutes, entries in sessions.values()
    ]


def _weight_on(weights, day) -> BodyWeight:
    """The latest weight known on that day, or the first one ever for days before it."""
    return next((w for w in reversed(weights) if w.date <= day), weights[0])


# --- The standing -----------------------------------------------------------------------------------


def standing(user) -> Standing | None:
    """Where this person stands today, or None if they haven't turned the score on."""
    profile = ScoreProfile.objects.filter(user=user).first()
    weights = list(BodyWeight.objects.filter(user=user))
    if profile is None or not weights:
        return None
    today = timezone.localdate()
    workouts = _workouts(user, today)
    age = age_on(user.date_of_birth, today) if user.date_of_birth else AGE_UNKNOWN

    def body_on(day):
        return fs.Body(age, float(_weight_on(weights, day).kg), user.gender)

    def score_on(day):
        before = float(_weight_on(weights, day - datetime.timedelta(weeks=8)).kg)
        return fs.fitscore(workouts, body_on(day), profile.days_per_week, day, before)

    # Oldest first, today last.
    scores = [score_on(today - datetime.timedelta(weeks=ago)) for ago in range(WEEKS_SHOWN - 1, -1, -1)]
    now = scores[-1]
    result = Standing(profile, weights[-1], now)
    result.parts = [
        {"name": name, "got": round(share * worth), "max": 100 * worth, "percent": round(share)}
        for name, share, worth in (
            ("Rhythm", now.rhythm, fs.WEIGHTS["rhythm"]),
            ("Strength", now.strength, fs.WEIGHTS["strength"]),
            ("Climb", now.climb, fs.WEIGHTS["climb"]),
        )
    ]
    if now.total is None:
        result.drawing = _terrain([]) if profile.view == ScoreProfile.View.ASCENT else _bar(None)
        return result

    # The unbroken run of scores up to today.
    path = []
    for s in reversed(scores):
        if s.total is None:
            break
        path.insert(0, s.total)
    result.rank = fs.held_rank(path)
    result.change, result.change_weeks = path[-1] - path[0], len(path) - 1
    higher = next(((at, name) for at, name in fs.RANKS if at > _rank_start(result.rank)), None)
    if higher:
        # Just after a drop the held rank can be above the score; count from the score either way.
        result.to_next, result.next_rank = higher[0] - now.total, higher[1]
    result.step = _next_step(now, workouts, body_on(today), today)
    if profile.view == ScoreProfile.View.ASCENT:
        result.drawing = _terrain(path, result.rank, result.next_rank)
    else:
        result.drawing = _bar(result.parts)
    return result


def _rank_start(rank) -> int:
    return next(at for at, name in fs.RANKS if name == rank)


def _next_step(score, workouts, body, today) -> NextStep:
    """
    The one thing most worth doing. Turning up first, then an area never
    trained, then a small jump on the weakest area's best exercise.
    """
    if score.rhythm < 75:
        return NextStep("rhythm", points=round((100 - score.rhythm) * fs.WEIGHTS["rhythm"]))
    recent = [w for w in workouts if (today - w.day).days < 12 * 7]
    best = fs.best_lifts(recent, body)
    for area, found in best.items():
        if found is None:
            return NextStep("area", area=area)
    area, (_, exercise) = min(best.items(), key=lambda item: item[1][0])

    # Their heaviest set the last time they did it.
    last = max((w for w in recent if any(e.exercise == exercise for e in w.entries)), key=lambda w: w.day)
    reps, kg = max((s for e in last.entries if e.exercise == exercise for s in e.sets), key=lambda s: (s[1] or 0, s[0]))
    own = fs.BODYWEIGHT_SHARE.get(exercise, 0) * body.bodyweight
    cap = 30 if own else 12
    if kg:
        reps_then, kg_then = reps, kg + STEP_KG
        now, then = f"{kg:g} kg", f"{kg_then:g} kg"
    else:
        reps_then, kg_then = reps + 1, 0
        now, then = f"{reps} reps", f"{reps_then} reps"
    points = [
        fs.exercise_points(exercise, fs.estimated_max(r, own + (k or 0), cap), body) if r else 0
        for r, k in ((reps, kg), (reps_then, kg_then))
    ]
    gain = round((points[1] - points[0]) * fs.WEIGHTS["strength"] / len(best))
    if gain < 1:
        return NextStep("hold")
    return NextStep("lift", points=gain, area=area, exercise=exercise, now=now, then=then)


# --- Drawings: SVG numbers for the templates, like services._chart ------------------------------------

MAP_W, MAP_H = 372, 292
STEP_X, TODAY_X = 32, 302
LABEL_LEFT, LABEL_RIGHT = 14, 358
GROUND = 5  # layers of hill


def empty_map() -> dict:
    """The mountain for someone who hasn't turned the score on yet."""
    return _terrain([])


def _ground_at(ground, x) -> float:
    """The height of the hill at x, on the straight line between its two nearest points."""
    for (x1, y1), (x2, y2) in zip(ground, ground[1:]):
        if x1 <= x <= x2:
            return y1 + (y2 - y1) * (x - x1) / (x2 - x1)
    return ground[-1][1]


def _terrain(path, rank="", next_rank="") -> dict:
    """
    The Ascent: weekly scores as the ground walked, ranks as camps. The scale
    runs from just under the lowest point to just over the next camp, so both
    a beginner's and a champion's climb fill the map.
    """
    walked = path or [210, 215, 230, 240]  # no score yet: a gentle slope to stand on
    starts = {name: at for at, name in fs.RANKS}
    top = max([*walked, starts.get(next_rank, 0)]) + 28
    low = min(min(walked) - 25, top - 170)

    def y(score):
        return round(262 - (score - low) / (top - low) * 226, 1)

    xs = [TODAY_X - STEP_X * i for i in range(len(walked) - 1, -1, -1)]
    trail = [(x, y(s)) for x, s in zip(xs, walked)]
    # Beyond the trail: level ground behind the first point, and the ridge falling away after today.
    ground = [(-10, min(trail[0][1] + 14, 276)), *trail, (340, trail[-1][1] + 30), (382, trail[-1][1] + 62)]
    layers = []
    for k in range(GROUND):
        points = " L".join(
            f"{x},{round(yy + 22 * k + (5 * math.sin(i * 1.7 + k) if k else 0), 1)}" for i, (x, yy) in enumerate(ground)
        )
        layers.append(f"M{points} V{MAP_H + 8} H-10Z")

    # Camps, the next one first so it always gets its label; skip any that would touch another.
    falling = len(path) > 1 and path[0] > path[-1]
    camps = []

    def fits(label, at):
        # The hill is drawn over the labels: keep only those standing clear of it.
        width = 7 * len(label)
        left = LABEL_RIGHT - width if falling else LABEL_LEFT
        return all(_ground_at(ground, left + width * i / 6) > y(at) for i in range(7))

    if path:
        order = sorted(fs.RANKS, key=lambda r: (r[1] != next_rank, r[1] != rank))
        for at, name in order:
            if low < at < top and all(abs(y(at) - c["y"]) >= 20 for c in camps):
                camps.append({"y": y(at), "label_y": y(at) - 6, "at": at, "name": name, "is_next": name == next_rank,
                              "label_fits": fits(f"{at} {name}", at)})
    return {
        "layers": layers,
        "trail": "M" + " L".join(f"{x},{yy}" for x, yy in trail) if len(path) > 1 else "",
        "x": trail[-1][0],
        "y": trail[-1][1],
        "camps": camps,
        # Labels sit where the ground is lower, or the hill would cover them.
        "label_x": LABEL_RIGHT if falling else LABEL_LEFT,
        "anchor": "end" if falling else "start",
    }


PLATES = {"Rhythm": ("rhythm", 88), "Strength": ("strength", 88), "Climb": ("climb", 62)}
PLATE_FULL, BAR_Y = 250, 133


def _bar(parts) -> dict:
    """The Loaded bar: plate width = how much a part can be worth, height = the share of it earned."""
    x, plates = 22, []
    for name, (key, width) in PLATES.items():
        part = next((p for p in parts or [] if p["name"] == name), None)
        # A plate must stay tall enough for its two lines of text.
        height = max(PLATE_FULL * part["percent"] / 100, 64) if part else 0
        plates.append({
            "key": key, "name": name, "got": part["got"] if part else None,
            "x": x, "width": width, "middle": x + width / 2,
            "y": round(BAR_Y - height / 2, 1), "height": round(height, 1),
        })
        x += width + 10
    return {"plates": plates, "collar_x": x}
