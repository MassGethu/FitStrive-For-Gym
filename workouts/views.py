"""
Pages for logging, history and progress (PRD M1-M7), and the trainer's
views of a client's workouts (T6-T8).

workouts uses function-based views, like the other apps.

The logging page is mostly JavaScript (workouts/static/workouts/log.js),
because it must keep working with no network. The server's part is to send
the page everything it needs up front (the day's exercises with last time's
numbers, and the exercise list), and to accept the finished workout once.

Who may do what (PRD section 7):
- Logging a new workout needs an active member role (@member_required).
- Reading or editing your own past workouts needs only a login: a member
  who left the gym keeps all their sessions.
- Trainer pages read a client's sessions through sessions_visible_to, which
  stops working the moment the assignment ends.
"""

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.forms import modelformset_factory
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.permissions import (
    active_roles,
    clients_of,
    member_required,
    own_sessions,
    sessions_visible_to,
    trained_gym,
    trainer_required,
)
from gyms.models import GymRole
from memberships import services as membership_services
from training import services as training_services
from training.models import Program, ProgramDay

from . import body, coaching
from . import leaderboard as leaderboards
from . import moments
from . import services
from . import standing as standings
from .fitscore import RANKS
from .forms import CommentForm, LeaderboardForm, ScoreForm, SetEditForm
from .models import ScoreProfile, SessionComment, SessionReaction, SetLog

# --- Today and logging (M1-M4) ---------------------------------------------------------------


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
        {"program": program, "days": days, "suggested": suggested, "recent": recent, "config": config,
         "size": suggested.items.count() if suggested else 0, "bar": services.first_bar(request.user, suggested)},
    )


def _storage_key(user, logged_by=None):
    # One open workout per person per phone. The user id keeps two people
    # sharing a phone from resuming each other's workout. A trainer logging
    # for a client gets a separate key per client (T8).
    if logged_by is not None and logged_by.pk != user.pk:
        return f"fitstrive.workout.{logged_by.pk}.for.{user.pk}"
    return f"fitstrive.workout.{user.pk}"


def _active_day(person, day_id):
    """A day of the person's own active program, or None for an empty workout; anything else is a 404."""
    if not day_id:
        return None
    return get_object_or_404(
        ProgramDay.objects.filter(program__user=person, program__status=Program.Status.ACTIVE), pk=day_id
    )


def _logging_page(request, person, day, *, sync_url, back_url, page_url, logged_by=None, past=None):
    """
    The logging screen for `person`, logged by themselves or by their trainer.
    `past` is services.past_workout() when they're adding a missed day (M19).
    """
    # M16: how they feel comes from the start button. A trainer isn't asked,
    # and gets no suggestions or warm-up: they're standing next to the member.
    # Nor does a workout that's already over.
    coached = logged_by is None and past is None
    feel = coaching.feeling(request.GET.get("feel")) if coached else coaching.NORMAL
    plan = services.day_plan(person, day, feel, coached)
    config = {
        "mode": "workout",
        "storageKey": _storage_key(person, logged_by),
        "syncUrl": sync_url,
        "todayUrl": back_url,
        "loginUrl": f"{reverse('accounts:login')}?next={page_url}",
        "day": {"id": day.pk, "name": day.name} if day else None,
        "exercises": plan,
        "light": feel == coaching.TIRED and bool(plan),
        "warmUp": services.warm_up(day, plan) if coached else "",
        "catalog": services.exercise_catalog(person, viewer=logged_by),
        "history": services.history_prefill(person),
        "past": past,
    }
    return render(
        request,
        "workouts/workout.html",
        {"config": config, "day": day, "person": person, "back_url": back_url, "on_behalf": logged_by is not None},
    )


@member_required
def workout(request):
    """
    M2: the logging screen. ?day=<id> follows a program day; no day is an empty
    workout. ?date= and ?minutes= come from "Log a past workout" (M19).
    """
    day = _active_day(request.user, request.GET.get("day"))
    past = None
    if "date" in request.GET:
        past = services.past_workout(request.GET["date"], request.GET.get("minutes"))
        if past is None:  # most likely a page left open for days
            messages.error(request, f"Pick a day from the last {services.PAST_DAYS} days.")
            return redirect("workouts:past")
    return _logging_page(
        request,
        request.user,
        day,
        sync_url=reverse("workouts:sync"),
        back_url=reverse("workouts:today"),
        page_url=reverse("workouts:workout"),
        past=past,
    )


