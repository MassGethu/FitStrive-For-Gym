"""
Business rules for joining a gym, approvals, the two invite links (members and
trainers) and removing people (PRD section 3, O5). Views call these and stay thin.
"""

from django.db import transaction
from django.utils import timezone

from accounts import consent
from accounts.services import is_old_enough, record_consent

from .models import Gym, GymRole, new_invite_code

Role = GymRole.Role
Status = GymRole.Status

# Which Gym fields hold each role's link. The link decides the role someone asks
# for; there is no link for owners.
LINK_FIELDS = {
    Role.MEMBER: ("invite_code", "invite_enabled"),
    Role.TRAINER: ("trainer_invite_code", "trainer_invite_enabled"),
}


class JoinRefused(Exception):
    """Raised when a person may not ask to join; the message is shown to them."""


# --- Joining ----------------------------------------------------------------------


def find_open_invite(code: str, role=Role.MEMBER) -> Gym | None:
    """
    The gym for this role's invite code, or None if the code is wrong or
    switched off. A member code never opens the trainer page, or the reverse.
    """
    code_field, enabled_field = LINK_FIELDS[role]
    return Gym.objects.filter(**{code_field: code, enabled_field: True}).first()


def open_role(user, gym, role=Role.MEMBER) -> GymRole | None:
    """The person's pending or active role of this kind at this gym, if any."""
    return GymRole.objects.filter(user=user, gym=gym, role=role).exclude(status=Status.ENDED).first()


@transaction.atomic
def request_to_join(user, gym, role=Role.MEMBER) -> GymRole:
    """
    The person agreed to the consent screen on one of the gym's invite links:
    record the consent and add them to the gym's pending list (PRD section 3,
    steps 2 and 4-5). Both happen together or not at all (transaction.atomic),
    so there is never a pending person without a stored consent.
    """
    existing = open_role(user, gym, role)
    if existing:
        return existing  # double tap or reopened link: nothing new to do
    if not is_old_enough(user):
        raise JoinRefused("People under 18 can't join during the pilot. Please talk to the front desk.")
    record_consent(user, consent.version_for(role))
    return GymRole.objects.create(user=user, gym=gym, role=role, status=Status.PENDING)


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


@transaction.atomic
def end_trainer_role(role: GymRole) -> GymRole:
    """
    The owner removes a trainer. Access already needs an active trainer role
    (core.permissions.live_assignments), so ending the role cuts it at once.
    Their assignments end too: approving them again later must not silently
    bring their old clients back. Members keep their programs, comments and
    reactions, and any member role this person has is untouched.
    """
    from training.models import TrainerAssignment

    now = timezone.now()
    role.status = Status.ENDED
    role.ended_at = now
    role.save()
    TrainerAssignment.objects.filter(trainer=role.user, gym=role.gym, ended_at__isnull=True).update(ended_at=now)
    return role


# --- Owner: approvals (O5) -----------------------------------------------------------


def pending_requests(gym):
    """Everyone waiting at this gym, members and trainers, oldest first."""
    return (
        GymRole.objects.filter(gym=gym, role__in=LINK_FIELDS, status=Status.PENDING)
        .select_related("user")
        .order_by("created_at")
    )


def pending_members(gym):
    return pending_requests(gym).filter(role=Role.MEMBER)


def pending_trainers(gym):
    return pending_requests(gym).filter(role=Role.TRAINER)


def approve_trainer(role: GymRole) -> GymRole:
    """They can open the trainer pages now, but see no member until the owner assigns one (O7)."""
    role.status = Status.ACTIVE
    role.save()  # GymRole.save() fills in started_at
    return role


def approve_member(role: GymRole) -> GymRole:
    # Later features add the plan, dates (O2) and trainer (O7) chosen here.
    role.status = Status.ACTIVE
    role.started_at = timezone.now()
    role.save()
    return role


def reject_request(role: GymRole) -> None:
    # PRD section 3: "A rejected request removes only the link to the gym.
    # The person's account stays." Deleting the pending row does exactly that;
    # the User and their Consent records are untouched.
    role.delete()


# --- Owner: the invite links --------------------------------------------------------------


def set_invite_enabled(gym: Gym, enabled: bool, role=Role.MEMBER) -> Gym:
    _, enabled_field = LINK_FIELDS[role]
    setattr(gym, enabled_field, enabled)
    gym.save(update_fields=[enabled_field])
    return gym


def regenerate_invite_code(gym: Gym, role=Role.MEMBER) -> Gym:
    # Every copy of this link shared so far stops working at once; people
    # already on the pending list stay there. The other link isn't touched.
    code_field, _ = LINK_FIELDS[role]
    setattr(gym, code_field, new_invite_code())
    gym.save(update_fields=[code_field])
    return gym


# --- Owner: trainers ------------------------------------------------------------------------


def trainers(gym):
    return (
        GymRole.objects.filter(gym=gym, role=Role.TRAINER, status=Status.ACTIVE)
        .select_related("user")
        .order_by("user__name")
    )
