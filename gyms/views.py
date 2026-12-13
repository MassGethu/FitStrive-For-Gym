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
from core.permissions import owner_required
from memberships import services as membership_services
from memberships.forms import MembershipForm
from training.forms import TrainerPickForm
from training.services import gym_trainers

from . import services
from .emails import send_trainer_invite
from .forms import JoinSignupForm, TrainerInviteForm

# --- Members: the invite link (PRD section 3, steps 4-5) ----------------------------


def join(request, code):
    """Step 1 of 2: sign up (or log in) from the gym's invite link."""
    gym = services.find_open_invite(code)
    if gym is None:
        # Same page for a wrong code and a switched-off link: neither says
        # whether a gym exists behind it.
        return render(request, "gyms/invite_invalid.html", status=404)

    if request.user.is_authenticated:
        if services.open_member_role(request.user, gym):
            return redirect("core:home")  # already pending or a member
        return redirect("gyms:join_consent", code=code)

    form = JoinSignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect("gyms:join_consent", code=code)

    return render(
        request,
        "accounts/signup.html",
        {
            "form": form,
            "gym": gym,
            # "Log in instead" brings people with an account back to this link.
            "login_url": f"{reverse('accounts:login')}?next={request.path}",
        },
    )


@login_required
def join_consent(request, code):
    """Step 2 of 2: the consent screen. "I agree" puts them on the pending list."""
    gym = services.find_open_invite(code)
    if gym is None:
        return render(request, "gyms/invite_invalid.html", status=404)
    if services.open_member_role(request.user, gym):
        return redirect("core:home")

    error = None
    if request.method == "POST":
        try:
            services.request_to_join(request.user, gym)
        except services.JoinRefused as refused:
            error = str(refused)
        else:
            return redirect("core:home")

    return render(
        request,
        "gyms/join_consent.html",
        {
            "gym": gym,
            "consent_template": consent.current_template(),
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
        {"gym": gym, "pending": services.pending_members(gym)},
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
def reject(request, gym, role_id):
    role = get_object_or_404(services.pending_members(gym), pk=role_id)
    name = role.user.name
    services.reject_member(role)
    messages.success(request, f"Request from {name} rejected.")
    return redirect("gyms:approvals")


# --- Owner: invite link (PRD section 3, steps 3 and 7) --------------------------------------


@owner_required
def invite(request, gym):
    link = request.build_absolute_uri(reverse("gyms:join", kwargs={"code": gym.invite_code}))
    return render(request, "gyms/invite.html", {"gym": gym, "link": link})


@require_POST
@owner_required
def invite_toggle(request, gym):
    enabled = request.POST.get("enabled") == "1"
    services.set_invite_enabled(gym, enabled)
    messages.success(request, "Invite link switched on." if enabled else "Invite link switched off.")
    return redirect("gyms:invite")


@require_POST
@owner_required
def invite_regenerate(request, gym):
    services.regenerate_invite_code(gym)
    messages.success(request, "New link made. The old link no longer works.")
    return redirect("gyms:invite")


# --- Owner: trainers (PRD section 3, step 2) -------------------------------------------------


@owner_required
def trainers(request, gym):
    form = TrainerInviteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            result = services.invite_trainer(gym, **form.cleaned_data)
        except services.AlreadyTrainer as already:
            form.add_error("email", str(already))
        else:
            send_trainer_invite(request, result, gym)
            verb = "sent again" if result.resent else "sent"
            messages.success(request, f"Invite {verb} to {result.user.email}.")
            return redirect("gyms:trainers")

    return render(
        request,
        "gyms/trainers.html",
        {"gym": gym, "form": form, "trainer_roles": services.trainers(gym)},
    )
