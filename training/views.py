"""
Trainer pages: clients, templates, a member's program, and the exercise
library (PRD T1-T5).

training uses function-based views, like gyms and memberships.

Templates and programs have the same shape, so one set of editor views
serves both. The URL says which (`kind`), and `_plan()` looks it up with the
right permission:
- a template only if this trainer made it ("own templates only");
- a program only if it's the active program of a member this trainer is
  assigned to right now (core/permissions.py).
Anything else is a 404, so a trainer can't even learn whether it exists.
"""

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.permissions import clients_of, programs_trainer_can_edit, sessions_visible_to, trainer_required
from workouts import services as workout_services

from . import services, starters
from .forms import AssignForm, DayForm, ExerciseForm, TargetForm, TemplateForm
from .models import Exercise, Program, Template

TEMPLATE, PROGRAM = "template", "program"


# --- Clients (T5) ---------------------------------------------------------------------------


@trainer_required
def clients(request, gym):
    # T5: longest since their last workout first, so whoever needs a nudge is on top.
    rows = workout_services.client_rows(request.user, gym)
    return render(request, "training/clients.html", {"gym": gym, "rows": rows})


def _client(request, gym, user_id):
    return get_object_or_404(clients_of(request.user, gym), pk=user_id)


@trainer_required
def client_detail(request, gym, user_id):
    person = _client(request, gym, user_id)
    program = services.active_program(person)
    templates = Template.objects.filter(trainer=request.user)
    # T6: recent sessions with all their sets, and the best set per exercise.
    # Read through sessions_visible_to, which ends with the assignment.
    sessions = sessions_visible_to(request.user, person)
    recent = [
        (session, workout_services.summary(session))
        for session in sessions.prefetch_related("comments")[:5]
    ]
    return render(
        request,
        "training/client_detail.html",
        {
            "gym": gym,
            # PRD section 7: a trainer sees the member's name only, not their
            # contact details, so the template gets just what it needs.
            "person": person,
            "program": program,
            "days": services.plan_outline(program) if program else [],
            "past_programs": person.programs.filter(status=Program.Status.ARCHIVED)[:5],
            "assign_form": AssignForm(templates=templates),
            "has_templates": templates.exists(),
            "recent": recent,
            "bests": workout_services.progress(sessions),
            "session_total": sessions.count(),
        },
    )


@require_POST
@trainer_required
def assign(request, gym, user_id):
    person = _client(request, gym, user_id)
    form = AssignForm(request.POST, templates=Template.objects.filter(trainer=request.user))
    if form.is_valid():
        program = services.assign_template(form.cleaned_data["template"], person, request.user)
        messages.success(
            request, f"{person.get_short_name()} now has “{program.name}”. This is their own copy."
        )
    else:
        messages.error(request, "Pick one of your templates.")
    return redirect("training:client", user_id=person.pk)


# --- Templates (T2) ---------------------------------------------------------------------------


@trainer_required
def templates(request, gym):
    form = TemplateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        template = form.save(commit=False)
        template.trainer = request.user
        template.gym = gym
        template.save()
        return redirect("training:template", pk=template.pk)
    mine = Template.objects.filter(trainer=request.user).prefetch_related("days")
    return render(request, "training/templates.html", {"gym": gym, "form": form, "templates": mine})


@require_POST
@trainer_required
def template_delete(request, gym, pk):
    template = get_object_or_404(Template, pk=pk, trainer=request.user)
    name = template.name
    template.delete()  # members' programs are copies, so they stay as they are
    messages.success(request, f"Template “{name}” deleted. Programs already assigned are unchanged.")
    return redirect("training:templates")


# --- Starter programs (T9) ----------------------------------------------------------------------


@trainer_required
def starter_list(request, gym):
    return render(request, "training/starters.html", {"gym": gym, "starters": starters.STARTERS})


@trainer_required
def starter_detail(request, gym, slug):
    """GET shows the plan; POST copies it into the trainer's own templates."""
    starter = starters.BY_SLUG.get(slug)
    if starter is None:
        raise Http404
    if request.method == "POST":
        template = services.add_starter(starter, request.user, gym)
        messages.success(request, f"“{template.name}” is now one of your templates. Change anything you like.")
        return redirect("training:template", pk=template.pk)
    return render(
        request,
        "training/starter_detail.html",
        {"gym": gym, "starter": starter, "days": services.starter_outline(starter)},
    )


# --- The editor, shared by templates and programs (T2, T4) -------------------------------------


def _plan(request, kind, pk):
    if kind == TEMPLATE:
        return get_object_or_404(Template, pk=pk, trainer=request.user)
    return get_object_or_404(programs_trainer_can_edit(request.user).select_related("user"), pk=pk)


def _editor_url(kind, plan):
    return redirect(f"training:{kind}", pk=plan.pk)


@trainer_required
def plan_edit(request, gym, kind, pk):
    plan = _plan(request, kind, pk)
    rename = TemplateForm(request.POST or None, instance=plan) if kind == TEMPLATE else None
    if request.method == "POST" and rename and rename.is_valid():
        rename.save()
        messages.success(request, "Name saved.")
        return _editor_url(kind, plan)
    return render(
        request,
        "training/plan_edit.html",
        {
            "gym": gym,
            "kind": kind,
            "plan": plan,
            "days": services.plan_outline(plan),
            "rename_form": rename,
            # Prefixed so its field ids don't clash with the rename form on the same page.
            "day_form": DayForm(prefix="day"),
        },
    )


