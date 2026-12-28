"""
Business rules for the Today screen and logging (PRD M1-M4). Views call
these and stay thin.

How a workout travels (M3): while it's in progress it lives only on the
phone (localStorage), saved after every change. On Finish the phone sends
the whole workout here once, as JSON, and `record_session` saves it. If the
network is down the phone keeps it and retries. Each workout carries a
`client_id` made on the phone, so a retry that reaches the server twice
still saves it only once.
"""

import datetime
import uuid
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core.permissions import own_sessions
from gyms.models import GymRole
from training.models import Program, ProgramDay
from training import services as training_services
from training.services import exercises_for, plan_outline

from . import coaching
from .models import SetLog, WorkoutSession

MAX_EXERCISES = 40
MAX_SETS = 30
MAX_REPS = 1000
MAX_WEIGHT = Decimal("1000")
# M4: an unfinished session older than this is closed, keeping what was logged.
AUTO_CLOSE_AFTER = datetime.timedelta(hours=12)


class SyncError(Exception):
    """The workout sent by the phone can't be saved; the message says why."""


# --- Where the member trains --------------------------------------------------------------


def member_gym(user):
    """The gym of the person's earliest active member role, or None (a home user later)."""
    role = (
        GymRole.objects.filter(user=user, role=GymRole.Role.MEMBER, status=GymRole.Status.ACTIVE)
        .select_related("gym")
        .order_by("started_at", "pk")
        .first()
    )
    return role.gym if role else None


# --- Today screen (M1) ----------------------------------------------------------------------


def active_program(user) -> Program | None:
    return Program.objects.filter(user=user, status=Program.Status.ACTIVE).first()


def suggested_day(user, program) -> ProgramDay | None:
    """
    M1: "the one after the last one logged". The days repeat, so after the
    last day comes the first again. With nothing logged yet, the first day.
    """
    days = list(program.days.all())
    if not days:
        return None
    last = (
        own_sessions(user)
        .filter(program_day__in=days)
        .order_by("-started_at")
        .values_list("program_day", flat=True)
        .first()
    )
    ids = [d.pk for d in days]
    if last not in ids:
        return days[0]
    return days[(ids.index(last) + 1) % len(days)]


def next_day(user) -> ProgramDay | None:
    """The workout coming up, or None without a program, or for someone who left the gym."""
    program = active_program(user) if member_gym(user) else None
    return suggested_day(user, program) if program else None


# --- What the logging screen starts with (M2) ------------------------------------------------


def last_sets(user, exercise_id) -> list[dict]:
    """
    The sets of this exercise from the person's most recent session with it.
    A light day (M16) is used only if there's nothing else, or one tired
    evening would make the next workout too easy as well. Drop sets (M20) are
    left out: they belong to that day, not to the plan.
    """
    session = (
        own_sessions(user).filter(sets__exercise_id=exercise_id).order_by("light", "-started_at").first()
    )
    if session is None:
        return []
    return [
        {"reps": s.reps, "weight": _num(s.weight_kg)}
        for s in session.sets.filter(exercise_id=exercise_id, drop=False).order_by("set_no")
    ]


def prefill(user, exercise_id, sets=None, reps=None, weight=None) -> list[dict]:
    """
    M2: "Each set is pre-filled with last time's reps and weight for that
    exercise, or the target if there's no history."

    The number of sets follows the target when there is one (the trainer
    decides how many), otherwise what was done last time.
    """
    history = last_sets(user, exercise_id)
    count = sets or len(history) or 3
    rows = []
    for i in range(count):
        if history:
            # Set 4 when last time had only 3: repeat the last one.
            rows.append(dict(history[min(i, len(history) - 1)]))
        else:
            rows.append({"reps": reps or 10, "weight": _num(weight)})
    return rows


