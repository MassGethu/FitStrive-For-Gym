"""
Business rules for exercises, templates, programs and trainer assignments
(PRD T1-T4, O7), and the plans members make themselves (M9-M12). Views call
these and stay thin.
"""

import re

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

from core.permissions import is_assigned_trainer, live_assignments
from gyms.models import GymRole

from . import starters
from .models import (
    MEMBER_MADE,
    Exercise,
    Program,
    ProgramDay,
    ProgramExercise,
    Template,
    TemplateDay,
    TemplateExercise,
    TrainerAssignment,
)

User = get_user_model()


class NotAllowed(Exception):
    """The trainer may not do this (for example, the member isn't their client)."""


class WouldReplace(Exception):
    """
    This would archive an active program the person wasn't asked about yet
    (M12). Carries that program, so the page can name it and ask.
    """

    def __init__(self, program):
        super().__init__(f"{program.name} is active.")
        self.program = program


# --- Exercise library (T1) ------------------------------------------------------------------


def seeded_exercises():
    """The shared library: exercises that belong to no gym and no member."""
    return Exercise.objects.filter(gym__isnull=True, owner__isnull=True)


def exercises_for(gym, member=None):
    """
    The seeded library plus this gym's own custom exercises. Pass `member`
    only when that member is the one looking: it adds their private
    exercises (M11), which nobody else may pick from.
    """
    mine = Q(gym__isnull=True, owner__isnull=True)
    # With no gym, Q(gym=None) would match every member's private exercises.
    if gym is not None:
        mine |= Q(gym=gym)
    if member is not None:
        mine |= Q(owner=member)
    return Exercise.objects.filter(mine)


def search_exercises(gym, query="", muscle="", member=None):
    found = exercises_for(gym, member)
    if query.strip():
        found = found.filter(name__icontains=query.strip())
    if muscle:
        found = found.filter(muscle_group=muscle)
    return found


def library(gym, params, member=None) -> dict:
    """What training/_exercise_list.html needs, from the page's ?q= and ?muscle=."""
    query, muscle = params.get("q", ""), params.get("muscle", "")
    if muscle not in Exercise.Muscle.values:
        muscle = ""
    return {
        "query": query,
        "muscle": muscle,
        "muscles": Exercise.Muscle.choices,
        "exercises": search_exercises(gym, query, muscle, member),
    }


def seeded_duplicate(name: str) -> Exercise | None:
    """T1: a custom name that matches a seeded exercise gets a warning."""
    return seeded_exercises().filter(name__iexact=name.strip()).first()


def add_custom_exercise(gym, trainer, name, muscle_group, equipment, video_url="") -> Exercise:
    return Exercise.objects.create(
        gym=gym,
        created_by=trainer,
        name=name.strip(),
        muscle_group=muscle_group,
        equipment=equipment,
        video_url=video_url,
    )


# --- Days and exercises inside a template or a program (T2, T4) -----------------------------
# Templates and programs have the same shape, so these work on either: pass
# the template or program as `plan`.


def day_model(plan):
    return TemplateDay if isinstance(plan, Template) else ProgramDay


def item_model(plan):
    return TemplateExercise if isinstance(plan, Template) else ProgramExercise


def _next_order(queryset):
    return (queryset.aggregate(top=Max("order"))["top"] or 0) + 1


def add_day(plan, name):
    days = plan.days.all()
    day = day_model(plan).objects.create(
        **{_parent_field(plan): plan}, name=name, order=_next_order(days)
    )
    _touch(plan)
    return day


def add_item(day, exercise, target_sets, target_reps, target_weight_kg=None):
    model = TemplateExercise if isinstance(day, TemplateDay) else ProgramExercise
    item = model.objects.create(
        day=day,
        exercise=exercise,
        order=_next_order(day.items.all()),
        target_sets=target_sets,
        target_reps=target_reps,
        target_weight_kg=target_weight_kg,
    )
    _touch(_plan_of_day(day))
    return item


def move(obj, direction: int):
    """Swap a day or an exercise with its neighbour above (-1) or below (+1)."""
    siblings = list(type(obj).objects.filter(**_sibling_filter(obj)).order_by("order", "pk"))
    i = siblings.index(obj)
    j = i + direction
    if 0 <= j < len(siblings):
        siblings[i], siblings[j] = siblings[j], siblings[i]
        # Renumber the lot: simplest way to keep the order unique and gap-free.
        for n, sibling in enumerate(siblings, start=1):
            if sibling.order != n:
                sibling.order = n
                sibling.save(update_fields=["order"])