@member_required
def past(request):
    """
    M19: which day, which workout and roughly how long, then the usual logging
    screen. The form is a GET straight to that screen; nothing is saved here.
    """
    program = services.active_program(request.user)
    return render(request, "workouts/past.html", {
        "dates": services.past_days(),
        "days": program.days.all() if program else [],
        "suggested": services.suggested_day(request.user, program) if program else None,
        "minutes": services.PAST_MINUTES,
    })


def _receive(request, person, logged_by, url_for):
    """Save the JSON workout in the request body and answer in JSON."""
    try:
        data = json.loads(request.body)
        saved = services.record_session(person, data, logged_by=logged_by)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Workout data is not in the expected format."}, status=400)
    except services.SyncError as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse(
        {"url": url_for(saved.session), "created": saved.created},
        status=201 if saved.created else 200,
    )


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
    return _receive(request, request.user, request.user, lambda s: _after_finish(request.user, s))


def _after_finish(user, session) -> str:
    """The last placement workout ends on the rank reveal, every other one on its summary."""
    now, before = standings.after_workout(user, session)
    if now and now.revealed and not before.revealed:
        return reverse("workouts:rank")
    return reverse("workouts:session", args=[session.pk])


# --- History, edit, delete (M4, M5) ---------------------------------------------------------------


@login_required
def history(request):
    """M5: the person's past sessions, newest first, 20 per page."""
    # order_by is needed: Django drops Meta.ordering on a query with Count.
    sessions = (
        own_sessions(request.user)
        .prefetch_related("comments", "reactions")
        .annotate(set_count=Count("sets"))
        .order_by("-started_at", "-pk")
    )
    page = Paginator(sessions, 20).get_page(request.GET.get("page"))
    return render(request, "workouts/history.html", {"page": page})


def _session_context(session, blocks=None, **extra):
    blocks = blocks or services.summary(session)
    return {
        "session": session,
        "blocks": blocks,
        "set_count": sum(len(b.sets) for b in blocks),
        "comments": session.comments.all(),
        "reactions": session.reactions.all(),
        **extra,
    }


@login_required
def session_detail(request, pk):
    """M4/M5: one session with its sets, personal bests and any trainer comment."""
    session = get_object_or_404(own_sessions(request.user), pk=pk)
    just_finished = request.GET.get("done") == "1"
    blocks = services.summary(session)
    now, before = standings.after_workout(request.user, session) if just_finished else (None, None)
    gained = now.score.total - before.score.total if now and now.rank and before.rank else 0
    return render(
        request,
        "workouts/session.html",
        _session_context(
            session,
            blocks,
            just_finished=just_finished,
            ending=moments.ending(session) if just_finished else None,
            best=moments.best(blocks),
            standing=now,
            gained=gained,
            offer=services.plan_day_offer(session),
        ),
    )


@require_POST
@member_required
def session_save_day(request, pk):
    """M9: save this workout as a day of the member's own plan."""
    session = get_object_or_404(own_sessions(request.user), pk=pk)
    offer = services.plan_day_offer(session)
    # An emptied name falls back to the suggested one: nothing to get wrong.
    name = " ".join(request.POST.get("name", "").split())[:60] or (offer["name"] if offer else "")
    try:
        day = services.save_as_plan_day(session, name, request.POST.get("replacing"))
    except training_services.WouldReplace as error:
        messages.error(
            request, f"Your trainer's program “{error.program.name}” is active now. Save again to switch from it."
        )
        return redirect("workouts:session", pk=session.pk)
    if day is None:
        messages.success(request, "This workout is already in your plan.")
    else:
        messages.success(request, f"“{day.name}” is in your plan. Next time, start it from Today.")
    return redirect("workouts:program")


SetFormSet = modelformset_factory(SetLog, form=SetEditForm, extra=0, can_delete=True)