def day_plan(user, day, feel=coaching.NORMAL, coached=True) -> list[dict]:
    """
    The exercises for one program day, ready for the logging screen's JavaScript.

    `feel` is the member's answer on the start button (M16). On a tired day
    `sets` is the lighter version and `usual` the normal one, sent along so
    switching back works with no network. On a strong day the suggested weight
    is already filled in, and `before` lets Undo put last time's back. `coached` is False when a trainer
    logs for the member: they decide the weights, so nothing is suggested.
    """
    if day is None:
        return []
    items = _day_outline(day)
    plan = [
        {
            "exerciseId": item.exercise_id,
            "name": item.exercise.name,
            "bar": coaching.uses_bar(item.exercise),
            "weighted": coaching.takes_weight(item.exercise),
            "suggest": coaching.suggestion(user, item, feel) if coached else None,
            "target": {"sets": item.target_sets, "reps": item.target_reps,
                       "weight": _num(item.target_weight_kg)},
            "sets": [
                {**row, "done": False}
                for row in prefill(user, item.exercise_id, item.target_sets,
                                   item.target_reps, item.target_weight_kg)
            ],
        }
        for item in items
    ]
    if feel == coaching.TIRED:
        for block, light in zip(plan, coaching.lighten(plan)):
            block["usual"], block["sets"] = block["sets"], light
    elif feel == coaching.STRONG:
        for block in plan:
            if block["suggest"]:
                # The same state log.js saves when someone taps "Use it".
                block["suggest"].update(used=True, before=[s["weight"] for s in block["sets"]])
                for row in block["sets"]:
                    row["weight"] = block["suggest"]["weight"]
    return plan


def _day_outline(day) -> list:
    return next(d for d in plan_outline(day.program) if d.pk == day.pk).ordered_items


def warm_up(day, plan) -> str:
    """M18: the warm-up for a day built by day_plan, from its first exercise's first weight."""
    if day is None or not plan:
        return ""
    return coaching.warm_up(_day_outline(day)[0].exercise, plan[0]["sets"][0]["weight"])


def first_bar(user, day) -> dict | None:
    """
    For the start buttons: the day's first barbell lift, and what each feeling
    would load. None if there isn't one, or it has never had a weight.
    """
    for item in _day_outline(day) if day else []:
        if not coaching.uses_bar(item.exercise):
            continue
        kg = prefill(user, item.exercise_id, item.target_sets, item.target_reps, item.target_weight_kg)[0]["weight"]
        if not kg or kg < coaching.BAR_KG:
            return None
        offer = coaching.suggestion(user, item, coaching.STRONG)
        return {
            "name": item.exercise.name,
            "normal": kg,
            "strong": offer["weight"] if offer else kg,
            "tired": coaching.lighter_weight(kg, bar=True),
        }
    return None


def exercise_catalog(user, viewer=None) -> list[dict]:
    """
    Everything the member can add mid-session (M2). Sent with the page, with
    history_prefill, so adding an exercise works offline too.

    `viewer` is whoever is logging. When that's the trainer (T8), the
    member's private exercises are left out (M11: "no one else's picker").
    Any that are already on the program day still show, through day_plan.
    """
    is_self = viewer is None or viewer.pk == user.pk
    gym = member_gym(user)
    return [
        {"id": e.pk, "name": e.name, "muscle": e.get_muscle_group_display(), "bar": coaching.uses_bar(e),
         "weighted": coaching.takes_weight(e)}
        for e in exercises_for(gym, user if is_self else None).order_by("name")
    ]


def history_prefill(user) -> dict:
    """exercise id -> last time's sets, for every exercise the person has logged. Light days last and no drop sets, as in last_sets."""
    latest = {}
    for s in (
        SetLog.objects.filter(session__in=own_sessions(user), drop=False)
        .order_by("session__light", "-session__started_at", "set_no")
        .values("exercise_id", "session_id", "reps", "weight_kg")
    ):
        first_session = latest.setdefault(s["exercise_id"], {"session": s["session_id"], "sets": []})
        if first_session["session"] == s["session_id"]:
            first_session["sets"].append({"reps": s["reps"], "weight": _num(s["weight_kg"])})
    return {ex: data["sets"] for ex, data in latest.items()}