@require_POST
@trainer_required
def day_add(request, gym, kind, pk):
    plan = _plan(request, kind, pk)
    form = DayForm(request.POST, prefix="day")
    if form.is_valid():
        services.add_day(plan, form.cleaned_data["name"])
    else:
        messages.error(request, "Give the day a name.")
    return _editor_url(kind, plan)


@trainer_required
def day_edit(request, gym, kind, pk, day_id):
    plan = _plan(request, kind, pk)
    day = get_object_or_404(plan.days, pk=day_id)
    if request.method == "POST" and "delete" in request.POST:
        day.delete()
        messages.success(request, f"“{day.name}” removed.")
        return _editor_url(kind, plan)
    form = DayForm(request.POST or None, initial={"name": day.name})
    if request.method == "POST" and form.is_valid():
        day.name = form.cleaned_data["name"]
        day.save(update_fields=["name"])
        return _editor_url(kind, plan)
    return render(
        request, "training/day_edit.html", {"gym": gym, "kind": kind, "plan": plan, "day": day, "form": form}
    )


@require_POST
@trainer_required
def day_move(request, gym, kind, pk, day_id):
    plan = _plan(request, kind, pk)
    services.move(get_object_or_404(plan.days, pk=day_id), -1 if request.POST.get("up") else 1)
    return _editor_url(kind, plan)


@trainer_required
def item_pick(request, gym, kind, pk, day_id):
    """Step 1 of adding an exercise: find it in the library."""
    plan = _plan(request, kind, pk)
    day = get_object_or_404(plan.days, pk=day_id)
    query, muscle = request.GET.get("q", ""), request.GET.get("muscle", "")
    if muscle not in Exercise.Muscle.values:
        muscle = ""
    return render(
        request,
        "training/item_pick.html",
        {
            "gym": gym,
            "kind": kind,
            "plan": plan,
            "day": day,
            "query": query,
            "muscle": muscle,
            "muscles": Exercise.Muscle.choices,
            "exercises": services.search_exercises(gym, query, muscle),
        },
    )


@trainer_required
def item_add(request, gym, kind, pk, day_id, exercise_id):
    """Step 2: set the targets."""
    plan = _plan(request, kind, pk)
    day = get_object_or_404(plan.days, pk=day_id)
    # Only the seeded list and this gym's own exercises can be added.
    exercise = get_object_or_404(services.exercises_for(gym), pk=exercise_id)
    form = TargetForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        services.add_item(day, exercise, **form.cleaned_data)
        messages.success(request, f"{exercise.name} added to {day.name}.")
        return _editor_url(kind, plan)
    return render(
        request,
        "training/item_form.html",
        {"gym": gym, "kind": kind, "plan": plan, "day": day, "exercise": exercise, "form": form},
    )


def _item(plan, item_id):
    model = services.item_model(plan)
    return get_object_or_404(
        model.objects.filter(day__in=plan.days.all()).select_related("exercise", "day"), pk=item_id
    )


@trainer_required
def item_edit(request, gym, kind, pk, item_id):
    plan = _plan(request, kind, pk)
    item = _item(plan, item_id)
    if request.method == "POST" and "delete" in request.POST:
        item.delete()
        messages.success(request, f"{item.exercise.name} removed from {item.day.name}.")
        return _editor_url(kind, plan)
    form = TargetForm(
        request.POST or None,
        initial={
            "target_sets": item.target_sets,
            "target_reps": item.target_reps,
            "target_weight_kg": item.target_weight_kg,
        },
    )
    if request.method == "POST" and form.is_valid():
        # T4: changing targets never touches past logs; logs keep their own numbers.
        for field, value in form.cleaned_data.items():
            setattr(item, field, value)
        item.save()
        messages.success(request, f"{item.exercise.name} saved.")
        return _editor_url(kind, plan)
    return render(
        request,
        "training/item_form.html",
        {"gym": gym, "kind": kind, "plan": plan, "day": item.day, "exercise": item.exercise,
         "form": form, "item": item},
    )


@require_POST
@trainer_required
def item_move(request, gym, kind, pk, item_id):
    plan = _plan(request, kind, pk)
    services.move(_item(plan, item_id), -1 if request.POST.get("up") else 1)
    return _editor_url(kind, plan)


# --- Exercise library (T1) ----------------------------------------------------------------------


@trainer_required
def exercises(request, gym):
    form = ExerciseForm(request.POST or None, gym=gym)
    duplicate = None
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        duplicate = services.seeded_duplicate(data["name"])
        if duplicate and not data["confirm_duplicate"]:
            # T1: warn, and let them add it anyway with a second tap.
            form = ExerciseForm(request.POST.copy(), gym=gym)
            form.data["confirm_duplicate"] = "on"
            form.is_valid()
        else:
            exercise = services.add_custom_exercise(
                gym,
                request.user,
                data["name"],
                data["muscle_group"],
                data["equipment"],
                data["video_url"],
            )
            messages.success(request, f"{exercise.name} added. Only {gym.name} sees it.")
            return redirect("training:exercises")
    return render(
        request,
        "training/exercises.html",
        {
            "gym": gym,
            "form": form,
            "duplicate": duplicate,
            **services.library(gym, request.GET),
        },
    )