@login_required
def session_edit(request, pk):
    """
    M5: fix the reps and weights of a logged session, remove sets, or add one
    that was forgotten. Uses a Django formset: one small form per set, saved
    together. The add buttons save what's typed first, so nothing is lost.
    """
    session = get_object_or_404(own_sessions(request.user), pk=pk)
    queryset = session.sets.select_related("exercise").order_by("position", "set_no")
    formset = SetFormSet(request.POST or None, queryset=queryset)
    if request.method == "POST" and formset.is_valid():
        formset.save()
        services.renumber_sets(session)
        for button, drop in (("add_set", False), ("add_drop", True)):
            if button in request.POST:
                added = services.add_set(session, services._int(request.POST[button]), drop)
                if added is None:
                    messages.error(request, "Couldn't add a set to that exercise.")
                    return redirect("workouts:session_edit", pk=session.pk)
                return redirect(reverse("workouts:session_edit", args=[session.pk]) + f"#set-{added.pk}")
        messages.success(request, "Workout updated.")
        return redirect("workouts:session", pk=session.pk)
    # For the page: a number for each ordinary set (drop sets don't get one), and
    # where each exercise ends, for its add buttons.
    counts, forms = {}, list(formset)
    for form, after in zip(forms, forms[1:] + [None]):
        s = form.instance
        counts[s.position] = counts.get(s.position, 0) + (not s.drop)
        form.number = counts[s.position]
        form.is_last = after is None or after.instance.position != s.position
    return render(request, "workouts/session_edit.html", {"session": session, "formset": formset})


@login_required
def session_delete(request, pk):
    """M5: delete one of your own sessions, after a confirmation page."""
    session = get_object_or_404(own_sessions(request.user), pk=pk)
    if request.method == "POST":
        session.delete()
        messages.success(request, f"Deleted “{session.title}” from {session.started_at:%d %b}.")
        return redirect("workouts:history")
    return render(request, "workouts/session_delete.html", {"session": session})


# --- Progress and my gym (M6, M7) -----------------------------------------------------------------


@login_required
def progress(request):
    """M6: per-exercise bests with a chart, and sessions per week."""
    sessions = own_sessions(request.user)
    return render(
        request,
        "workouts/progress.html",
        {
            "exercises": services.progress(sessions),
            "weeks": services.weekly_counts(sessions),
            "muscles": body.picture(sessions, services.next_day(request.user)),  # M23
            "person": request.user,
            "is_self": True,
        },
    )


@login_required
def score(request):
    """
    M13: turn the FitScore on, change what it uses, and read how it's worked
    out. Always the logged-in person's own. Login is enough: someone who left
    the gym can still see it, and delete it.
    """
    standing = standings.standing(request.user)
    initial = {"view": ScoreProfile.View.ASCENT}
    if standing:
        initial = {
            "kg": f"{standing.weight.kg.normalize():f}",  # 58, not 58.0
            "days_per_week": standing.profile.days_per_week,
            "view": standing.profile.view,
        }
    form = ScoreForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        standings.save_settings(request.user, **form.cleaned_data)
        if standing is None:
            # Someone who has already logged enough gets their reveal now.
            first = standings.standing(request.user)
            return redirect("workouts:rank" if first.revealed else "core:home")
        messages.success(request, "Saved.")
        return redirect("core:home")
    return render(request, "workouts/score.html", {"form": form, "standing": standing, "ranks": RANKS})


@login_required
def rank_reveal(request):
    """M13: the moment after the last placement workout. The person's own rank, full screen."""
    standing = standings.standing(request.user)
    if standing is None or not standing.revealed:
        return redirect("core:home")
    names = [name for _, name in RANKS]
    here = names.index(standing.rank)
    # log.js adds ?done=1 when a workout has just been finished. Newest saved, not
    # newest by date: it may have been a missed day (M19).
    finished = own_sessions(request.user).order_by("-created_at").first() if request.GET.get("done") == "1" else None
    return render(request, "workouts/rank.html", {
        "standing": standing,
        "finished": finished,
        "tier": standing.rank.split()[0].lower(),
        "ladder": [{"on": i <= here, "here": i == here} for i in range(len(names))],
    })


@require_POST
@login_required
def score_view(request):
    """The switch under the score: Ascent or Loaded bar. Kept on the account, so every phone shows the same."""
    view = request.POST.get("view")
    if view in ScoreProfile.View.values:
        ScoreProfile.objects.filter(user=request.user).update(view=view)
    return redirect("core:home")