def _num(value):
    """Decimal -> number for JSON (40.0 -> 40, 42.5 -> 42.5), keeping None."""
    if value is None:
        return None
    value = Decimal(value)
    return int(value) if value == value.to_integral() else float(value)


# --- Logging a missed day (M19) ---------------------------------------------------------------

PAST_DAYS = 7  # further back, people are guessing their weights
PAST_MINUTES = (20, 30, 45, 60, 90)


def past_days() -> list[datetime.date]:
    """The days a workout can still be added to: today, then back a week."""
    today = timezone.localdate()
    return [today - datetime.timedelta(days=ago) for ago in range(PAST_DAYS + 1)]


def past_workout(date, minutes) -> dict | None:
    """
    The day and length picked on "Log a past workout", as the start and end the
    logging screen will send. None if they aren't choices we offered.

    Nobody is asked for a clock time, so an earlier day is saved at noon. Noon
    also stays on the same date in every time zone near ours.
    """
    day = next((d for d in past_days() if d.isoformat() == date), None)
    minutes = _int(minutes)
    if day is None or minutes not in PAST_MINUTES:
        return None
    length = datetime.timedelta(minutes=minutes)
    midnight = timezone.make_aware(datetime.datetime.combine(day, datetime.time()))
    if day == timezone.localdate():
        ended = timezone.now()
        started = max(ended - length, midnight)
    else:
        started = midnight + datetime.timedelta(hours=12)
        ended = started + length
    return {"label": f"{day:%A} {day.day} {day:%B}", "startedAt": started.isoformat(), "endedAt": ended.isoformat()}


# --- Saving a finished workout (M3, M4) ------------------------------------------------------


@dataclass
class SavedSession:
    session: WorkoutSession
    created: bool  # False when this was a repeat of a workout already saved


@transaction.atomic
def record_session(user, data: dict, logged_by=None) -> SavedSession:
    """
    Save one finished workout sent by the phone. Everything in it is checked
    here, because the phone can be edited by anyone holding it: the program
    day must be the person's own, every exercise one they may use, numbers in
    range. Only sets marked done are saved.
    """
    if not isinstance(data, dict):
        raise SyncError("Workout data is not in the expected format.")
    try:
        client_id = uuid.UUID(str(data.get("clientId")))
    except ValueError:
        raise SyncError("Missing workout id.")

    existing = own_sessions(user).filter(client_id=client_id).first()
    if existing:
        return SavedSession(existing, created=False)

    now = timezone.now()
    started = _when(data.get("startedAt"), "start time")
    ended = _when(data.get("endedAt"), "end time")
    # Phones' clocks can be a little off. Never in the future, never before the start.
    started = min(started, now)
    ended = max(min(ended, now), started)
    if ended - started > AUTO_CLOSE_AFTER:
        ended = started + AUTO_CLOSE_AFTER

    day = None
    if data.get("programDayId") is not None:
        # Any of the person's programs, archived too: a workout started just
        # before the trainer assigned a new program still belongs to its day.
        day = ProgramDay.objects.filter(program__user=user, pk=_int(data["programDayId"])).first()
        if day is None:
            raise SyncError("That program day isn't yours.")

    gym = member_gym(user)
    allowed = set(exercises_for(gym, user).values_list("pk", flat=True))
    exercises = data.get("exercises") or []
    if not isinstance(exercises, list) or len(exercises) > MAX_EXERCISES:
        raise SyncError("Too many exercises in one workout.")

    rows = []
    for position, block in enumerate(exercises, start=1):
        exercise_id = _int(block.get("exerciseId") if isinstance(block, dict) else None)
        if exercise_id not in allowed:
            raise SyncError("An exercise in this workout isn't available to you.")
        sets = block.get("sets") or []
        if not isinstance(sets, list) or len(sets) > MAX_SETS:
            raise SyncError("Too many sets for one exercise.")
        set_no = 0
        for s in sets:
            if not isinstance(s, dict) or not s.get("done"):
                continue  # only sets the member marked done are logged
            set_no += 1
            rows.append(
                SetLog(
                    exercise_id=exercise_id,
                    position=position,
                    set_no=set_no,
                    reps=_reps(s.get("reps")),
                    weight_kg=_weight(s.get("weight")),
                    # If the set it followed wasn't ticked, it's an ordinary first set.
                    drop=s.get("drop") is True and set_no > 1,
                )
            )

    session = WorkoutSession.objects.create(
        user=user,
        program_day=day,
        gym=gym,
        title=(day.name if day else "Workout"),
        started_at=started,
        ended_at=ended,
        logged_by=logged_by or user,
        auto_closed=bool(data.get("autoClosed")),
        # Only the member can say they're tired, never someone logging for them.
        light=data.get("light") is True and logged_by in (None, user),
        # Only a label. The dates aren't limited to a week here: a phone may have
        # been offline for longer, and refusing would strand a real workout on it.
        added_later=data.get("addedLater") is True and logged_by in (None, user),
        client_id=client_id,
    )
    for row in rows:
        row.session = session
    SetLog.objects.bulk_create(rows)
    return SavedSession(session, created=True)


