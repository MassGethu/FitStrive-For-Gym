"""
Business rules for joining a gym, approvals, the invite link and trainer
invites (PRD section 3, O5). Views call these and stay thin.
"""

from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from accounts.services import is_old_enough, record_consent

from .models import Gym, GymRole, new_invite_code

User = get_user_model()

Role = GymRole.Role
Status = GymRole.Status


class JoinRefused(Exception):
    """Raised when a person may not ask to join; the message is shown to them."""


# --- Members joining ------------------------------------------------------------


def find_open_invite(code: str) -> Gym | None:
    """The gym for an invite code, or None if the code is wrong or switched off."""
    return Gym.objects.filter(invite_code=code, invite_enabled=True).first()


def open_member_role(user, gym) -> GymRole | None:
    """The person's pending or active member role at this gym, if any."""
    return (
        GymRole.objects.filter(user=user, gym=gym, role=Role.MEMBER)
        .exclude(status=Status.ENDED)
        .first()
    )


@transaction.atomic
def request_to_join(user, gym) -> GymRole:
    """
    The person agreed to the consent screen on the gym's invite link: record
    the consent and add them to the gym's pending list (PRD section 3, steps
    4-5). Both happen together or not at all (transaction.atomic), so there is
    never a pending member without a stored consent.
    """
    existing = open_member_role(user, gym)
    if existing:
        return existing  # double tap or reopened link: nothing new to do
    if not is_old_enough(user):
        raise JoinRefused(
            "Members under 18 can't join during the pilot. Please talk to the front desk."
        )
    record_consent(user)
    return GymRole.objects.create(user=user, gym=gym, role=Role.MEMBER, status=Status.PENDING)


@transaction.atomic
def end_member_role(role: GymRole) -> GymRole:
    """
    PRD section 7, "member leaves the gym": the owner ends the member role.
    The trainer assignment ends too, so if the person rejoins later the old
    trainer doesn't silently get their workouts back. Nothing is deleted: the
    person keeps sessions and programs, the gym keeps memberships and payments.
    (The import is here because training already imports gyms.)
    """
    from training.models import TrainerAssignment

    now = timezone.now()
    role.status = Status.ENDED
    role.ended_at = now
    role.save()
    TrainerAssignment.objects.filter(member=role.user, gym=role.gym, ended_at__isnull=True).update(ended_at=now)
    return role


# --- Owner: approvals (O5) -----------------------------------------------------------


def pending_members(gym):
    return (
        GymRole.objects.filter(gym=gym, role=Role.MEMBER, status=Status.PENDING)
        .select_related("user")
        .order_by("created_at")
    )


def approve_member(role: GymRole) -> GymRole:
    # Later features add the plan, dates (O2) and trainer (O7) chosen here.
    role.status = Status.ACTIVE
    role.started_at = timezone.now()
    role.save()
    return role


def reject_member(role: GymRole) -> None:
    # PRD section 3: "A rejected request removes only the link to the gym.
    # The person's account stays." Deleting the pending row does exactly that;
    # the User and their Consent records are untouched.
    role.delete()


# --- Owner: invite link ----------------------------------------------------------------


def set_invite_enabled(gym: Gym, enabled: bool) -> Gym:
    gym.invite_enabled = enabled
    gym.save(update_fields=["invite_enabled"])
    return gym


def regenerate_invite_code(gym: Gym) -> Gym:
    # Every link shared so far stops working at once; people already on the
    # pending list stay there.
    gym.invite_code = new_invite_code()
    gym.save(update_fields=["invite_code"])
    return gym


# --- Owner: trainers ------------------------------------------------------------------------


@dataclass
class TrainerInvite:
    user: User
    role: GymRole
    needs_password: bool  # True: email a "set your password" link
    resent: bool  # True: they were already invited and the email goes again


class AlreadyTrainer(Exception):
    pass


def trainers(gym):
    return (
        GymRole.objects.filter(gym=gym, role=Role.TRAINER, status=Status.ACTIVE)
        .select_related("user")
        .order_by("user__name")
    )


@transaction.atomic
def invite_trainer(gym: Gym, name: str, email: str) -> TrainerInvite:
    """
    PRD section 3, step 2: "The owner adds trainers by email. Each trainer
    gets an invite email to set a password."

    A new person gets an account with no usable password; the email link lets
    them choose one. Someone who already has an account (say, a member who
    becomes a trainer) just gets the trainer role and a "you've been added"
    email. Adding an invited trainer who never set a password sends the link
    again, which is how the owner resends an invite.
    """
    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        user = User.objects.create_user(email=email, password=None, name=name)
        # create_user(password=None) stores an unusable password: nobody can
        # log in as this person until they set one through the email link.

    role = GymRole.objects.filter(user=user, gym=gym, role=Role.TRAINER, status=Status.ACTIVE).first()
    resent = False
    if role:
        if user.has_usable_password():
            raise AlreadyTrainer(f"{user.name} is already a trainer here.")
        resent = True
    else:
        role = GymRole.objects.create(user=user, gym=gym, role=Role.TRAINER, status=Status.ACTIVE)

    return TrainerInvite(
        user=user, role=role, needs_password=not user.has_usable_password(), resent=resent
    )
