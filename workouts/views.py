"""
Member pages for the Today screen, logging and the session summary (PRD
M1-M4).

workouts uses function-based views, like the other apps.

The logging page is mostly JavaScript (workouts/static/workouts/log.js),
because it must keep working with no network. The server's part is to send
the page everything it needs up front (the day's exercises with last time's
numbers, and the exercise list), and to accept the finished workout once.
"""

import json

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.permissions import active_roles, member_required, own_sessions
from gyms.models import GymRole
from training.models import Program, ProgramDay

from . import services


@member_required
def today(request):
    """M1: the active program's days, the suggested next one, and "Start empty workout"."""
    program = services.active_program(request.user)
    days = list(program.days.all()) if program else []
    suggested = services.suggested_day(request.user, program) if program else None
    recent = own_sessions(request.user)[:3]
    # The page's JavaScript only needs to know where an open workout is kept,
    # to offer "Resume" or "Sync now" instead of starting a second one.
    config = {"mode": "today", "storageKey": _storage_key(request.user)}
    return render(
        request,
        "workouts/today.html",
        {"program": program, "days": days, "suggested": suggested, "recent": recent, "config": config},
    )


def _storage_key(user):
    # One open workout per person per phone. The user id keeps two people
    # sharing a phone from resuming each other's workout.
    return f"fitstrive.workout.{user.pk}"


@member_required
def workout(request):
    """M2: the logging screen. ?day=<id> follows a program day; no day is an empty workout."""
    day = None
    if request.GET.get("day"):
        # Only a day of the person's own active program; anything else is a 404.
        day = get_object_or_404(
            ProgramDay.objects.filter(program__user=request.user, program__status=Program.Status.ACTIVE),
            pk=request.GET["day"],
        )
    config = {
        "mode": "workout",
        "storageKey": _storage_key(request.user),
        "syncUrl": reverse("workouts:sync"),
        "todayUrl": reverse("workouts:today"),
        "loginUrl": f"{reverse('accounts:login')}?next={reverse('workouts:workout')}",
        "day": {"id": day.pk, "name": day.name} if day else None,
        "exercises": services.day_plan(request.user, day),
        "catalog": services.exercise_catalog(request.user),
        "history": services.history_prefill(request.user),
    }
    return render(request, "workouts/workout.html", {"config": config, "day": day})


@require_POST
def sync(request):
    """
    M3: receive one finished workout as JSON. Answers in JSON, never with a
    redirect, so the phone can tell "log in again" from "try later".
    """
    if not request.user.is_authenticated:
        return JsonResponse({"error": "login"}, status=401)
    if not active_roles(request.user).filter(role=GymRole.Role.MEMBER).exists():
        return JsonResponse({"error": "Only members can log workouts."}, status=403)
    try:
        data = json.loads(request.body)
        saved = services.record_session(request.user, data)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Workout data is not in the expected format."}, status=400)
    except services.SyncError as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse(
        {"url": reverse("workouts:session", args=[saved.session.pk]), "created": saved.created},
        status=201 if saved.created else 200,
    )


@member_required
def session_detail(request, pk):
    """M4: the summary after Finish, with any new personal bests."""
    session = get_object_or_404(own_sessions(request.user), pk=pk)
    blocks = services.summary(session)
    return render(
        request,
        "workouts/session.html",
        {
            "session": session,
            "blocks": blocks,
            "new_bests": [b for b in blocks if b.is_new_best],
            "set_count": sum(len(b.sets) for b in blocks),
            "just_finished": request.GET.get("done") == "1",
        },
    )