def _parent_field(plan):
    return "template" if isinstance(plan, Template) else "program"


def _plan_of_day(day):
    return day.template if isinstance(day, TemplateDay) else day.program


def _sibling_filter(obj):
    if isinstance(obj, (TemplateDay, ProgramDay)):
        field = "template" if isinstance(obj, TemplateDay) else "program"
        return {field: getattr(obj, f"{field}_id")}
    return {"day": obj.day_id}


def _touch(plan):
    # Bumps Template.updated_at so the latest-edited template lists first.
    if isinstance(plan, Template):
        plan.save(update_fields=["updated_at"])


def plan_outline(plan):
    """Days with their exercises, in order, in two queries."""
    days = list(plan.days.all())
    items = item_model(plan).objects.filter(day__in=days).select_related("exercise")
    by_day = {day.pk: [] for day in days}
    for item in items:
        by_day[item.day_id].append(item)
    for day in days:
        day.ordered_items = by_day[day.pk]
    return days


# --- Starter programs (T9) --------------------------------------------------------------------


def starter_outline(starter):
    """
    The starter's days as TemplateDay objects that aren't saved, shaped like
    plan_outline(), so one include shows both and add_starter() can save them.
    """
    names = {name for _, items in starter.days for name, _, _ in items}
    # Seeded names are unique, so a name finds exactly one exercise.
    by_name = {e.name: e for e in seeded_exercises().filter(name__in=names)}
    days = []
    for n, (day_name, items) in enumerate(starter.days, start=1):
        day = TemplateDay(name=day_name, order=n)
        day.ordered_items = [
            TemplateExercise(
                day=day, exercise=by_name[name], order=i, target_sets=sets, target_reps=reps
            )
            for i, (name, sets, reps) in enumerate(items, start=1)
        ]
        days.append(day)
    return days


@transaction.atomic
def add_starter(starter: starters.Starter, trainer, gym) -> Template:
    """T9: copy a starter program into the trainer's own templates, theirs to change."""
    template = Template.objects.create(trainer=trainer, gym=gym, name=starter.name)
    for day in starter_outline(starter):
        day.template = template
        day.save()
        for item in day.ordered_items:
            item.day = day  # set again, now that the day has an id
        TemplateExercise.objects.bulk_create(day.ordered_items)
    return template


# --- Assigning a template as the member's own copy (T3) ---------------------------------------


@transaction.atomic
def assign_template(template: Template, member, trainer) -> Program:
    """
    T3: copy the template into a new program for the member. The copy shares
    no rows with the template (AGENTS.md rule 4). Any active program is
    archived first, since a member has at most one active program.
    """
    if template.trainer_id != trainer.pk:
        raise NotAllowed("You can only assign your own templates.")
    if not is_assigned_trainer(trainer, member):
        raise NotAllowed("You can only assign programs to your own clients.")

    _archive_active(member)
    gym = live_assignments().filter(trainer=trainer, member=member).values_list("gym", flat=True).first()
    program = Program.objects.create(
        user=member, assigned_by=trainer, source_template=template, gym_id=gym, name=template.name
    )
    _copy_days(plan_outline(template), program)
    return program


def _archive_active(member):
    """
    T3, M12: make room for another program. Nothing is deleted. Call inside a
    transaction: locking the member's own row makes two taps at once wait for
    each other, so they can't leave two active programs (the database
    constraint would also refuse the second one).
    """
    User.objects.select_for_update().get(pk=member.pk)
    Program.objects.filter(user=member, status=Program.Status.ACTIVE).update(
        status=Program.Status.ARCHIVED, archived_at=timezone.now()
    )


def _copy_days(days, program):
    """Copy days shaped like plan_outline() (a template's or a starter's) into a program."""
    for day in days:
        new_day = ProgramDay.objects.create(program=program, name=day.name, order=day.order)
        ProgramExercise.objects.bulk_create(
            ProgramExercise(
                day=new_day,
                exercise=item.exercise,
                order=item.order,
                target_sets=item.target_sets,
                target_reps=item.target_reps,
                target_weight_kg=item.target_weight_kg,
            )
            for item in day.ordered_items
        )