def _when(value, label):
    parsed = parse_datetime(str(value)) if value else None
    if parsed is None:
        raise SyncError(f"Missing or unreadable {label}.")
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, datetime.timezone.utc)
    return parsed


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _reps(value):
    reps = _int(value)
    if reps is None or not 0 <= reps <= MAX_REPS:
        raise SyncError("Reps must be a whole number from 0 to 1000.")
    return reps


def _weight(value):
    if value in (None, ""):
        return None
    try:
        weight = Decimal(str(value)).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise SyncError("Weight must be a number.")
    if not Decimal("0") <= weight <= MAX_WEIGHT:
        raise SyncError("Weight must be between 0 and 1000 kg.")
    return weight


# --- Save a workout as a plan day (M9) ----------------------------------------------------------


def _targets(sets) -> tuple:
    """
    Targets from one exercise's logged sets: how many sets, the most common
    reps, and the heaviest weight lifted *at those reps*. The heaviest weight
    overall could come from a hard triple, and 3 × 10 at that weight would be
    a target nobody lifted. On a tie, the reps of the heavier set win.
    """
    counts = Counter(s.reps for s in sets)
    reps = max(counts, key=lambda r: (counts[r], max(s.weight_kg or 0 for s in sets if s.reps == r)))
    weights = [s.weight_kg for s in sets if s.reps == reps and s.weight_kg is not None]
    # Logging allows more than targets do (TargetBase validators).
    return min(len(sets), 20), min(reps, 100), max(weights, default=None)


def _day_items(session) -> list:
    """(exercise, sets, reps, weight) in the order done, for exercises the member can still use."""
    usable = set(exercises_for(member_gym(session.user), session.user).values_list("pk", flat=True))
    by_exercise = {}
    for s in session.sets.select_related("exercise").order_by("position", "set_no"):
        # 0 reps is a failed attempt, not a target.
        # A drop set is an extra on the day (M20), so it doesn't raise the target either.
        if s.reps and not s.drop and s.exercise_id in usable:
            by_exercise.setdefault(s.exercise, []).append(s)
    return [(exercise, *_targets(sets)) for exercise, sets in by_exercise.items()]


def plan_day_offer(session) -> dict | None:
    """
    What the summary needs to offer "Save as a plan day", or None when
    there's nothing to offer: nothing was logged, or the workout already
    followed a day of the active program.
    """
    if member_gym(session.user) is None:
        return None
    active = active_program(session.user)
    if active and session.program_day_id and session.program_day.program_id == active.pk:
        return None
    items = _day_items(session)
    if not items:
        return None
    own = training_services.latest_own_plan(session.user)
    name = training_services.suggest_day_name({exercise.muscle_group for exercise, *_ in items})
    return {
        "name": training_services.free_day_name(own, name),
        "count": len(items),
        "own": own,
        # A trainer's program that saving would archive: the page asks first (M12).
        "replaces": active if active and not active.is_member_made else None,
    }


