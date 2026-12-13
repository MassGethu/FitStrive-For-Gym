"""
Permission helpers (AGENTS.md rule 2, PRD section 7).

Every query that returns workout data must go through a function in this
module, never filter by gym alone. The workout-data helpers arrive with the
TrainerAssignment, WorkoutSession and SetLog models; for now this holds the
role checks for gym pages.
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from gyms.models import GymRole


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