def active_program(member) -> Program | None:
    return Program.objects.filter(user=member, status=Program.Status.ACTIVE).first()


# --- Plans members make themselves (M9-M12) -----------------------------------------------------

# A day type and the muscle groups its exercises come from, in the order the
# picker shows them. The type isn't stored: it's read from the day's name, so
# renaming "Push" to "Push, heavy" keeps working and no column is needed.
_M = Exercise.Muscle
DAY_TYPES = {
    "Push": (_M.CHEST, _M.SHOULDERS, _M.TRICEPS),
    "Pull": (_M.BACK, _M.BICEPS),
    "Legs": (_M.QUADS, _M.HAMSTRINGS, _M.GLUTES, _M.CALVES),
    "Upper": (_M.CHEST, _M.BACK, _M.SHOULDERS, _M.BICEPS, _M.TRICEPS),
    "Lower": (_M.QUADS, _M.HAMSTRINGS, _M.GLUTES, _M.CALVES, _M.CORE),
    "Full body": (_M.FULL_BODY, _M.QUADS, _M.CHEST, _M.BACK, _M.HAMSTRINGS, _M.SHOULDERS, _M.CORE),
    "Core": (_M.CORE,),
    "Arms": (_M.BICEPS, _M.TRICEPS),
    "Cardio": (_M.CARDIO,),
    "CrossFit": (_M.FULL_BODY, _M.CARDIO, _M.QUADS, _M.BACK, _M.SHOULDERS, _M.CHEST, _M.CORE),
}


def groups_for_day(name) -> tuple:
    """The muscle groups to show first for a day with this name; empty if the name says nothing."""
    for day_type, groups in DAY_TYPES.items():
        # Whole words, singular too: "Leg day" is Legs, but "Pushkar's day" isn't Push.
        if re.search(rf"\b{day_type.rstrip('s')}s?\b", name, re.IGNORECASE):
            return groups
    return ()


def suggest_day_name(muscles) -> str:
    """M9: a name for a day that trained these muscle groups: the narrowest type that covers them."""
    main = set(muscles) - {_M.CORE, _M.CARDIO}  # a few crunches don't stop it being a leg day
    if not main:
        return "Core" if _M.CORE in muscles else "Cardio" if muscles else "Workout"
    for day_type in ("Arms", "Push", "Pull", "Legs", "Upper"):
        if main <= set(DAY_TYPES[day_type]):
            return day_type
    return "Full body"


def free_day_name(program, name) -> str:
    """ "Push" -> "Push 2" when the plan already has a Push, so the days can be told apart."""
    taken = {d.name.lower() for d in program.days.all()} if program else set()
    candidate, n = name, 2
    while candidate.lower() in taken:
        candidate, n = f"{name} {n}", n + 1
    return candidate


def check_replacing(member, replacing):
    """
    M12: "asks first". `replacing` is the id of the active program the page
    named when it asked. If another one is active by now (a trainer assigned
    one meanwhile), that one hasn't been asked about, so refuse and ask again.
    """
    active = active_program(member)
    if active and str(active.pk) != str(replacing or ""):
        raise WouldReplace(active)


@transaction.atomic
def start_own_plan(member, gym, name="My plan", days=()) -> Program:
    """
    M10: a new plan made by the member, now their active one. `days` are
    shaped like plan_outline(), for example a starter's, and are copied.
    """
    _archive_active(member)
    program = Program.objects.create(user=member, assigned_by=member, gym=gym, name=name)
    _copy_days(days, program)
    return program


def blank_days(names) -> list:
    """Days with no exercises yet, in the shape start_own_plan() copies."""
    days = [ProgramDay(name=name, order=n) for n, name in enumerate(names, start=1)]
    for day in days:
        day.ordered_items = []
    return days


def can_restore(program) -> bool:
    """
    M12: a member can switch back to a plan they made, or to a trainer's
    program while that trainer is still theirs. Programs from earlier
    trainers stay as read-only history (PRD section 7).
    """
    if program.status == Program.Status.ACTIVE:
        return False
    if program.is_member_made:
        return True
    return program.assigned_by is not None and is_assigned_trainer(program.assigned_by, program.user)