@transaction.atomic
def save_as_plan_day(session, name, replacing=None) -> ProgramDay | None:
    """
    M9: add this workout to the member's own plan as a day. Returns None if
    it's already there (a second tap). Raises training_services.WouldReplace
    if a trainer's program is active and the member wasn't asked about it.
    """
    # Lock the workout so two quick taps can't add the day twice.
    session = own_sessions(session.user).select_for_update().get(pk=session.pk)
    if plan_day_offer(session) is None:
        return None
    active = active_program(session.user)
    if active and not active.is_member_made:
        training_services.check_replacing(session.user, replacing)
    plan = training_services.own_plan_for_new_day(session.user, member_gym(session.user))
    day = training_services.add_day(plan, training_services.free_day_name(plan, name))
    for exercise, sets, reps, weight in _day_items(session):
        training_services.add_item(day, exercise, sets, reps, weight)
    # This workout was the first time through that day, so Today suggests the
    # one after it next, and the summary stops offering to save it.
    session.program_day = day
    session.save(update_fields=["program_day"])
    return day


# --- Summary and personal bests (M4) -----------------------------------------------------------


def _set_rank(weight, reps):
    """
    How one set compares with another: heavier wins; at the same weight, more
    reps wins. Bodyweight sets (no weight) count as 0 kg, so for them it's reps.
    """
    return (weight or Decimal("0"), reps)


@dataclass
class ExerciseSummary:
    name: str
    sets: list
    best: SetLog
    is_new_best: bool
    previous_best: SetLog | None


def summary(session: WorkoutSession) -> list[ExerciseSummary]:
    """
    The session grouped by exercise, with any new personal best.

    A new best needs an earlier session to beat: the first time someone logs
    an exercise isn't called a personal best, or every first workout would be
    nothing but "new bests".
    """
    sets = list(session.sets.select_related("exercise"))
    earlier = SetLog.objects.filter(
        session__user=session.user,
        session__started_at__lt=session.started_at,
        exercise__in={s.exercise_id for s in sets},
    )
    previous = {}
    for s in earlier:
        current = previous.get(s.exercise_id)
        if current is None or _set_rank(s.weight_kg, s.reps) > _set_rank(current.weight_kg, current.reps):
            previous[s.exercise_id] = s

    grouped = {}
    for s in sets:
        grouped.setdefault(s.position, []).append(s)
    result = []
    for position in sorted(grouped):
        block = grouped[position]
        best = max(block, key=lambda s: _set_rank(s.weight_kg, s.reps))
        before = previous.get(best.exercise_id)
        result.append(
            ExerciseSummary(
                name=best.exercise.name,
                sets=block,
                best=best,
                is_new_best=before is not None
                and _set_rank(best.weight_kg, best.reps) > _set_rank(before.weight_kg, before.reps),
                previous_best=before,
            )
        )
    return result


# --- History, progress and best sets (M5, M6, T5, T6) ------------------------------------------


def _week_start(day: datetime.date) -> datetime.date:
    """Weeks start on Monday, in the gym's time zone (settings.TIME_ZONE)."""
    return day - datetime.timedelta(days=day.weekday())


def weekly_counts(sessions, weeks: int = 5) -> list[dict]:
    """
    M6: sessions this week and in each of the 4 weeks before it, newest
    first. A week with no sessions is just 0: nothing here marks it as missed
    (PRD: "a rest day is never shown as a miss"), and there are no streaks.
    """
    this_week = _week_start(timezone.localdate())
    starts = [this_week - datetime.timedelta(weeks=i) for i in range(weeks)]
    tally = dict.fromkeys(starts, 0)
    since = timezone.make_aware(datetime.datetime.combine(starts[-1], datetime.time.min))
    for started in sessions.filter(started_at__gte=since).values_list("started_at", flat=True):
        week = _week_start(timezone.localtime(started).date())
        if week in tally:
            tally[week] += 1
    top = max(tally.values()) or 1
    return [
        {"start": s, "count": tally[s], "is_current": s == this_week, "height": round(100 * tally[s] / top)}
        for s in starts
    ]


