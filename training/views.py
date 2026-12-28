"""
Trainer pages: clients, templates, a member's program, and the exercise
library (PRD T1-T5). And the pages where a member makes their own plan (M10-M12).

training uses function-based views, like gyms and memberships.

Templates, programs and members' own plans have the same shape, so one set of
editor views serves all three. The URL says which (`kind`), and `_plan()` looks it up with the
right permission:
- a template only if this trainer made it ("own templates only");
- a program only if it's the active program of a member this trainer is
  assigned to right now, and not one the member made (core/permissions.py);
- an own plan only if this member made it and it's their active one.
Anything else is a 404, so a trainer can't even learn whether it exists.
"""

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.permissions import (
    clients_of,
    member_required,
    programs_member_can_edit,
    programs_trainer_can_edit,
    sessions_visible_to,
    trainer_required,
)
from workouts import services as workout_services

from . import services, starters
from .forms import (
    AssignForm,
    DayForm,
    ExerciseForm,
    MissingExerciseForm,
    NewPlanForm,
    PlanNameForm,
    TargetForm,
    TemplateForm,
)
from .models import Exercise, Program, Template

TEMPLATE, PROGRAM, OWN = "template", "program", "own"


# --- Clients (T5) ---------------------------------------------------------------------------


@trainer_required
def clients(request, gym):
    # T5: whoever is slowing down is on top, then longest since their last workout.
    groups = workout_services.client_groups(workout_services.client_rows(request.user, gym))
    return render(request, "training/clients.html", {"gym": gym, "groups": groups})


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
    active = services.active_program(person)
    if active and active.is_member_made and request.POST.get("replacing") != str(active.pk):
        # The page warns about a plan the member made. Getting here means they
        # made it after the page was opened, so show the warning first (M12).
        messages.error(
            request, f"{person.get_short_name()} has their own plan, “{active.name}”. Assign again to replace it."
        )
    elif form.is_valid():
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


def editor_view(view):
    """
    Lets the right person into an editor page: a trainer for templates and
    programs, any logged-in person for their own plan (it stays theirs after
    leaving the gym). Which plans they may open is decided in _plan().
    """
    for_trainer = trainer_required(view)

    @login_required
    def for_member(request, *args, **kwargs):
        return view(request, workout_services.member_gym(request.user), *args, **kwargs)

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        chosen = for_member if kwargs["kind"] == OWN else for_trainer
        return chosen(request, *args, **kwargs)

    return wrapper


def _plan(request, kind, pk):
    if kind == OWN:
        return get_object_or_404(programs_member_can_edit(request.user), pk=pk)
    if kind == TEMPLATE:
        return get_object_or_404(Template, pk=pk, trainer=request.user)
    return get_object_or_404(programs_trainer_can_edit(request.user).select_related("user"), pk=pk)


def _editor_url(kind, plan):
    return redirect(f"training:{kind}", pk=plan.pk)


@editor_view
def plan_edit(request, gym, kind, pk):
    plan = _plan(request, kind, pk)
    # A trainer can't rename a program they gave; the other two are their maker's.
    rename_form = {TEMPLATE: TemplateForm, OWN: PlanNameForm}.get(kind)
    rename = rename_form(request.POST or None, instance=plan) if rename_form else None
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
            "day_types": services.DAY_TYPES,
        },
    )


@require_POST
@editor_view
def day_add(request, gym, kind, pk):
    plan = _plan(request, kind, pk)
    form = DayForm(request.POST, prefix="day")
    if form.is_valid():
        name = form.cleaned_data["name"]
        if kind == OWN:
            # A new day is no use empty, so go straight to picking its exercises.
            day = services.add_day(plan, services.free_day_name(plan, name))
            return redirect("training:own_item_pick", pk=plan.pk, day_id=day.pk)
        services.add_day(plan, name)
    else:
        messages.error(request, "Give the day a name.")
    return _editor_url(kind, plan)


@editor_view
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
@editor_view
def day_move(request, gym, kind, pk, day_id):
    plan = _plan(request, kind, pk)
    services.move(get_object_or_404(plan.days, pk=day_id), -1 if request.POST.get("up") else 1)
    return _editor_url(kind, plan)


@editor_view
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


@editor_view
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


@editor_view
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
@editor_view
def item_move(request, gym, kind, pk, item_id):
    plan = _plan(request, kind, pk)
    services.move(_item(plan, item_id), -1 if request.POST.get("up") else 1)
    return _editor_url(kind, plan)


# --- A member's own plan (M10-M12) ----------------------------------------------------------------


