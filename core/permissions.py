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
from training.models import MEMBER_MADE, Program, TrainerAssignment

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
    assigned to right now. Archived programs are the member's read-only
    history, and a plan the member made is theirs alone to change (M9-M12):
    the trainer sees it on the client page but never edits it.
    """
    return Program.objects.filter(
        user__in=clients_of(trainer), status=Program.Status.ACTIVE
    ).exclude(MEMBER_MADE)


def programs_member_can_edit(member):
    """
    M10: a member edits only the plan they made themself, while it's the
    active one. A trainer's program stays read-only for them. No gym role is
    needed: the plan stays theirs after they leave (PRD section 7).
    """
    return Program.objects.filter(MEMBER_MADE, user=member, status=Program.Status.ACTIVE)


# --- Workout data (AGENTS.md rule 2) ------------------------------------------------------


def own_sessions(user):
    """
    A person's own workout sessions. The member sees all of theirs (PRD
    section 7), even after leaving the gym: the data is theirs, not the gym's.
    """
    from workouts.models import WorkoutSession  # here, not at the top: workouts imports this module

    return WorkoutSession.objects.filter(user=user)


def sessions_visible_to(viewer, member):
    """
    The member's sessions as `viewer` may see them: all of them for the
    member, all of them for their trainer *while assigned*, none for anyone
    else. Trainer pages must read sessions through this, never by gym.
    """
    if viewer.pk == member.pk or is_assigned_trainer(viewer, member):
        return own_sessions(member)
    return own_sessions(member).none()


# --- Leaderboard (M14) ----------------------------------------------------------------------


def live_leaderboard_entries(gym):
    """
    The people who chose to be on this gym's leaderboard and are still members.
    Joining must be newer than the member role: someone who leaves the gym and
    comes back gets a new role, and has to choose the leaderboard again.
    """
    from workouts.models import LeaderboardEntry

    member_since = GymRole.objects.filter(
        user=OuterRef("user"), gym=OuterRef("gym"), role=GymRole.Role.MEMBER,
        status=GymRole.Status.ACTIVE, started_at__lte=OuterRef("joined_at"),
    )
    return LeaderboardEntry.objects.filter(
        Exists(member_since), gym=gym, terms=LeaderboardEntry.CURRENT_TERMS, user__is_active=True
    )


def leaderboard_visible_to(viewer, gym):
    """
    The entries `viewer` may see: all of them if they're on the leaderboard
    themself, otherwise none. Being a trainer or the owner gives no access.
    """
    entries = live_leaderboard_entries(gym)
    return entries.select_related("user") if entries.filter(user=viewer).exists() else entries.none()


def owner_activity(gym) -> dict:
    """
    O9: what the owner may know about workouts, and nothing more (PRD section
    7): per member, the date of the last workout and sessions this week.
    Never sets, weights or exercises.

    Only members with an active member role here count, and only sessions
    recorded at this gym: a workout someone logs elsewhere later isn't this
    owner's business.
    """
    import datetime

    from django.db.models import Count, Max, Q
    from django.utils import timezone

    from workouts.models import WorkoutSession

    today = timezone.localdate()
    monday = today - datetime.timedelta(days=today.weekday())
    week_start = timezone.make_aware(datetime.datetime.combine(monday, datetime.time.min))
    rows = (
        WorkoutSession.objects.filter(
            gym=gym,
            user__gym_roles__gym=gym,
            user__gym_roles__role=GymRole.Role.MEMBER,
            user__gym_roles__status=GymRole.Status.ACTIVE,
        )
        .order_by()
        .values("user")
        .annotate(last=Max("started_at"), this_week=Count("pk", filter=Q(started_at__gte=week_start), distinct=True))
    )
    return {
        r["user"]: {"last": timezone.localtime(r["last"]).date(), "this_week": r["this_week"]}
        for r in rows
    }


def pilot_activity(gym, start, end) -> dict:
    """
    For the developer's pilot numbers page only (staff, PRD sections 1 and 9):
    sessions per member per day at this gym between two dates. Counts and
    dates, never sets, weights or exercises, like the owner's view.

    Returns {user_id: {date: count}}. Unlike owner_activity, members who left
    during the pilot still count: S1 is about everyone who took part.
    """
    from django.db.models import Count
    from django.db.models.functions import TruncDate
    from django.utils import timezone

    from workouts.models import WorkoutSession

    rows = (
        WorkoutSession.objects.filter(gym=gym, started_at__date__gte=start, started_at__date__lte=end)
        # TruncDate uses the current time zone (Asia/Kolkata), so a 6 a.m.
        # workout counts on the day it happened in India, not in UTC.
        .annotate(day=TruncDate("started_at", tzinfo=timezone.get_current_timezone()))
        .order_by()
        .values("user", "day")
        .annotate(n=Count("pk"))
    )
    out: dict = {}
    for r in rows:
        out.setdefault(r["user"], {})[r["day"]] = r["n"]
    return out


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