@dataclass
class ExerciseProgress:
    exercise_id: int
    name: str
    best: SetLog  # best set ever
    first_best: SetLog  # best set in the first session with this exercise
    session_count: int
    last_done: datetime.date
    chart: dict | None  # SVG points for the chart, or None with fewer than 2 sessions

    @property
    def vs_first(self) -> str:
        """M6: "vs your first session", in plain words."""
        if self.session_count < 2:
            return "Your first session with this one."
        best, first = self.best, self.first_best
        if best.weight_kg is not None and first.weight_kg is not None and best.weight_kg != first.weight_kg:
            gain = best.weight_kg - first.weight_kg
            return f"+{_plain(gain)} kg vs your first session ({_plain(first.weight_kg)} kg)"
        if best.reps != first.reps:
            return f"+{best.reps - first.reps} reps vs your first session ({first.reps})"
        return "Same as your first session."


def _plain(number: Decimal) -> str:
    return f"{Decimal(number).normalize():f}"


CHART_W, CHART_H, CHART_PAD = 300, 80, 6
CHART_MAX_POINTS = 20


def _chart(values: list[float]) -> dict | None:
    """
    Turn a list of numbers into SVG coordinates for a small line chart,
    drawn by the template with no JavaScript or chart library. The y axis
    spans the lowest to highest value, so small gains are visible.
    """
    if len(values) < 2:
        return None
    values = values[-CHART_MAX_POINTS:]
    low, high = min(values), max(values)
    span = (high - low) or 1
    step = (CHART_W - 2 * CHART_PAD) / (len(values) - 1)
    points = []
    for i, v in enumerate(values):
        x = CHART_PAD + i * step
        # All equal: draw a flat line through the middle.
        y = CHART_H / 2 if high == low else CHART_H - CHART_PAD - (v - low) / span * (CHART_H - 2 * CHART_PAD)
        points.append((round(x, 1), round(y, 1)))
    return {
        "width": CHART_W,
        "height": CHART_H,
        "polyline": " ".join(f"{x},{y}" for x, y in points),
        "points": points,
        "low": low,
        "high": high,
        "count": len(values),
    }


def progress(sessions) -> list[ExerciseProgress]:
    """
    M6 and T6: for every exercise in these sessions, the best set ever, the
    best set of the first session, and a chart of the best set per session.

    "Best" is the heaviest set, then the most reps (as for personal bests).
    The chart follows the weight, or the reps for an exercise only ever done
    with bodyweight. Most recently done exercises come first.
    """
    sets = (
        SetLog.objects.filter(session__in=sessions)
        .select_related("exercise", "session")
        .order_by("session__started_at", "session_id", "position", "set_no")
    )
    per_session: dict[int, dict[int, SetLog]] = {}  # exercise -> session -> best set, in time order
    for s in sets:
        bests = per_session.setdefault(s.exercise_id, {})
        current = bests.get(s.session_id)
        if current is None or _set_rank(s.weight_kg, s.reps) > _set_rank(current.weight_kg, current.reps):
            bests[s.session_id] = s

    result = []
    for exercise_id, bests in per_session.items():
        ordered = list(bests.values())  # dicts keep insertion order: oldest session first
        weighted = any(s.weight_kg is not None for s in ordered)
        values = [float(s.weight_kg or 0) if weighted else s.reps for s in ordered]
        result.append(
            ExerciseProgress(
                exercise_id=exercise_id,
                name=ordered[0].exercise.name,
                best=max(ordered, key=lambda s: _set_rank(s.weight_kg, s.reps)),
                first_best=ordered[0],
                session_count=len(ordered),
                last_done=timezone.localtime(ordered[-1].session.started_at).date(),
                chart=_chart(values),
            )
        )
    result.sort(key=lambda p: p.last_done, reverse=True)
    return result


