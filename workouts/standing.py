"""
M13: where a member stands. Turns logged workouts into the FitScore and the
picture of it on their home page.

The formula itself is in workouts/fitscore.py (plain Python, no database).
This module reads the logs, runs the formula once for each of the last ten
weeks, and works out the drawing: "ascent" (the score as altitude) or "bar"
(the score as plates). Nothing is stored (AGENTS.md rule 3).

Only the member sees any of this, so everything here starts from their own
sessions and is called with request.user only. The one exception is
workouts/leaderboard.py, for people who chose to show their score.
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
from .models import BodyWeight, LeaderboardEntry, ScoreProfile, SetLog

WEEKS_SHOWN = 10
# The oldest point shown is 9 weeks ago and looks back 12 weeks from there.
WEEKS_READ = WEEKS_SHOWN - 1 + 12
WEIGHT_OLD_AFTER = datetime.timedelta(days=30)
STEP_KG = 2.5  # the smallest jump most gyms' plates and dumbbells allow
EARLY_DAYS = 28  # until then the climb is drawn workout by workout, not week by week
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
    placement: int = 0  # placement workouts done, up to fs.PLACEMENT
    change: int = 0
    change_weeks: int = 0  # 0 in the first weeks: then the change is since their first score
    has_change: bool = False
    step: NextStep | None = None
    parts: list = field(default_factory=list)
    drawing: dict = field(default_factory=dict)

    @property
    def revealed(self) -> bool:
        """The rank is kept back until the last placement workout, so it can be a moment."""
        return bool(self.rank) and self.placement >= fs.PLACEMENT

    @property
    def pips(self) -> list:
        return [n < self.placement for n in range(fs.PLACEMENT)]

    @property
    def placements_left(self) -> int:
        return fs.PLACEMENT - self.placement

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
    """
    Remove everything collected for the score, and leave the leaderboard, so
    turning it on again later doesn't put them back on it. The workouts stay.
    """
    LeaderboardEntry.objects.filter(user=user).delete()
    BodyWeight.objects.filter(user=user).delete()
    ScoreProfile.objects.filter(user=user).delete()


# --- Reading the logs -----------------------------------------------------------------------------


def _workouts(user, today, without=None) -> list[fs.Workout]:
    """The person's logged workouts, in the shape the formula takes. `without`: a session to leave out."""
    since = today - datetime.timedelta(weeks=WEEKS_READ)
    rows = (
        SetLog.objects.filter(session__in=own_sessions(user), session__started_at__date__gte=since)
        .exclude(session=without)
        .order_by("session__started_at", "session_id", "position", "set_no")
        .values(
            "session_id", "session__started_at", "session__ended_at", "exercise_id", "exercise__name",
            "exercise__muscle_group", "exercise__gym", "exercise__owner", "reps", "weight_kg", "session__light",
        )
    )
    sessions = {}
    for r in rows:
        day, minutes, light, entries = sessions.setdefault(
            r["session_id"],
            (
                timezone.localtime(r["session__started_at"]).date(),
                (r["session__ended_at"] - r["session__started_at"]).total_seconds() / 60,
                r["session__light"],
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
        fs.Workout(day, tuple(fs.Entry(name, tuple(sets), cardio) for (name, cardio), sets in entries.items()), minutes, light)
        for day, minutes, light, entries in sessions.values()
    ]


def _weight_on(weights, day) -> BodyWeight:
    """The latest weight known on that day, or the first one ever for days before it."""
    return next((w for w in reversed(weights) if w.date <= day), weights[0])


# --- The standing -----------------------------------------------------------------------------------


def after_workout(user, session) -> tuple[Standing | None, Standing | None]:
    """Where they stand with this session and without it: what finishing it changed."""
    now = standing(user)
    return now, standing(user, without=session) if now else None


def standing(user, without=None) -> Standing | None:
    """Where this person stands today, or None if they haven't turned the score on."""
    profile = ScoreProfile.objects.filter(user=user).first()
    weights = list(BodyWeight.objects.filter(user=user))
    if profile is None or not weights:
        return None
    today = timezone.localdate()
    workouts = _workouts(user, today, without)
    age = age_on(user.date_of_birth, today) if user.date_of_birth else AGE_UNKNOWN

    def body_on(day):
        return fs.Body(age, float(_weight_on(weights, day).kg), user.gender)

    def score_on(day):
        before = float(_weight_on(weights, day - datetime.timedelta(weeks=8)).kg)
        return fs.fitscore(workouts, body_on(day), profile.days_per_week, day, before)

    # Oldest first, today last. A new member gets a point for every workout, so
    # the climb grows each time; after four weeks it's one point a week.
    trained = sorted({w.day for w in workouts if w.day <= today})
    early = bool(trained) and (today - trained[0]).days < EARLY_DAYS
    if early:
        days = [d for d in trained if d != today][-(WEEKS_SHOWN - 1):] + [today]
    else:
        days = [today - datetime.timedelta(weeks=ago) for ago in range(WEEKS_SHOWN - 1, -1, -1)]
    scores = [score_on(day) for day in days]
    now = scores[-1]
    result = Standing(profile, weights[-1], now, placement=fs.placement(workouts, today))
    result.parts = [
        {"name": name, "got": round(share * worth), "max": 100 * worth, "percent": round(share)}
        for name, share, worth in (
            ("Rhythm", now.rhythm, fs.WEIGHTS["rhythm"]),
            ("Strength", now.strength, fs.WEIGHTS["strength"]),
            ("Climb", now.climb, fs.WEIGHTS["climb"]),
        )
    ]
    if now.total is None:
        result.drawing = _ascent([]) if profile.view == ScoreProfile.View.ASCENT else _bar(None)
        return result

    # The unbroken run of scores up to today.
    path = []
    for s in reversed(scores):
        if s.total is None:
            break
        path.insert(0, s.total)
    # held_rank looks at the last 4 weekly scores; early on, every point is that recent.
    result.rank = fs.rank_for(max(path)) if early else fs.held_rank(path)
    result.change, result.has_change = path[-1] - path[0], len(path) > 1 and result.placement != 1
    result.change_weeks = 0 if early else len(path) - 1
    higher = next(((at, name) for at, name in fs.RANKS if at > _rank_start(result.rank)), None)
    if higher:
        # Just after a drop the held rank can be above the score; count from the score either way.
        result.to_next, result.next_rank = higher[0] - now.total, higher[1]
    result.step = _next_step(now, workouts, body_on(today), today)
    if profile.view == ScoreProfile.View.ASCENT:
        result.drawing = _ascent(path, result.rank, result.next_rank)
        if not result.revealed:
            # Heights without names, or the map would give the rank away early.
            for camp in (c for m in result.drawing["maps"] for c in m["camps"]):
                camp["name"] = ""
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

    # Their heaviest set the last time they did it, not counting light days if there's another.
    last = max((w for w in recent if any(e.exercise == exercise for e in w.entries)), key=lambda w: (not w.light, w.day))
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

# The Ascent is drawn twice, and CSS shows the one that fits: a phone needs a
# steep, narrow hill and a laptop a long ridge. Stretching one would distort it.
MAPS = {"phone": (358, 250, 20), "wide": (960, 300, 32)}  # width, height, left edge of the labels
TODAY_AT, TOP_AT = 0.82, 0.86  # how far across today's dot, or the top of the route, sits
GROUND = 5  # layers of hill
# The way up, for someone with no score yet: (score, rank). Unnamed points only shape the hill.
ROUTE = ((120, "Bronze"), (190, ""), (270, "Silver"), (400, ""), (520, "Gold"), (640, ""), (760, "Champion"), (880, "Unreal"))


def empty_map() -> dict:
    """The mountain for someone who hasn't turned the score on yet: the route from Bronze to Unreal."""
    return _ascent([])


def _ascent(path, rank="", next_rank="") -> dict:
    return {"maps": [_terrain(path, rank, next_rank, size) for size in MAPS]}


def _ground_at(ground, x) -> float:
    """The height of the hill at x, on the straight line between its two nearest points."""
    for (x1, y1), (x2, y2) in zip(ground, ground[1:]):
        if x1 <= x <= x2:
            return y1 + (y2 - y1) * (x - x1) / (x2 - x1)
    return ground[-1][1]


def _line(points) -> str:
    return "M" + " L".join(f"{round(x, 1)},{round(y, 1)}" for x, y in points)


def _terrain(path, rank="", next_rank="", size="phone") -> dict:
    """
    One Ascent map: weekly scores as the ground walked, ranks as camps. The
    scale runs from just under the lowest point to just over the next camp, so
    both a beginner's and a champion's climb fill the map. Without a score it
    shows the route through the ranks instead.
    """
    width, height, margin = MAPS[size]
    walked = path or [score for score, _ in ROUTE]
    starts = {name: at for at, name in fs.RANKS}
    top = max([*walked, starts.get(next_rank, 0)]) + (28 if path else 80)
    low = min(min(walked) - 25, top - 170)

    def y(score):
        return round(height - 44 - (score - low) / (top - low) * (height - 70), 1)

    last = width * (TODAY_AT if path else TOP_AT)
    step = (last - 14) / ((WEEKS_SHOWN if path else len(ROUTE)) - 1)
    xs = [last - step * i for i in range(len(walked) - 1, -1, -1)]
    trail = [(round(x, 1), y(s)) for x, s in zip(xs, walked)]
    end_x, end_y = trail[-1]
    # Beyond the trail: level ground behind the first point, and the ridge falling away after today.
    ground = [(-10, min(trail[0][1] + 12, height - 16)), *trail, (width * 0.92, end_y + 38), (width + 10, end_y + 74)]
    layers = []
    for k in range(GROUND):
        ridge = [(x, yy + 24 * k + (7 * math.sin(i * 1.7 + k) if k else 0)) for i, (x, yy) in enumerate(ground)]
        # Every other slope catches the light, like the facets of the shield logo.
        faces = [
            _line([left, right, (right[0] - 6, height + 8)]) + "Z"
            for left, right in list(zip(ridge, ridge[1:]))[::2]
        ] if k < 3 else []
        layers.append({"ridge": f"{_line(ridge)} V{height + 8} H-10Z", "faces": faces})

    # Labels sit where the ground is lower, or the hill would cover them.
    falling = len(path) > 1 and path[0] > path[-1]
    label_x = width - margin if falling else margin
    camps = []

    def fits(label, at):
        # The hill is drawn over the labels: keep only those standing clear of it.
        wide = (9 if size == "wide" else 7) * len(label)
        left = label_x - wide if falling else label_x
        return all(_ground_at(ground, left + wide * i / 6) > y(at) for i in range(7))

    if path:
        # The next camp first so it always gets its label; skip any that would touch another.
        order = sorted(fs.RANKS, key=lambda r: (r[1] != next_rank, r[1] != rank))
        for at, name in order:
            if low < at < top and all(abs(y(at) - c["y"]) >= 20 for c in camps):
                camps.append({"y": y(at), "label_y": y(at) - 6, "at": at, "name": name, "is_next": name == next_rank,
                              "label_fits": fits(f"{at} {name}", at)})
    stops = [] if path else [
        {
            "x": x, "y": yy, "name": name, "is_top": name == "Unreal",
            # Beside the dot, on the open side of the slope; the first has no room on its left.
            "label_x": round(x - 12, 1) if i else x, "label_y": round(yy - (10 if i else 18), 1),
            "anchor": "end" if i else "start",
        }
        for i, ((x, yy), (_, name)) in enumerate(zip(trail, ROUTE))
        if name and not (size == "phone" and name == "Champion")  # too tight there
    ]
    return {
        "size": size, "width": width, "height": height,
        "layers": layers,
        "trail": _line(trail) if len(trail) > 1 else "",
        "x": end_x, "y": end_y,
        "glow": round(height * 0.95),
        "camps": camps, "stops": stops,
        "label_x": label_x, "anchor": "end" if falling else "start",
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
        top, right, bottom = round(BAR_Y - height / 2, 1), x + width, round(BAR_Y + height / 2, 1)
        plates.append({
            "key": key, "name": name, "got": part["got"] if part else None,
            "x": x, "width": width, "middle": x + width / 2,
            "height": round(height, 1),
            # Two cut corners, like every card and button in the app.
            "shape": f"M{x + 9},{top} H{right} V{bottom - 9} L{right - 9},{bottom} H{x} V{top + 9}Z",
        })
        x += width + 10
    return {"plates": plates, "collar_x": x}
