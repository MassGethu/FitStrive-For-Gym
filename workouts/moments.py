"""
The words at the start and the end: the greeting on a member's home (M15) and
the message after Finish (M18). Everything said is true and comes from the
person's own logs, and nothing mentions a day they missed.

Called with the logged-in member only, never for a trainer or owner page.
"""

import datetime
from dataclasses import dataclass

from django.utils import timezone

from core.permissions import own_sessions

from . import services
from .coaching import BREAK, _tidy, uses_bar

BEST_IS_NEWS_FOR = datetime.timedelta(days=7)


@dataclass
class Greeting:
    title: str
    line: str
    light: str  # the colour behind it: "morning", "evening" or "new"


def _part_of_day(hour) -> str:
    if 4 <= hour < 12:
        return "Morning"
    return "Afternoon" if 12 <= hour < 17 else "Evening"


def _when(day, today) -> str:
    ago = (today - day).days
    return "today" if ago == 0 else "yesterday" if ago == 1 else f"on {day:%A}"


def _lift(s) -> str:
    return f"{s.reps} × {_tidy(float(s.weight_kg))} kg" if s.weight_kg else f"{s.reps} reps"


def greeting(user, day, now=None) -> Greeting:
    """`day` is the suggested next program day, or None."""
    now = timezone.localtime(now)
    name, part = user.get_short_name(), _part_of_day(now.hour)
    light = "evening" if part == "Evening" else "morning"
    up_next = f"{day.name} is up next." if day else "Ready when you are."
    last = own_sessions(user).order_by("-started_at").first()

    if last is None:
        if day is None:
            line = "Make a plan, or log your first workout and save it as one."
        elif day.program.is_member_made:
            line = f"Your plan is ready. It starts with {day.name}."
        else:
            line = f"Your trainer has set up your first workout. It starts with {day.name}."
        return Greeting(f"Welcome, {name}", line, "new")

    last_day = timezone.localtime(last.started_at).date()
    if last_day == now.date():
        return Greeting(f"Nice work today, {name}", f"{last.title} is done." + (f" Next time: {day.name}." if day else ""), light)
    if now - last.started_at >= BREAK:
        return Greeting(
            f"Good to see you, {name}",
            "Let's start easy." + (f" {day.name} is ready when you are." if day else ""),
            light,
        )
    if now - last.started_at < BEST_IS_NEWS_FOR:
        best = next((b for b in services.summary(last) if b.is_new_best), None)
        if best:
            return Greeting(
                f"{part}, {name}",
                f"{best.name}, {_lift(best.best)} {_when(last_day, now.date())}: your best yet. {up_next}",
                light,
            )
    return Greeting(f"{part}, {name}", up_next, light)


@dataclass
class Ending:
    title: str
    line: str
    kind: str  # "heavier", "light" or "done": how the bar moves
    bar_kg: float | None = None  # the plates to draw, if there was a barbell lift


def _tops(sets) -> dict:
    """exercise id -> (exercise, heaviest weight), in the order done."""
    tops = {}
    for s in sets:
        if s.weight_kg:
            kg = float(s.weight_kg)
            if s.exercise_id not in tops or kg > tops[s.exercise_id][1]:
                tops[s.exercise_id] = (s.exercise, kg)
    return tops


def _went_heavier(session, tops):
    """The first exercise with more weight than last time, as (exercise, now, before)."""
    for pk, (exercise, kg) in tops.items():
        before = (
            own_sessions(session.user)
            .filter(sets__exercise=pk, started_at__lt=session.started_at, light=False)
            .order_by("-started_at")
            .first()
        )
        if before:
            _, was = _tops(before.sets.filter(exercise=pk).select_related("exercise")).get(pk, (None, 0))
            if was and kg > was:
                return exercise, kg, was
    return None


def ending(session) -> Ending | None:
    """What to say after Finish. None when there's nothing to celebrate (no sets, or closed by itself)."""
    sets = list(session.sets.select_related("exercise").order_by("position", "set_no"))
    if not sets or session.auto_closed:
        return None
    count = f"{len(sets)} set" + ("" if len(sets) == 1 else "s")
    tops = _tops(sets)
    bar = next((kg for exercise, kg in tops.values() if uses_bar(exercise) and kg >= 20), None)

    if session.light:
        return Ending("You showed up", f"Tired, and you still did {count}. Rest well.", "light", bar)
    heavier = _went_heavier(session, tops)
    if heavier:
        exercise, kg, was = heavier
        return Ending(
            "You went heavier",
            f"{exercise.name} at {_tidy(kg)} kg, up from {_tidy(was)} kg. {count} done.",
            "heavier",
            kg if uses_bar(exercise) and kg >= 20 else bar,
        )
    program = services.active_program(session.user)
    day = services.suggested_day(session.user, program) if program else None
    return Ending(
        f"Nice work, {session.user.get_short_name()}", f"{count} done." + (f" {day.name} is next." if day else ""), "done", bar
    )


@dataclass
class Best:
    """The personal best shown large: `value` climbs from `was`, `step` at a time."""

    name: str
    value: float
    was: float
    step: float
    unit: str
    up: str  # "2.5 kg more", or "" when there's no weight to compare with
    others: list  # the session's other new bests, shown as a list


def best(blocks) -> Best | None:
    """
    The new best to make a moment of, from services.summary(). More weight
    beats more reps, because that's the one people come for; otherwise it's
    the first one they did.
    """
    new = [b for b in blocks if b.is_new_best]
    if not new:
        return None

    def heavier(b):
        return (b.best.weight_kg or 0) > (b.previous_best.weight_kg or 0)

    top = next((b for b in new if heavier(b)), new[0])
    others = [b for b in new if b is not top]
    now, before = top.best, top.previous_best
    if heavier(top):
        value, was = _tidy(float(now.weight_kg)), _tidy(float(before.weight_kg or 0))
        up = f"{_tidy(float(now.weight_kg - before.weight_kg))} kg more" if was else ""
        # From bodyweight to a weight: nothing to climb from, so it just appears.
        return Best(top.name, value, was or value, 0.5, f"kg × {now.reps}", up, others)
    more = now.reps - before.reps
    unit = f"reps at {_tidy(float(now.weight_kg))} kg" if now.weight_kg else "reps"
    return Best(top.name, now.reps, before.reps, 1, unit, f"{more} more rep" + ("" if more == 1 else "s"), others)
