"""
What a workout starts with, given how the member feels (PRD M16-M18): weight
suggestions, the lighter version for a tired day, the warm-up line, and which
exercises get a drawing of the bar.

Fixed rules on the member's own logs, no AI. workouts/services.py calls these
while it builds the logging screen; nothing here saves anything.
"""

import datetime
import math

from django.utils import timezone

from core.permissions import own_sessions
from training.models import Exercise

from .fitscore import MIN_SETS

STRONG, NORMAL, TIRED = "strong", "normal", "tired"
FEELINGS = (STRONG, NORMAL, TIRED)

STEP_KG = 2.5  # the smallest jump most gyms' plates and dumbbells allow
MIN_KG = 12.5  # below this one step is more than a fifth heavier: too big a jump
BREAK = datetime.timedelta(days=14)  # after this long away, start easy instead
LIGHTER = 0.9
DROP = 0.8
BAR_KG = 20
# Seeded as "barbell", but not lifted on a 20 kg straight bar.
OTHER_BARS = {"EZ-bar curl", "Skull crusher", "T-bar row"}


def feeling(value) -> str:
    """The feeling from the address. Anything unknown means a normal day."""
    return value if value in FEELINGS else NORMAL


def takes_weight(exercise) -> bool:
    """Whether a set of it means little without the kg, so the logging screen asks for them."""
    no_kg = {Exercise.Equipment.BODYWEIGHT, Exercise.Equipment.BAND, Exercise.Equipment.OTHER}
    return exercise.equipment not in no_kg and exercise.muscle_group != Exercise.Muscle.CARDIO


def uses_bar(exercise) -> bool:
    return exercise.equipment == Exercise.Equipment.BARBELL and exercise.name not in OTHER_BARS


def _tidy(kg):
    """40.0 -> 40, for JSON and for words."""
    return int(kg) if kg == int(kg) else kg


def _round_down(kg) -> float:
    return math.floor(kg / STEP_KG) * STEP_KG


# --- "Try 42.5 kg today" (M17) -----------------------------------------------------------------


def _hit_everything(sets, kg, item) -> bool:
    """Every target set done at this weight, for every target rep."""
    good = [s for s in sets if s.weight_kg is not None and float(s.weight_kg) >= kg and s.reps >= item.target_reps]
    return len(good) >= item.target_sets


def suggestion(user, item, feel) -> dict | None:
    """
    A heavier weight worth offering for one planned exercise, or None.

    Strong needs one workout with every rep done, Normal two in a row at the
    same weight. If the trainer set a weight, only that weight is ever
    offered: they may be holding someone back on purpose.
    """
    if feel == TIRED or item.exercise.muscle_group == Exercise.Muscle.CARDIO:
        return None
    # Light days say nothing about what someone can lift.
    recent = list(
        own_sessions(user)
        .filter(sets__exercise=item.exercise_id, light=False)
        .distinct()
        .order_by("-started_at")[:2]
    )
    if not recent or timezone.now() - recent[0].started_at >= BREAK:
        return None
    # Nor do drop sets, which are lighter on purpose.
    logged = [list(s.sets.filter(exercise=item.exercise_id, drop=False)) for s in recent]
    tops = [max((float(s.weight_kg) for s in sets if s.weight_kg is not None), default=0) for sets in logged]
    kg = tops[0]
    if not kg:
        return None

    goal = item.target_weight_kg
    if goal is not None and not item.day.program.is_member_made:
        if float(goal) > kg:
            return {"weight": _tidy(float(goal)), "why": "Your trainer set this weight"}
        return None

    needed = 1 if feel == STRONG else 2
    if kg < MIN_KG or len(recent) < needed:
        return None
    if not all(top == kg and _hit_everything(sets, kg, item) for top, sets in list(zip(tops, logged))[:needed]):
        return None
    twice = " twice in a row" if needed == 2 else ""
    return {"weight": _tidy(kg + STEP_KG), "why": f"You did every rep at {_tidy(kg)} kg{twice}"}


# --- A tired day (M16) -----------------------------------------------------------------------------


def lighter_weight(kg, bar=False):
    """About 10% less, rounded down to real plates. An empty bar can't get lighter."""
    if kg is None or kg < MIN_KG:
        return kg
    less = _round_down(kg * LIGHTER)
    if bar and kg >= BAR_KG:
        less = max(less, BAR_KG)
    return _tidy(less)


def lighten(plan) -> list:
    """
    The lighter version of a whole day: less weight, and one set fewer per
    exercise (never fewer than two). The sets are only cut when at least
    MIN_SETS are left, because the FitScore doesn't count a visit with fewer:
    being tired must not cost someone the visit.
    """
    fewer = [max(len(block["sets"]) - 1, min(len(block["sets"]), 2)) for block in plan]
    if sum(fewer) < MIN_SETS:
        fewer = [len(block["sets"]) for block in plan]
    return [
        [{**s, "weight": lighter_weight(s["weight"], block["bar"])} for s in block["sets"][:count]]
        for block, count in zip(plan, fewer)
    ]


# --- Drop sets (M20) ----------------------------------------------------------------------------------


def drop_weight(kg, bar=False):
    """
    About 20% less, rounded down to real plates. Only a starting point: the
    member can type another. log.js has the same rule, because it works offline.
    """
    if not kg:
        return kg
    less = _round_down(kg * DROP) or kg  # 2.5 kg has nowhere lighter to go
    if bar and kg >= BAR_KG:
        less = max(less, BAR_KG)
    return _tidy(less)


# --- Warm-up (M18) -----------------------------------------------------------------------------------


def warm_up(exercise, kg) -> str:
    """One line for the first exercise of the day. Warm-ups are advice, never logged."""
    if exercise.muscle_group == Exercise.Muscle.CARDIO:
        return "Take the first 5 minutes easy."
    easy = "5 minutes easy, then "
    if uses_bar(exercise) and kg and kg > BAR_KG:
        steps = [(BAR_KG, 10)]
        if kg >= 80:  # a long way from the empty bar: one more step on the way up
            steps.append((_round_down(kg / 2), 5))
        steps.append((_round_down(kg * 0.75), 3 if kg >= 80 else 5))
        steps = [s for i, s in enumerate(steps) if i == 0 or s[0] > steps[i - 1][0]]
        return easy + f"{exercise.name}: " + ", ".join(
            f"{_tidy(w)}\u00a0kg\u00a0×\u00a0{reps}" for w, reps in steps  # \u00a0: never split across lines
        )
    if kg:
        return easy + f"one light set of {exercise.name}."
    return easy + f"a few slow reps of {exercise.name}."