def renumber_sets(session: WorkoutSession):
    """
    After sets are deleted while editing, keep set numbers 1, 2, 3… per
    exercise. A drop set left in first place has nothing to drop from, so it
    becomes an ordinary set.
    """
    counters: dict[int, int] = {}
    for s in session.sets.order_by("position", "set_no", "pk"):
        number = counters[s.position] = counters.get(s.position, 0) + 1
        drop = s.drop and number > 1
        if (s.set_no, s.drop) != (number, drop):
            s.set_no, s.drop = number, drop
            s.save(update_fields=["set_no", "drop"])


def add_set(session: WorkoutSession, position, drop=False) -> SetLog | None:
    """
    M5: a set forgotten before Finish. Starts as a copy of that exercise's last
    ordinary set (or, for a drop set, a lighter copy of its last set), to be
    corrected on the same page. None if the exercise has no sets left or is full.
    """
    sets = list(session.sets.filter(position=position).select_related("exercise").order_by("set_no")) if position else []
    if not sets or len(sets) >= MAX_SETS:
        return None
    last = sets[-1] if drop else next((s for s in reversed(sets) if not s.drop), sets[-1])
    weight = last.weight_kg
    if drop:
        weight = coaching.drop_weight(_num(weight), coaching.uses_bar(last.exercise))
    return SetLog.objects.create(
        session=session, exercise=last.exercise, position=last.position, set_no=sets[-1].set_no + 1,
        reps=last.reps, weight_kg=weight, drop=drop,
    )


# --- Trainer: client list and comments (T5, T7) ------------------------------------------------


CLIENT_WEEKS = 5


@dataclass
class ClientRow:
    user: object
    last_workout: datetime.date | None
    # Workouts in each of the last 5 blocks of 7 days, oldest first; the last one ends today.
    # None is a block from before they started, which isn't the same as a week without training.
    weeks: list[int | None]
    program_name: str = ""

    @property
    def days_since(self) -> int | None:
        if self.last_workout is None:
            return None
        return (timezone.localdate() - self.last_workout).days

    @property
    def last_7_days(self) -> int:
        return self.weeks[-1] or 0

    @property
    def usual(self) -> float:
        """Workouts a week before the last two weeks, or 0 with less than two such weeks to go by."""
        before = [n for n in self.weeks[:-2] if n is not None]
        return sum(before) / len(before) if len(before) >= 2 else 0

    @property
    def is_new(self) -> bool:
        """Started within the last 14 days: too early to see a pattern."""
        return self.weeks[-3] is None

    @property
    def needs_check_in(self) -> bool:
        """T5: nothing in the last two weeks, or less than half of what they usually did."""
        if self.is_new:
            return False
        recent = sum(self.weeks[-2:]) / 2
        return recent == 0 or (self.usual >= 1 and recent < self.usual / 2)

    @property
    def was(self) -> int:
        """For "Was about 3 a week": only when they've slowed down, and from a real habit."""
        return max(1, round(self.usual)) if self.needs_check_in and self.usual >= 1 else 0


