"""
Business rules for exercises, templates, programs and trainer assignments
(PRD T1-T4, O7). Views call these and stay thin.
"""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

from core.permissions import is_assigned_trainer, live_assignments
from gyms.models import GymRole

from . import starters
from .models import (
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


# --- Exercise library (T1) ------------------------------------------------------------------


def exercises_for(gym):
    """The seeded library plus this gym's own custom exercises."""
    return Exercise.objects.filter(Q(gym__isnull=True) | Q(gym=gym))


def search_exercises(gym, query="", muscle=""):
    found = exercises_for(gym)
    if query.strip():
        found = found.filter(name__icontains=query.strip())
    if muscle:
        found = found.filter(muscle_group=muscle)
    return found


def library(gym, params) -> dict:
    """What training/_exercise_list.html needs, from the page's ?q= and ?muscle=."""
    query, muscle = params.get("q", ""), params.get("muscle", "")
    if muscle not in Exercise.Muscle.values:
        muscle = ""
    return {
        "query": query,
        "muscle": muscle,
        "muscles": Exercise.Muscle.choices,
        "exercises": search_exercises(gym, query, muscle),
    }


def seeded_duplicate(name: str) -> Exercise | None:
    """T1: a custom name that matches a seeded exercise gets a warning."""
    return Exercise.objects.filter(gym__isnull=True, name__iexact=name.strip()).first()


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
    by_name = {e.name: e for e in Exercise.objects.filter(gym__isnull=True, name__in=names)}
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

    # select_for_update locks the member's active program, so two taps at
    # once can't leave two active programs (the database constraint would
    # also refuse the second one).
    for old in Program.objects.select_for_update().filter(user=member, status=Program.Status.ACTIVE):
        old.status = Program.Status.ARCHIVED
        old.archived_at = timezone.now()
        old.save(update_fields=["status", "archived_at"])

    gym = live_assignments().filter(trainer=trainer, member=member).values_list("gym", flat=True).first()
    program = Program.objects.create(
        user=member, assigned_by=trainer, source_template=template, gym_id=gym, name=template.name
    )
    for day in plan_outline(template):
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
    return program


def active_program(member) -> Program | None:
    return Program.objects.filter(user=member, status=Program.Status.ACTIVE).first()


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
