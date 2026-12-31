"""
A gym, and the roles people hold at it (PRD sections 3 and 8).

The person-first rule: a gym never owns a person. GymRole is the link between
a User and a Gym, and ending it (status "ended") leaves the person's account
and data untouched.
"""

import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


def new_invite_code():
    # 8 random bytes -> 11 URL-safe characters. Too many combinations to guess,
    # short enough for a WhatsApp message or a QR code.
    return secrets.token_urlsafe(8)


class Gym(models.Model):
    name = models.CharField(max_length=120)
    invite_code = models.CharField(max_length=32, unique=True, default=new_invite_code)
    # The owner can switch the link off (PRD section 3, step 7). Regenerating
    # gives a new code, so old forwarded links stop working.
    invite_enabled = models.BooleanField(default=True)
    # Trainers have their own link, so a request says which way it came and
    # the owner can switch one link off without the other.
    trainer_invite_code = models.CharField(max_length=32, unique=True, default=new_invite_code)
    trainer_invite_enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class GymRole(models.Model):
    """
    One role a person holds at one gym. A person can have several at the same
    gym: an owner who also trains there has an owner role and a member role.
    """

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        TRAINER = "trainer", "Trainer"
        MEMBER = "member", "Member"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        ACTIVE = "active", "Active"
        ENDED = "ended", "Ended"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="gym_roles"
    )
    gym = models.ForeignKey(Gym, on_delete=models.CASCADE, related_name="roles")
    role = models.CharField(max_length=10, choices=Role.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(
        default=timezone.now, help_text="For a member, when they asked to join."
    )
    started_at = models.DateTimeField(null=True, blank=True, help_text="When it became active.")
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["gym", "role", "created_at"]
        constraints = [
            # At most one pending-or-active role of each kind per person per
            # gym. Ended roles are kept as history, so a member who left can
            # ask to join again and gets a new row.
            models.UniqueConstraint(
                fields=["user", "gym", "role"],
                condition=~Q(status="ended"),
                name="one_open_role_per_user_gym_role",
            ),
        ]

    def __str__(self):
        return f"{self.user.name} · {self.get_role_display()} at {self.gym} ({self.status})"

    def save(self, *args, **kwargs):
        # Keep the dates in step with the status, wherever the change comes
        # from (our services or Django admin).
        now = timezone.now()
        if self.status == self.Status.ACTIVE and self.started_at is None:
            self.started_at = now
        if self.status == self.Status.ENDED and self.ended_at is None:
            self.ended_at = now
        super().save(*args, **kwargs)