def client_rows(trainer, gym) -> list[ClientRow]:
    """
    T5: the trainer's clients, longest since their last workout first (never
    logged at the very top), each with their last workout date and how many
    they did in each of the last 5 weeks. Clients come from clients_of, so
    only live assignments show.

    The weeks are 7-day blocks ending today, not Monday to Sunday: otherwise
    everyone would look like they'd stopped on a Monday morning.
    """
    from django.db.models import Max, Min

    from core.permissions import clients_of

    today = timezone.localdate()
    oldest = today - datetime.timedelta(days=7 * CLIENT_WEEKS - 1)
    since = timezone.make_aware(datetime.datetime.combine(oldest, datetime.time.min))
    people = clients_of(trainer, gym).annotate(
        first=Min("workout_sessions__started_at"), last=Max("workout_sessions__started_at")
    )
    joined = {}
    for user, started, created in GymRole.objects.filter(
        gym=gym, user__in=people, role=GymRole.Role.MEMBER, status=GymRole.Status.ACTIVE
    ).values_list("user", "started_at", "created_at"):
        joined[user] = timezone.localtime(started or created).date()
    tally: dict[int, Counter] = {}  # user -> how many blocks ago -> workouts
    for user, started in WorkoutSession.objects.filter(user__in=people, started_at__gte=since).values_list(
        "user", "started_at"
    ):
        ago = (today - timezone.localtime(started).date()).days // 7
        tally.setdefault(user, Counter())[ago] += 1
    programs = dict(
        Program.objects.filter(user__in=people, status=Program.Status.ACTIVE).values_list("user", "name")
    )

    rows = []
    for p in people:
        # Someone can have trained before joining this gym (a past workout, or another gym).
        begins = min([d for d in (joined.get(p.pk), p.first and timezone.localtime(p.first).date()) if d], default=today)
        blocks = (today - begins).days // 7  # the block they started in, counted back from today
        rows.append(
            ClientRow(
                user=p,
                last_workout=timezone.localtime(p.last).date() if p.last else None,
                weeks=[tally.get(p.pk, {}).get(ago, 0) if ago <= blocks else None
                       for ago in range(CLIENT_WEEKS - 1, -1, -1)],
                program_name=programs.get(p.pk, ""),
            )
        )
    # Never logged first, then the oldest last workout; ties by name.
    rows.sort(key=lambda r: (r.last_workout is not None, r.last_workout or datetime.date.min, r.user.name))
    return rows


def client_groups(rows) -> list[tuple[str, list[ClientRow]]]:
    """T5: who to check in with comes first. Each group keeps the order of `rows`; empty ones are left out."""
    groups = [
        ("Check in with", [r for r in rows if r.needs_check_in]),
        ("On track", [r for r in rows if not r.needs_check_in and not r.is_new]),
        ("Just started", [r for r in rows if r.is_new]),
    ]
    return [(title, members) for title, members in groups if members]


def save_comment(session: WorkoutSession, trainer, text: str):
    """
    T7: add, change or (with empty text) remove this trainer's comment.
    Only the member's trainer, while assigned, may comment.
    """
    from core.permissions import is_assigned_trainer

    from .models import SessionComment

    if not is_assigned_trainer(trainer, session.user):
        raise PermissionError("Only the member's current trainer can comment.")
    text = " ".join(text.split())[: SessionComment.MAX_LENGTH]
    if not text:
        SessionComment.objects.filter(session=session, author=trainer).delete()
        return None
    comment, _ = SessionComment.objects.update_or_create(
        session=session, author=trainer, defaults={"text": text, "author_name": trainer.name}
    )
    return comment


def save_reaction(session: WorkoutSession, trainer, kind: str):
    """
    T10: set, change or (with an empty kind) remove this trainer's reaction.
    Only the member's trainer, while assigned, may react.
    """
    from core.permissions import is_assigned_trainer

    from .models import SessionReaction

    if not is_assigned_trainer(trainer, session.user):
        raise PermissionError("Only the member's current trainer can react.")
    if not kind:
        SessionReaction.objects.filter(session=session, author=trainer).delete()
        return None
    reaction, _ = SessionReaction.objects.update_or_create(
        session=session, author=trainer,
        defaults={"kind": kind, "author_name": trainer.name, "created_at": timezone.now()},
    )
    return reaction


def fresh_reaction(user):
    """
    T10: the newest trainer reaction since the person last saved a workout, for
    their home, or None. Logging the next workout clears it from home; it stays
    on its own workout. "Last saved", not "latest day": it may be a missed day (M19).
    """
    from .models import SessionReaction

    last = own_sessions(user).order_by("-created_at").first()
    if last is None:
        return None
    return (
        SessionReaction.objects.filter(session__in=own_sessions(user), created_at__gt=last.created_at)
        .select_related("session", "author")
        .order_by("-created_at")
        .first()
    )