@member_required
def own_new(request):
    """
    M10: the start. Tap the days you want, or copy a ready-made plan. If a
    program is active the page says it will be archived (M12), and the form
    carries that program's id as proof that it was asked about.
    """
    form = NewPlanForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            services.check_replacing(request.user, request.POST.get("replacing"))
        except services.WouldReplace:
            pass  # shown again below, now naming the program that's active
        else:
            plan = services.start_own_plan(
                request.user,
                workout_services.member_gym(request.user),
                days=services.blank_days(form.cleaned_data["days"]),
            )
            return redirect("training:own_item_pick", pk=plan.pk, day_id=plan.days.first().pk)
    return render(
        request,
        "training/own_new.html",
        {
            "form": form,
            "chosen": request.POST.getlist("days"),
            "active": services.active_program(request.user),
            "starters": starters.STARTERS,
        },
    )


@member_required
def own_starter(request, slug):
    """M10: a ready-made plan in full; POST copies it as the member's own plan."""
    starter = starters.BY_SLUG.get(slug)
    if starter is None:
        raise Http404
    if request.method == "POST":
        try:
            services.check_replacing(request.user, request.POST.get("replacing"))
        except services.WouldReplace:
            pass
        else:
            services.start_own_plan(
                request.user,
                workout_services.member_gym(request.user),
                starter.name,
                services.starter_outline(starter),
            )
            messages.success(request, f"“{starter.name}” is your plan now. Change anything you like.")
            return redirect("workouts:program")
    return render(
        request,
        "training/starter_detail.html",
        {
            "starter": starter,
            "days": services.starter_outline(starter),
            "for_member": True,
            "active": services.active_program(request.user),
        },
    )


@editor_view
def own_pick(request, gym, kind, pk, day_id):
    """
    M10: tick exercises for a day and add them together, plus M11, a missing
    exercise, in the same form. Trainers pick one at a time and set targets
    (item_pick); a member gets 3 × 10 and can change it later, because the
    logging screen fills in what they really lifted anyway.
    """
    plan = _plan(request, kind, pk)
    day = get_object_or_404(plan.days, pk=day_id)
    first, rest = services.pick_groups(gym, request.user, day)
    usable = services.exercises_for(gym, request.user)
    ticked = {int(x) for x in request.POST.getlist("exercise") if x.isdigit()}
    groups = services.groups_for_day(day.name)
    missing = MissingExerciseForm(
        request.POST if request.method == "POST" else None,
        initial={"muscle_group": groups[0] if groups else None},
        prefix="new",
    )
    duplicate, clash_is_own = None, False

    if request.method == "POST" and missing.is_valid():
        data = missing.cleaned_data
        if data["name"]:
            duplicate = usable.filter(name__iexact=data["name"]).order_by("owner").first()
            clash_is_own = usable.filter(name__iexact=data["name"], owner=request.user).exists()
        if duplicate and (clash_is_own or not data["add_anyway"]):
            # M11: say it's already there and tick it, so the next tap adds it.
            ticked.add(duplicate.pk)
        else:
            chosen = list(usable.filter(pk__in=ticked))
            # The order they're shown in: this day's main muscles first.
            shown = [e.pk for part in (first, rest) for _, exercises in part for e in exercises]
            chosen.sort(key=lambda e: shown.index(e.pk))
            if data["name"]:
                chosen.append(
                    services.add_private_exercise(
                        request.user, data["name"], data["muscle_group"], data["equipment"]
                    )
                )
            if chosen:
                services.add_items(day, chosen)
                # Setting up a new plan: carry on to the next day that's still empty.
                following = plan.days.filter(items__isnull=True).first()
                if following:
                    return redirect("training:own_item_pick", pk=plan.pk, day_id=following.pk)
                messages.success(request, "Exercises added. Tap one to change its sets, reps or weight.")
                return _editor_url(kind, plan)
            messages.error(request, "Tick at least one exercise.")

    days = list(plan.days.all())
    return render(
        request,
        "training/own_pick.html",
        {
            "kind": kind,
            "plan": plan,
            "day": day,
            "step": days.index(day) + 1,
            "steps": len(days),
            "first": first,
            "rest": rest,
            "ticked": ticked,
            "on_day": set(day.items.values_list("exercise", flat=True)),
            "missing": missing,
            "duplicate": duplicate,
            "clash_is_own": clash_is_own,
        },
    )


@require_POST
@login_required
def own_restore(request, pk):
    """M12: switch back to an earlier plan. The active one is archived, never deleted."""
    program = get_object_or_404(Program, pk=pk, user=request.user)
    try:
        services.restore_program(program)
    except services.NotAllowed as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"“{program.name}” is your program now.")
    return redirect("workouts:program")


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
