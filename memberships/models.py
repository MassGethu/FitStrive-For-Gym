"""
Membership plans, memberships and payment records (PRD O1-O4, section 8).

These belong to the gym: they record what already happens at the front desk.
No money moves through the app, and nothing here is workout data.

Membership status (active / expiring / expired) is never stored: it is
worked out from the dates every time (AGENTS.md rule 3), so it can't go stale.
"""

import datetime

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

# PRD O2: "expiring (7 days or fewer left)".
EXPIRING_DAYS = 7

money = dict(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])


class MembershipPlan(models.Model):
    gym = models.ForeignKey("gyms.Gym", on_delete=models.CASCADE, related_name="plans")
    name = models.CharField(max_length=80)
    duration_days = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    price = models.DecimalField(**money)
    # O1: archived plans can't be picked for new memberships, but memberships
    # that already use one keep it. That's why plans are archived, never deleted.
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["archived", "duration_days", "name"]

    def __str__(self):
        return self.name

    def end_date_from(self, start: datetime.date) -> datetime.date:
        # The end date is the last day the member may train. A 30-day plan
        # starting 1 Dec covers 1-30 Dec, so it ends 29 days after the start.
        return start + datetime.timedelta(days=self.duration_days - 1)


class Status(models.TextChoices):
    ACTIVE = "active", "Active"
    EXPIRING = "expiring", "Expiring"
    EXPIRED = "expired", "Expired"


def status_for(end_date: datetime.date, today: datetime.date | None = None) -> Status:
    """O2: active, expiring (7 days or fewer left) or expired, from the end date."""
    today = today or timezone.localdate()
    days_left = (end_date - today).days
    if days_left < 0:
        return Status.EXPIRED
    if days_left <= EXPIRING_DAYS:
        return Status.EXPIRING
    return Status.ACTIVE


class Membership(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships"
    )
    gym = models.ForeignKey("gyms.Gym", on_delete=models.CASCADE, related_name="memberships")
    # PROTECT: a plan in use can't be deleted by accident (archive it instead).
    plan = models.ForeignKey(MembershipPlan, on_delete=models.PROTECT, related_name="memberships")
    start_date = models.DateField()
    end_date = models.DateField()
    # The plan's price when this membership was made. If the owner raises the
    # plan's price later, what this member owes doesn't change with it (O4:
    # "a membership shows paid vs plan price").
    price = models.DecimalField(**money)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-end_date", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")),
                name="membership_ends_on_or_after_start",
            )
        ]

    def __str__(self):
        return f"{self.user} · {self.plan} · {self.start_date} to {self.end_date}"

    @property
    def status(self) -> Status:
        return status_for(self.end_date)

    @property
    def days_left(self) -> int:
        return (self.end_date - timezone.localdate()).days


class Payment(models.Model):
    class Mode(models.TextChoices):
        CASH = "cash", "Cash"
        UPI = "upi", "UPI"
        CARD = "card", "Card"
        OTHER = "other", "Other"

    membership = models.ForeignKey(Membership, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(1)])
    paid_on = models.DateField(default=timezone.localdate)
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.CASH)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-paid_on", "-pk"]

    def __str__(self):
        return f"₹{self.amount} on {self.paid_on} ({self.get_mode_display()})"


class NudgeTap(models.Model):
    """
    One tap on the WhatsApp button in the expiring list. PRD section 1
    measures S3 ("owner using the expiring list to follow up") by counting
    these taps, so the button goes through the app once before opening wa.me.
    """

    membership = models.ForeignKey(Membership, on_delete=models.CASCADE, related_name="nudge_taps")
    tapped_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    tapped_at = models.DateTimeField(default=timezone.now)
