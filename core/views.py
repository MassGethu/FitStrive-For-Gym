"""core uses function-based views: it only has small shared pages."""

import datetime

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils import timezone

from core.permissions import active_roles, owned_gym
from core.services import pilot_report
from gyms.models import Gym, GymRole
from memberships.services import counts
from training.services import clients_per_trainer


@login_required
def home(request):
    """
    One home page that shows a section for each active role, since one person
    can be owner, trainer and member at once (PRD section 3). The role
    screens themselves come in later features.
    """
    user = request.user
    roles = list(active_roles(user))

    if not roles:
        pending = GymRole.objects.filter(
            user=user, role=GymRole.Role.MEMBER, status=GymRole.Status.PENDING
        ).select_related("gym")
        if pending:
            # PRD section 3: "A pending member can log in but sees only a
            # 'waiting for approval' screen."
            return render(request, "core/waiting.html", {"pending": pending})
        # A former member still has their records (PRD section 7).
        has_records = (
            user.workout_sessions.exists() or user.programs.exists() or user.memberships.exists()
        )
        return render(request, "core/no_gym.html", {"has_records": has_records})

    gym = owned_gym(user)
    return render(
        request,
        "core/home.html",
        {
            "owner_gym": gym,
            # O8: active, expiring this week, expired and pending, each a link.
            "counts": counts(gym) if gym else None,
            "trainer_load": clients_per_trainer(gym) if gym else [],
            "trainer_gyms": [r.gym for r in roles if r.role == GymRole.Role.TRAINER],
            "member_gyms": [r.gym for r in roles if r.role == GymRole.Role.MEMBER],
        },
    )


@login_required
def pilot(request):
    """
    PRD sections 1 and 9: the pilot numbers, for you (the developer) only:
    Django admin users (is_staff). Everyone else, owners included, gets 403.
    (Django's staff_member_required would send them to the admin login
    instead, which is confusing for a gym owner who opens this address.)

    ?start=YYYY-MM-DD counts from another day, e.g. to check the page against
    `manage.py demo_data` before the pilot begins.
    """
    if not request.user.is_staff:
        raise PermissionDenied
    start = settings.PILOT_START
    if request.GET.get("start"):
        try:
            start = datetime.date.fromisoformat(request.GET["start"])
        except ValueError:
            pass  # a typo in the address: fall back to the real start
    today = timezone.localdate()
    reports = [pilot_report(gym, start, today) for gym in Gym.objects.order_by("name")]
    return render(request, "core/pilot.html", {"reports": reports, "start": start, "today": today})