@require_POST
@login_required
def score_off(request):
    """Turn the score off and delete the weights entered for it."""
    standings.turn_off(request.user)
    messages.success(request, "FitScore is off, and your weights are deleted. Your workouts are untouched.")
    return redirect("core:home")


@member_required
def leaderboard(request):
    """
    M14: the gym's leaderboard for people on it, and the join screen for
    everyone else. The same form joins, and changes the name afterwards.
    """
    gym = services.member_gym(request.user)
    entry = leaderboards.entry_of(request.user, gym)
    standing = standings.standing(request.user)
    allowed = entry is not None or leaderboards.can_join(standing)
    form = LeaderboardForm(
        request.POST or None, initial={"name": entry.name if entry else request.user.get_short_name()[:30]}
    )
    if request.method == "POST" and allowed and form.is_valid():
        try:
            leaderboards.join(request.user, gym, form.cleaned_data["name"])
        except leaderboards.NameTaken:
            form.add_error("name", "Someone on the leaderboard already uses this name. Try another.")
        else:
            messages.success(request, "Name changed." if entry else "You're on the leaderboard.")
            return redirect("workouts:leaderboard")
    if entry:
        board = leaderboards.board(request.user, gym)
        return render(request, "workouts/leaderboard.html", {"gym": gym, "board": board, "form": form})
    return render(
        request,
        "workouts/leaderboard_join.html",
        {"gym": gym, "form": form, "standing": standing, "allowed": allowed, "opens_at": leaderboards.OPENS_AT},
    )


@require_POST
@member_required
def leaderboard_leave(request):
    """M14: off the leaderboard at once. The FitScore itself stays on."""
    leaderboards.leave(request.user, services.member_gym(request.user))
    messages.success(request, "You're off the leaderboard. Your FitScore is private again.")
    return redirect("workouts:leaderboard")


@login_required
def my_gym(request):
    """
    M7 and PRD section 7 ("memberships and payments: view own"): for each gym
    where the person is a member now, or has memberships from before, the
    trainer, the current plan and end date, and every membership with its
    payments.
    """
    from gyms.models import Gym
    from memberships.models import Membership

    active_ids = set(
        active_roles(request.user).filter(role=GymRole.Role.MEMBER).values_list("gym", flat=True)
    )
    past_ids = set(Membership.objects.filter(user=request.user).values_list("gym", flat=True))
    gyms = []
    for gym in Gym.objects.filter(pk__in=active_ids | past_ids).order_by("name"):
        memberships = list(
            membership_services.memberships_of(request.user, gym).prefetch_related("payments")
        )
        current = memberships[0] if memberships else None
        gyms.append(
            {
                "gym": gym,
                "is_member": gym.pk in active_ids,
                # A former member's old trainer isn't theirs any more.
                "trainer": training_services.current_trainer(request.user, gym) if gym.pk in active_ids else None,
                "membership": current,
                "memberships": memberships,
                "row": membership_services.MemberRow(
                    user=request.user, current_end=current.end_date if current else None
                ),
            }
        )
    return render(request, "workouts/my_gym.html", {"gyms": gyms})


@login_required
def program(request):
    """
    PRD section 7, "Program: member views": the active program in full, and
    earlier ones read-only. Still there after leaving the gym. The trainer
    edits a program they gave; the member edits a plan they made (M10). An
    earlier one can be switched back to if training.services.can_restore says so.
    """
    programs = (
        Program.objects.filter(user=request.user).select_related("assigned_by", "user").order_by("status", "-created_at")
    )
    active = next((p for p in programs if p.status == Program.Status.ACTIVE), None)
    return render(
        request,
        "workouts/program.html",
        {
            "program": active,
            "days": training_services.plan_outline(active) if active else [],
            "past": [
                (p, training_services.plan_outline(p), training_services.can_restore(p))
                for p in programs
                if p.status != Program.Status.ACTIVE
            ],
            "can_make": active_roles(request.user).filter(role=GymRole.Role.MEMBER).exists(),
        },
    )