@transaction.atomic
def restore_program(program) -> Program:
    if not can_restore(program):
        raise NotAllowed("You can't switch back to this program.")
    _archive_active(program.user)
    program.status = Program.Status.ACTIVE
    program.archived_at = None
    program.save(update_fields=["status", "archived_at"])
    return program


def latest_own_plan(member) -> Program | None:
    """The plan a saved workout joins (M9): their active own plan, else the one they used last."""
    active = active_program(member)
    if active and active.is_member_made:
        return active
    return Program.objects.filter(MEMBER_MADE, user=member).order_by("-archived_at").first()


def own_plan_for_new_day(member, gym) -> Program:
    """M9: the member's own plan, made active if it wasn't, or a new one if they have none."""
    plan = latest_own_plan(member)
    if plan is None:
        return start_own_plan(member, gym)
    return plan if plan.status == Program.Status.ACTIVE else restore_program(plan)


def pick_groups(gym, member, day) -> tuple:
    """
    M10: every exercise the member can use, by muscle group, as two lists of
    (label, exercises): the groups this day type trains, then all the others.
    """
    by_muscle = {}
    for exercise in exercises_for(gym, member).order_by("name"):
        by_muscle.setdefault(exercise.muscle_group, []).append(exercise)
    first = [m for m in groups_for_day(day.name) if m in by_muscle]
    rest = [m for m in Exercise.Muscle.values if m in by_muscle and m not in first]
    return tuple([(Exercise.Muscle(m).label, by_muscle[m]) for m in part] for part in (first, rest))


@transaction.atomic
def add_items(day, exercises):
    """M10: several exercises at once, each at 3 × 10. One already on the day isn't added again."""
    there = set(day.items.values_list("exercise", flat=True))
    new = [e for e in exercises if e.pk not in there]
    for exercise in new:
        add_item(day, exercise, 3, 10)
    return new


def add_private_exercise(member, name, muscle_group, equipment) -> Exercise:
    """M11: only this member can find it."""
    return Exercise.objects.create(
        owner=member, created_by=member, name=name, muscle_group=muscle_group, equipment=equipment
    )


# --- Trainer assignment (O7) ------------------------------------------------------------------


def gym_trainers(gym):
    """People who can be picked as a trainer at this gym: active trainer roles."""
    return User.objects.filter(
        gym_roles__gym=gym,
        gym_roles__role=GymRole.Role.TRAINER,
        gym_roles__status=GymRole.Status.ACTIVE,
    ).order_by("name")


def current_trainer(member, gym):
    link = (
        TrainerAssignment.objects.filter(member=member, gym=gym, ended_at__isnull=True)
        .select_related("trainer")
        .first()
    )
    return link.trainer if link else None


@transaction.atomic
def assign_trainer(member, gym, trainer=None) -> TrainerAssignment | None:
    """
    O7: set or change a member's trainer; None removes it. The change is
    immediate: the old assignment gets an end time (so the old trainer loses
    access at once) and a new one starts. The member keeps their program.
    """
    open_link = (
        TrainerAssignment.objects.select_for_update()
        .filter(member=member, gym=gym, ended_at__isnull=True)
        .first()
    )
    if open_link and trainer and open_link.trainer_id == trainer.pk:
        return open_link  # no change
    if open_link:
        open_link.ended_at = timezone.now()
        open_link.save(update_fields=["ended_at"])
    if trainer is None:
        return None
    if not gym_trainers(gym).filter(pk=trainer.pk).exists():
        raise NotAllowed(f"{trainer.name} isn't a trainer at {gym.name}.")
    return TrainerAssignment.objects.create(trainer=trainer, member=member, gym=gym)


def clients_per_trainer(gym):
    """O8: each trainer at the gym with how many clients they can see right now."""
    counts = dict(
        live_assignments().filter(gym=gym).values_list("trainer").annotate(n=Count("pk"))
    )
    trainers = list(gym_trainers(gym))
    for trainer in trainers:
        trainer.client_count = counts.get(trainer.pk, 0)
    return trainers


def trainer_names_by_member(gym) -> dict:
    """O9: member id -> their current trainer's name, for the owner's member list."""
    return dict(
        live_assignments().filter(gym=gym).values_list("member", "trainer__name")
    )
