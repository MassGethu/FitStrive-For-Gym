"""core uses function-based views: it only has small shared pages."""

import datetime

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.templatetags.static import static
from django.utils import timezone
from django.views.decorators.http import require_safe

from core.permissions import active_roles, owned_gym
from core.services import landing_contact, pilot_report
from gyms.models import Gym, GymRole
from memberships.services import counts, renewals_ahead
from training.services import clients_per_trainer
from workouts.moments import greeting
from workouts.services import active_program, fresh_reaction, suggested_day
from workouts.standing import empty_map, standing


def home(request):
    """
    The front door. Logged out: the public landing page. Logged in: your home.
    This is the one page with no @login_required, so the check is here.
    """
    if not request.user.is_authenticated:
        return landing(request)
    return dashboard(request)


@require_safe  # there's nothing to post to the landing page
def landing(request):
    return render(
        request,
        "core/landing.html",
        {
            "contact": landing_contact(),
            # Link previews (WhatsApp, for one) need the picture's full address.
            "share_image": request.build_absolute_uri(static("core/landing/share.jpg")),
        },
    )


@login_required
def dashboard(request):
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
    member_gyms = [r.gym for r in roles if r.role == GymRole.Role.MEMBER]
    member = {}
    if member_gyms:
        program = active_program(user)
        day = suggested_day(user, program) if program else None
        where = standing(user)
        reaction = fresh_reaction(user)
        reaction_key = f"{reaction.pk}:{reaction.kind}" if reaction else ""
        # The trail (or the plates) moves only when there's something new to
        # show: the first look at a new score or a new view, not every visit.
        seen = f"{where.profile.view}:{where.score.total}" if where else "none"
        member = {
            "standing": where,
            "empty_map": empty_map() if where is None else None,
            "day": day,
            "day_size": day.items.count() if day else 0,
            "score_is_new": request.session.get("score_seen") != seen,
            "greeting": greeting(user, day),
            # The greeting moves once a day, on the first visit: people open home often.
            "greeting_is_new": request.session.get("greeted_on") != str(timezone.localdate()),
            "reaction": reaction,
            # T10: it lands once; after that it's just there.
            "reaction_is_new": request.session.get("reaction_seen", "") != reaction_key,
            # Someone with another role gets a heading above their member section.
            "only_member": len(member_gyms) == len(roles),
        }
        if member["score_is_new"]:
            request.session["score_seen"] = seen
        if member["reaction_is_new"]:
            request.session["reaction_seen"] = reaction_key
        if member["greeting_is_new"]:
            request.session["greeted_on"] = str(timezone.localdate())
    return render(
        request,
        "core/home.html",
        {
            "owner_gym": gym,
            # O8: active, expiring this week, expired and pending, each a link.
            "counts": counts(gym) if gym else None,
            "renewals": renewals_ahead(gym) if gym else None,  # O10
            "trainer_load": clients_per_trainer(gym) if gym else [],
            "trainer_gyms": [r.gym for r in roles if r.role == GymRole.Role.TRAINER],
            "member_gyms": member_gyms,
            **member,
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