@login_required
def exercise_guide(request):
    """
    M8: every exercise by name with its how-to video. Read-only: the shared
    library plus the custom exercises of the member's own gym, if they have one.
    """
    return render(
        request,
        "workouts/exercise_guide.html",
        training_services.library(services.member_gym(request.user), request.GET, member=request.user),
    )


# --- Trainer views of a client (T6-T8) ---------------------------------------------------------------


def _client(request, gym, user_id):
    """A client of this trainer right now, or 404 (also after reassignment)."""
    return get_object_or_404(clients_of(request.user, gym), pk=user_id)


@trainer_required
def client_session(request, gym, user_id, pk):
    """T6/T7: one of the client's sessions with all sets, and the trainer's comment form."""
    person = _client(request, gym, user_id)
    session = get_object_or_404(sessions_visible_to(request.user, person), pk=pk)
    mine = SessionComment.objects.filter(session=session, author=request.user).first()
    reaction = SessionReaction.objects.filter(session=session, author=request.user).first()
    form = CommentForm(request.POST or None, initial={"text": mine.text if mine else ""})
    if request.method == "POST" and form.is_valid():
        comment = services.save_comment(session, request.user, form.cleaned_data["text"])
        messages.success(request, "Comment saved." if comment else "Comment removed.")
        return redirect("workouts:client_session", user_id=person.pk, pk=session.pk)
    return render(
        request,
        "workouts/client_session.html",
        _session_context(
            session, person=person, form=form, mine=mine,
            others=session.comments.exclude(author=request.user),
            just_finished=request.GET.get("done") == "1",
            # T10: only their own. A reaction from a previous trainer is between the member and them.
            choices=[
                {"kind": kind, "label": label, "emoji": SessionReaction.EMOJI[kind],
                 "mine": reaction is not None and reaction.kind == kind}
                for kind, label in SessionReaction.Kind.choices
            ],
        ),
    )


@require_POST
@trainer_required
def client_react(request, gym, user_id, pk):
    """
    T10: set, change or (with an empty kind) remove the trainer's reaction. The
    buttons are an ordinary form; react.js sends it without leaving the page.
    """
    person = _client(request, gym, user_id)
    session = get_object_or_404(sessions_visible_to(request.user, person), pk=pk)
    kind = request.POST.get("kind", "")
    if kind and kind not in SessionReaction.Kind.values:
        return JsonResponse({"error": "Unknown reaction."}, status=400)
    services.save_reaction(session, request.user, kind)
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"kind": kind})
    return redirect(reverse("workouts:client_session", args=[person.pk, session.pk]) + "#react")


@trainer_required
def client_progress(request, gym, user_id):
    """M6 as the trainer sees it (PRD section 7: progress, view, while assigned)."""
    person = _client(request, gym, user_id)
    sessions = sessions_visible_to(request.user, person)
    return render(
        request,
        "workouts/progress.html",
        {
            "exercises": services.progress(sessions),
            "weeks": services.weekly_counts(sessions),
            "muscles": body.picture(sessions, services.next_day(person)),  # M23
            "person": person,
            "is_self": False,
        },
    )


@trainer_required
def client_workout(request, gym, user_id):
    """T8: the trainer logs a workout for their client on the same logging screen."""
    person = _client(request, gym, user_id)
    day = _active_day(person, request.GET.get("day"))
    return _logging_page(
        request,
        person,
        day,
        sync_url=reverse("workouts:client_sync", args=[person.pk]),
        back_url=reverse("training:client", args=[person.pk]),
        page_url=reverse("workouts:client_workout", args=[person.pk]),
        logged_by=request.user,
    )


@require_POST
def client_sync(request, user_id):
    """
    T8: receive a workout the trainer logged for a client. Like `sync`, it
    answers only in JSON, so it does the login and trainer checks itself
    instead of using @trainer_required (which would redirect or show a page).
    """
    if not request.user.is_authenticated:
        return JsonResponse({"error": "login"}, status=401)
    gym = trained_gym(request.user)
    person = clients_of(request.user, gym).filter(pk=user_id).first() if gym else None
    if person is None:
        return JsonResponse({"error": "This member isn't your client any more."}, status=403)
    return _receive(
        request, person, request.user,
        lambda s: reverse("workouts:client_session", args=[person.pk, s.pk]),
    )
