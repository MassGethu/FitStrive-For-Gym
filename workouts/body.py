"""
"Muscles trained" on Progress (PRD M23): a front and back body that lights up
with the sets logged in the last 7 days.

Seven rolling days, not Monday to Sunday: on a Monday morning a calendar week
would show an empty body to someone who trained on Saturday.

Each exercise has one main muscle (Exercise.muscle_group), so a bench press
counts for the chest and not for the triceps. Full-body and cardio exercises
belong to no single muscle: they're listed in words under the body instead.
"""

import datetime
from collections import Counter

from django.utils import timezone

from training.models import Exercise

from .models import SetLog

DAYS = 7
_M = Exercise.Muscle
ELSEWHERE = (_M.FULL_BODY, _M.CARDIO)
MUSCLES = [m for m in _M if m not in ELSEWHERE]

# --- The drawing -----------------------------------------------------------------------------
# Polygons for the left half of each side, on a 120 x 270 grid with the middle at x=60. The
# template (_muscles.html) draws them again mirrored. "" is a part that never lights up.
HEAD = "55,5 65,5 71,10 73,19 71,31 65,40 55,40 49,31 47,19 49,10"
_ARM = ["19,107 28,111 27,122 20,142 14,142 14,122", "13,145 20,145 20,154 16,160 11,156"]
_KNEE = "36,200 51,200 50,207 37,207"
_FOOT = "40,256 47,256 48,264 34,266 34,262"
FRONT = [
    ("", ["59,42 53,42 52,48 41,53 59,56", *_ARM, "37,130 46,139 59,144 59,151 48,146 35,139", _KNEE,
          "37,210 50,210 52,224 47,253 41,253 35,226", _FOOT]),
    (_M.SHOULDERS, ["38,55 29,57 22,65 20,79 25,84 33,74 37,63"]),
    (_M.CHEST, ["59,58 41,56 39,64 35,76 43,86 54,87 59,84"]),
    (_M.BICEPS, ["25,87 34,76 36,86 34,100 28,108 20,104 20,92"]),
    (_M.CORE, ["59,89 46,90 46,99 59,99", "59,102 46,102 46,111 59,111", "59,114 46,114 48,129 59,141",
               "43,89 37,81 38,98 41,112 38,126 45,135 43,113"]),
    (_M.QUADS, ["35,142 46,148 45,180 41,197 36,197 31,172 32,152", "49,150 58,154 57,172 51,197 44,197 48,180"]),
]
BACK = [
    ("", [*_ARM, _KNEE, "40,240 48,240 47,253 41,253", _FOOT]),
    (_M.SHOULDERS, ["37,56 28,58 22,66 20,79 26,84 34,74 43,64"]),
    (_M.BACK, ["59,42 53,42 52,49 41,54 49,65 59,83", "47,67 36,77 36,88 41,107 51,118 59,121 59,87",
               "59,124 51,121 42,112 41,125 59,136"]),
    (_M.TRICEPS, ["26,87 34,77 36,86 34,100 28,108 20,104 20,92"]),
    (_M.GLUTES, ["59,139 41,128 35,138 34,150 42,157 54,157 59,152"]),
    (_M.HAMSTRINGS, ["34,154 43,160 43,180 40,197 36,197 31,174", "46,160 58,158 57,174 51,197 43,197 46,180"]),
    (_M.CALVES, ["36,210 43,210 43,233 39,237 34,222", "46,210 51,210 53,222 48,237 46,233"]),
]


def level(sets: int) -> int:
    """How brightly a muscle is lit: 0 (not at all) to 3. The key on the page says the same."""
    return 3 if sets >= 10 else 2 if sets >= 5 else 1 if sets else 0


def _words(names) -> str:
    names = [n.lower() for n in names]
    text = " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
    return text[:1].upper() + text[1:]


def picture(sessions, next_day=None) -> dict:
    """
    `sessions` must already be the ones the viewer may see (core/permissions.py).
    With nothing logged in the last 7 days, the muscles `next_day` trains are
    outlined instead: the page says what's coming, never what was missed.
    """
    first = timezone.localdate() - datetime.timedelta(days=DAYS - 1)
    since = timezone.make_aware(datetime.datetime.combine(first, datetime.time.min))
    logged = SetLog.objects.filter(session__in=sessions.filter(started_at__gte=since)).order_by("session", "position")
    per_muscle: dict[str, Counter] = {}  # muscle -> exercise name -> sets
    workouts = set()
    for session, muscle, name in logged.values_list("session", "exercise__muscle_group", "exercise__name"):
        workouts.add(session)
        per_muscle.setdefault(muscle, Counter())[name] += 1

    # Same order as MUSCLES, so the sentence follows the body from top to bottom.
    planned = set(next_day.items.values_list("exercise__muscle_group", flat=True)) if next_day else set()
    coming = [m for m in _M if m in planned]
    outline = [m for m in coming if m in MUSCLES] if not workouts else []

    muscles = []
    for m in MUSCLES:
        exercises = per_muscle.get(m, Counter())
        sets = exercises.total()
        if sets:
            detail = ", ".join(f"{name} {n}" for name, n in exercises.items())
        elif m in planned:
            detail = f"In the next workout, {next_day.name}"
        else:
            detail = "Nothing in the last 7 days"
        muscles.append({"key": m.value, "name": m.label, "sets": sets, "level": level(sets), "detail": detail})

    look = {m["key"]: f"m--{m['level']}" for m in muscles} | {m.value: "m--next" for m in outline}
    order = {m.value: i for i, m in enumerate(MUSCLES)}
    sides = [
        {"name": side, "parts": [
            {"key": str(key), "shapes": shapes, "look": look.get(key, ""), "order": order.get(key, 0)}
            for key, shapes in parts
        ]}
        for side, parts in (("Front", FRONT), ("Back", BACK))
    ]
    return {
        "head": HEAD,
        "sides": sides,
        "muscles": muscles,
        "workouts": len(workouts),
        "also": [(m.label, per_muscle[m].total()) for m in ELSEWHERE if m in per_muscle],
        "next_day": next_day,
        "next_muscles": _words([m.label for m in coming]) if coming else "",
        "outline": bool(outline),
        "ever": bool(workouts) or sessions.exists(),
    }
