"""
gyms uses function-based views: they are mostly small one-action pages
(approve, reject, switch the link off), which read most simply as functions.

Owner views take `gym` from @owner_required, never from the URL, so an owner
can only ever act on their own gym.
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts import consent
from core.permissions import clients_of, owner_required
from memberships import services as membership_services
from memberships.forms import MembershipForm
from training.forms import TrainerPickForm
from training.services import gym_trainers

from . import services
from .forms import JoinSignupForm
from .models import GymRole

Role = GymRole.Role

# --- Joining: the two invite links (PRD section 3, steps 2 and 4-5) -------------------------
#
# Members and trainers join the same way, each through their own link. urls.py
# passes `role`, so it comes from which link was opened and never from the form.


def _consent_url(role, code):
    name = "gyms:trainer_join_consent" if role == Role.TRAINER else "gyms:join_consent"
    return reverse(name, kwargs={"code": code})


def _already_asked(request, gym, role):
    """Home, for someone whose request (or role) is already there."""
    if role == Role.TRAINER and services.pending_trainers(gym).filter(user=request.user).exists():
        # Someone who is already a member goes to their usual home, not the
        # waiting screen, so say here what happened.
        messages.info(request, f"You've asked to be a trainer at {gym.name}. The gym will look at it.")
    return redirect("core:home")


def join(request, code, role=Role.MEMBER):
    """Step 1 of 2: sign up (or log in) from one of the gym's invite links."""
    gym = services.find_open_invite(code, role)
    if gym is None:
        # Same page for a wrong code and a switched-off link: neither says
        # whether a gym exists behind it.
        return render(request, "gyms/invite_invalid.html", status=404)

    if request.user.is_authenticated:
        if services.open_role(request.user, gym, role):
            return _already_asked(request, gym, role)
        return redirect(_consent_url(role, code))

    form = JoinSignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect(_consent_url(role, code))

    return render(
        request,
        "accounts/signup.html",
        {
            "form": form,
            "gym": gym,
            "as_trainer": role == Role.TRAINER,
            # "Log in instead" brings people with an account back to this link.
            "login_url": f"{reverse('accounts:login')}?next={request.path}",
        },
    )


@login_required
def join_consent(request, code, role=Role.MEMBER):
    """Step 2 of 2: the consent screen. "I agree" puts them on the pending list."""
    gym = services.find_open_invite(code, role)
    if gym is None:
        return render(request, "gyms/invite_invalid.html", status=404)
    if services.open_role(request.user, gym, role):
        return _already_asked(request, gym, role)

    error = None
    if request.method == "POST":
        try:
            services.request_to_join(request.user, gym, role)
        except services.JoinRefused as refused:
            error = str(refused)
        else:
            return _already_asked(request, gym, role)

    return render(
        request,
        "gyms/join_consent.html",
        {
            "gym": gym,
            "as_trainer": role == Role.TRAINER,
            "consent_template": consent.template_for(role),
            "support_email": settings.SUPPORT_EMAIL,
            "error": error,
        },
    )


# --- Owner: approvals (O5) --------------------------------------------------------------


@owner_required
def approvals(request, gym):
    return render(
        request,
        "gyms/approvals.html",
        {
            "gym": gym,
            "members": services.pending_members(gym),
            "trainers": services.pending_trainers(gym),
        },
    )


@owner_required
def approve(request, gym, role_id):
    """
    O5: approve with a plan, dates and, optionally, a trainer (O7).
    """
    # Looking the role up inside this gym's pending list means another gym's
    # request, or one already handled, is a 404.
    role = get_object_or_404(services.pending_members(gym), pk=role_id)
    open_plans = membership_services.open_plans(gym)
    form = MembershipForm(request.POST or None, plans=open_plans)
    trainer_form = TrainerPickForm(request.POST or None, trainers=gym_trainers(gym))
    if request.method == "POST" and form.is_valid() and trainer_form.is_valid():
        membership = membership_services.approve_with_membership(
            role, **form.cleaned_data, trainer=trainer_form.cleaned_data["trainer"]
        )
        messages.success(request, f"{role.user.name} is now a member. Record their payment below.")
        # Straight to the new membership, since payment is usually taken at
        # the desk right then. The approvals list is one tap back.
        return redirect("memberships:membership", membership_id=membership.pk)
    return render(
        request,
        "gyms/approve.html",
        {
            "gym": gym,
            "role": role,
            "form": form,
            "trainer_form": trainer_form,
            "has_trainers": gym_trainers(gym).exists(),
            "has_plans": open_plans.exists(),
        },
    )


@require_POST
@owner_required
def approve_trainer(request, gym, role_id):
    """O5 for a trainer: one tap, since there's no plan or dates to pick."""
    role = get_object_or_404(services.pending_trainers(gym), pk=role_id)
    services.approve_trainer(role)
    messages.success(request, f"{role.user.name} is now a trainer. Pick their clients from each member's page.")
    return redirect("gyms:approvals")


@require_POST
@owner_required
def reject(request, gym, role_id):
    role = get_object_or_404(services.pending_requests(gym), pk=role_id)
    name = role.user.name
    services.reject_request(role)
    messages.success(request, f"Request from {name} rejected.")
    return redirect("gyms:approvals")


# --- Owner: the invite links (PRD section 3, steps 2, 3 and 7) ------------------------------


@owner_required
def invite(request, gym):
    link = request.build_absolute_uri(reverse("gyms:join", kwargs={"code": gym.invite_code}))
    return render(request, "gyms/invite.html", {"gym": gym, "link": link})


def _link_page(role):
    return "gyms:trainers" if role == Role.TRAINER else "gyms:invite"


@require_POST
@owner_required
def invite_toggle(request, gym, role=Role.MEMBER):
    enabled = request.POST.get("enabled") == "1"
    services.set_invite_enabled(gym, enabled, role)
    name = "Trainer link" if role == Role.TRAINER else "Invite link"
    messages.success(request, f"{name} switched {'on' if enabled else 'off'}.")
    return redirect(_link_page(role))


@require_POST
@owner_required
def invite_regenerate(request, gym, role=Role.MEMBER):
    services.regenerate_invite_code(gym, role)
    messages.success(request, "New link made. The old link no longer works.")
    return redirect(_link_page(role))


# --- Owner: trainers (PRD section 3, step 2) -------------------------------------------------


@owner_required
def trainers(request, gym):
    link = request.build_absolute_uri(reverse("gyms:trainer_join", kwargs={"code": gym.trainer_invite_code}))
    return render(
        request,
        "gyms/trainers.html",
        {
            "gym": gym,
            "link": link,
            "trainer_roles": services.trainers(gym),
            "waiting": services.pending_trainers(gym).count(),
        },
    )


@owner_required
def trainer_remove(request, gym, role_id):
    """GET asks to confirm, POST ends the trainer's role and their access to clients."""
    role = get_object_or_404(services.trainers(gym), pk=role_id)
    if request.method == "POST":
        services.end_trainer_role(role)
        messages.success(request, f"{role.user.name} is no longer a trainer at {gym.name}.")
        return redirect("gyms:trainers")
    return render(
        request,
        "gyms/trainer_remove.html",
        {"gym": gym, "person": role.user, "client_count": clients_of(role.user, gym).count()},
    )
