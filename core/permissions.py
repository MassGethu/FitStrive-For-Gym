"""
Permission helpers (AGENTS.md rule 2, PRD section 7).

Every query that returns workout data must go through a function in this
module, never filter by gym alone. A trainer reaches a member only through
an open TrainerAssignment *and* while both still hold active roles at that
gym, so ending an assignment, a member leaving, or a trainer leaving each cut
access at once (PRD section 7, "When relationships end").
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef

from gyms.models import GymRole
from training.models import Program, TrainerAssignment

User = get_user_model()


def active_roles(user):
    """The person's active roles, with their gyms."""
    return GymRole.objects.filter(user=user, status=GymRole.Status.ACTIVE).select_related("gym")


def owned_gym(user):
    """
    The gym this person owns, or None. The pilot has no multi-gym UI (PRD
    section 11), so an owner manages one gym: their earliest active owner role.
    The data model still allows more later.
    """
    role = (
        active_roles(user)
        .filter(role=GymRole.Role.OWNER)
        .order_by("started_at", "pk")
        .first()
    )
    return role.gym if role else None


def owner_required(view):
    """
    For owner pages. Logs the person in if needed, refuses (403) anyone who
    isn't an active owner, and passes the owner's gym to the view as `gym`,
    so every owner query starts from that gym and never from a URL value.
    """

    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        gym = owned_gym(request.user)
        if gym is None:
            raise PermissionDenied
        return view(request, gym, *args, **kwargs)

    return wrapper


def trained_gym(user):
    """
    The gym this person trains at, or None: their earliest active trainer
    role. Like owned_gym, the pilot UI handles one gym; the model allows more.
    """
    role = (
        active_roles(user)
        .filter(role=GymRole.Role.TRAINER)
        .order_by("started_at", "pk")
        .first()
    )
    return role.gym if role else None


def trainer_required(view):
    """For trainer pages: refuses (403) anyone who isn't an active trainer; passes `gym`."""

    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        gym = trained_gym(request.user)
        if gym is None:
            raise PermissionDenied
        return view(request, gym, *args, **kwargs)

    return wrapper


# --- Trainer -> member access (AGENTS.md rule 2) ----------------------------------------


def live_assignments():
    """
    Open assignments where the trainer is still an active trainer and the
    member still an active member at the assignment's gym. Every trainer
    access check starts here.
    """
    def active_role(user_field, role):
        return GymRole.objects.filter(
            user=OuterRef(user_field), gym=OuterRef("gym"), role=role, status=GymRole.Status.ACTIVE
        )

    return TrainerAssignment.objects.filter(ended_at__isnull=True).filter(
        Exists(active_role("trainer", GymRole.Role.TRAINER)),
        Exists(active_role("member", GymRole.Role.MEMBER)),
    )


def clients_of(trainer, gym=None):
    """The members this trainer may see right now."""
    links = live_assignments().filter(trainer=trainer)
    if gym is not None:
        links = links.filter(gym=gym)
    return User.objects.filter(pk__in=links.values("member"))


def is_assigned_trainer(trainer, member) -> bool:
    return live_assignments().filter(trainer=trainer, member=member).exists()


def programs_trainer_can_edit(trainer):
    """
    T4: a trainer edits only the *active* program of a member they're
    assigned to right now. Archived programs are the member's read-only history.
    """
    return Program.objects.filter(user__in=clients_of(trainer), status=Program.Status.ACTIVE)


# --- Workout data (AGENTS.md rule 2) ------------------------------------------------------


def own_sessions(user):
    """A person's own workout sessions. The member sees all of theirs (PRD section 7)."""
    from workouts.models import WorkoutSession  # here, not at the top: workouts imports this module

    return WorkoutSession.objects.filter(user=user)


def member_required(view):
    """
    For the logging pages: anyone with an active member role. An owner or
    trainer who also trains at the gym is a member too (PRD section 3).
    """

    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not active_roles(request.user).filter(role=GymRole.Role.MEMBER).exists():
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper
