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
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core.permissions import own_sessions
from gyms.models import GymRole
from training.models import Program, ProgramDay
from training.services import exercises_for, plan_outline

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


# --- What the logging screen starts with (M2) ------------------------------------------------


def last_sets(user, exercise_id) -> list[dict]:
    """The sets of this exercise from the person's most recent session with it."""
    session = (
        own_sessions(user).filter(sets__exercise_id=exercise_id).order_by("-started_at").first()
    )
    if session is None:
        return []
    return [
        {"reps": s.reps, "weight": _num(s.weight_kg)}
        for s in session.sets.filter(exercise_id=exercise_id).order_by("set_no")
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


def day_plan(user, day) -> list[dict]:
    """The exercises for one program day, ready for the logging screen's JavaScript."""
    if day is None:
        return []
    outline = {d.pk: d for d in plan_outline(day.program)}
    return [
        {
            "exerciseId": item.exercise_id,
            "name": item.exercise.name,
            "target": {"sets": item.target_sets, "reps": item.target_reps,
                       "weight": _num(item.target_weight_kg)},
            "sets": [
                {**row, "done": False}
                for row in prefill(user, item.exercise_id, item.target_sets,
                                   item.target_reps, item.target_weight_kg)
            ],
        }
        for item in outline[day.pk].ordered_items
    ]


def exercise_catalog(user) -> list[dict]:
    """
    Everything the member can add mid-session (M2). Sent with the page, with
    history_prefill, so adding an exercise works offline too.
    """
    gym = member_gym(user)
    return [
        {"id": e.pk, "name": e.name, "muscle": e.get_muscle_group_display()}
        for e in exercises_for(gym).order_by("name")
    ]


def history_prefill(user) -> dict:
    """exercise id -> last time's sets, for every exercise the person has logged."""
    latest = {}
    for s in (
        SetLog.objects.filter(session__in=own_sessions(user))
        .order_by("-session__started_at", "set_no")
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
    allowed = set(exercises_for(gym).values_list("pk", flat=True))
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
