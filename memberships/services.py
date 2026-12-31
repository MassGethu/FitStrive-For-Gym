"""
Business rules for the owner side (PRD O1-O6, O8, O9). Views call these and
stay thin.

"A member's status" means the status of their *current* membership: the one
that ends last. A member who has already renewed is active even though their
old membership is about to end, so they don't show up on the expiring list.

Lists are worked out in Python over the gym's members rather than in one
clever SQL query. A pilot gym has tens to a few hundred members, so this is
fast enough and much easier to read and test. Revisit if a gym grows past a
few thousand members.
"""

import datetime
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Max, Q, Sum
from django.utils import timezone

from gyms import services as gym_services
from core.permissions import clients_of, owner_activity
from gyms.models import GymRole
from training import services as training_services

from .models import EXPIRING_DAYS, Membership, MembershipPlan, NudgeTap, Payment, Status, status_for

User = get_user_model()

# PRD O6: "those expired within the last 30 days".
RECENTLY_EXPIRED_DAYS = 30
NO_MEMBERSHIP = "none"  # filter value for members who have no membership yet


# --- Plans (O1) --------------------------------------------------------------------------


def plans(gym):
    return MembershipPlan.objects.filter(gym=gym)


def open_plans(gym):
    """Plans that can be chosen for a new membership: not archived."""
    return plans(gym).filter(archived=False)


def set_plan_archived(plan: MembershipPlan, archived: bool) -> MembershipPlan:
    plan.archived = archived
    plan.save(update_fields=["archived"])
    return plan


# --- Members and their status (O2, O8, O9) ----------------------------------------------


@dataclass
class MemberRow:
    user: User
    current_end: datetime.date | None  # end date of their latest membership
    trainer_name: str = ""  # O9: their current trainer, if any
    # O9: last workout date and sessions this week, and nothing else about
    # their workouts (PRD section 7). From core.permissions.owner_activity.
    last_workout: datetime.date | None = None
    sessions_this_week: int = 0

    @property
    def status(self) -> str:
        return status_for(self.current_end) if self.current_end else NO_MEMBERSHIP

    @property
    def days_left(self) -> int | None:
        if self.current_end is None:
            return None
        return (self.current_end - timezone.localdate()).days


def members(gym):
    """
    People with an active member role at this gym, each with the end date of
    their latest membership here. A member who left (role ended) or is still
    pending isn't in it, so the owner can't open or nudge them.
    """
    return (
        User.objects.filter(
            gym_roles__gym=gym,
            gym_roles__role=GymRole.Role.MEMBER,
            gym_roles__status=GymRole.Status.ACTIVE,
        )
        .annotate(current_end=Max("memberships__end_date", filter=Q(memberships__gym=gym)))
        .order_by("name")
    )


def member_rows(gym, query: str = "", status: str = "", trainer=None) -> list[MemberRow]:
    """
    O9: search by name or phone, and optionally keep one status or one
    trainer's clients (the O8 counts on the owner home link here).
    """
    people = members(gym)
    if trainer is not None:
        people = people.filter(pk__in=clients_of(trainer, gym))
    query = query.strip()
    if query:
        digits = "".join(ch for ch in query if ch.isdigit())
        match = Q(name__icontains=query)
        if digits:
            match |= Q(phone__contains=digits)
        people = people.filter(match)
    trainer_names = training_services.trainer_names_by_member(gym)
    activity = owner_activity(gym)
    rows = [
        MemberRow(
            user=u,
            current_end=u.current_end,
            trainer_name=trainer_names.get(u.pk, ""),
            last_workout=activity.get(u.pk, {}).get("last"),
            sessions_this_week=activity.get(u.pk, {}).get("this_week", 0),
        )
        for u in people
    ]
    if status:
        rows = [row for row in rows if row.status == status]
    return rows


def counts(gym) -> dict:
    """O8: the numbers on the owner home."""
    tally = {Status.ACTIVE: 0, Status.EXPIRING: 0, Status.EXPIRED: 0, NO_MEMBERSHIP: 0}
    for row in member_rows(gym):
        tally[row.status] += 1
    return {
        "active": tally[Status.ACTIVE],
        "expiring": tally[Status.EXPIRING],
        "expired": tally[Status.EXPIRED],
        "no_membership": tally[NO_MEMBERSHIP],
        "pending": gym_services.pending_requests(gym).count(),
    }


def memberships_of(user, gym):
    """A member's memberships at this gym, newest first, with what's been paid."""
    return (
        Membership.objects.filter(user=user, gym=gym)
        .select_related("plan")
        .annotate(paid=Sum("payments__amount"))
        # Explicit: Django ignores Meta.ordering in queries with an aggregate
        # like Sum, and current_membership() relies on this order.
        .order_by("-end_date", "-pk")
    )


def current_membership(user, gym) -> Membership | None:
    return memberships_of(user, gym).first()


# --- New memberships, approvals and renewals (O2, O3, O5) --------------------------------


def create_membership(user, gym, plan, start_date, end_date=None) -> Membership:
    """O2: the end date comes from the plan's duration unless the owner set one."""
    return Membership.objects.create(
        user=user,
        gym=gym,
        plan=plan,
        start_date=start_date,
        end_date=end_date or plan.end_date_from(start_date),
        price=plan.price,
    )


@transaction.atomic
def approve_with_membership(role: GymRole, plan, start_date, end_date=None, trainer=None) -> Membership:
    """
    O5: approve a pending member and attach their plan, dates and optional
    trainer in one go. All of it happens or none does, so there's never an
    approved member who silently has no membership because a later step failed.
    """
    gym_services.approve_member(role)
    membership = create_membership(role.user, role.gym, plan, start_date, end_date)
    if trainer is not None:
        training_services.assign_trainer(role.user, role.gym, trainer)
    return membership


def renewal_start(user, gym, today: datetime.date | None = None) -> datetime.date:
    """
    O3: a renewal starts the day after the current membership ends, or today
    if it has already expired (or there is none).
    """
    today = today or timezone.localdate()
    current = current_membership(user, gym)
    if current and current.end_date >= today:
        return current.end_date + datetime.timedelta(days=1)
    return today


# --- Payments (O4) -------------------------------------------------------------------------


def paid_total(membership: Membership) -> Decimal:
    return membership.payments.aggregate(total=Sum("amount"))["total"] or Decimal("0")


def balance(membership: Membership) -> Decimal:
    """What's still owed against the price. Never below zero (overpaying is allowed)."""
    return max(membership.price - paid_total(membership), Decimal("0"))


def record_payment(membership: Membership, amount, paid_on, mode, note="") -> Payment:
    return Payment.objects.create(
        membership=membership, amount=amount, paid_on=paid_on, mode=mode, note=note
    )


# --- Expiring list and the WhatsApp nudge (O6) ------------------------------------------------


@dataclass
class ExpiringRow:
    membership: Membership

    @property
    def user(self):
        return self.membership.user

    @property
    def status(self):
        return self.membership.status

    @property
    def days_left(self):
        return self.membership.days_left


def expiring_list(gym, today: datetime.date | None = None) -> list[ExpiringRow]:
    """
    O6: members whose current membership ends within 7 days, then those whose
    membership ended in the last 30 days. Soonest-to-end first, so the people
    the owner can still catch in time are at the top.
    """
    today = today or timezone.localdate()
    oldest = today - datetime.timedelta(days=RECENTLY_EXPIRED_DAYS)
    rows = []
    for person in members(gym):
        end = person.current_end
        if end is None or end < oldest or status_for(end, today) == Status.ACTIVE:
            continue
        rows.append(ExpiringRow(membership=current_membership(person, gym)))
    # Expiring (end >= today) first, soonest first; then expired, most recent first.
    return sorted(
        rows,
        key=lambda r: (r.membership.end_date < today, abs((r.membership.end_date - today).days)),
    )


# --- Renewals ahead (O10) ------------------------------------------------------------------

RENEWAL_WEEKS = 8
RENEWALS_FOR_CHART = 8  # with fewer than this, a list of names says more than bars


def renewals_ahead(gym, today: datetime.date | None = None) -> dict:
    """
    O10: whose current membership ends in each of the next 8 weeks. Someone
    who has already renewed is counted where their *new* membership ends.

    The first week is everyone with 7 days or fewer left, so its bar always
    matches the "Expiring this week" number above it. A gym with only a few
    memberships gets `soonest`, the next five to end, instead of `weeks`.
    """
    today = today or timezone.localdate()
    people = [p for p in members(gym) if p.current_end and p.current_end >= today]
    current = {}
    # Oldest first, so what's left per person is the one ending last: their current one.
    for m in Membership.objects.filter(gym=gym, user__in=people).select_related("user", "gym").order_by("end_date", "pk"):
        current[m.user_id] = ExpiringRow(membership=m)
    rows = sorted(current.values(), key=lambda r: (r.membership.end_date, r.user.name))

    weeks = [[] for _ in range(RENEWAL_WEEKS)]
    for row in rows:
        days = (row.membership.end_date - today).days
        week = 0 if days <= EXPIRING_DAYS else (days - 1) // 7
        if week < RENEWAL_WEEKS:
            weeks[week].append(row)
    total = sum(len(w) for w in weeks)
    if total < RENEWALS_FOR_CHART:
        return {"weeks": [], "total": total, "soonest": rows[:5]}

    top = max(len(w) for w in weeks)
    busiest = next(i for i, w in enumerate(weeks) if len(w) == top)  # opened first: it's what the chart is for
    result = []
    for i, week in enumerate(weeks):
        start = today + datetime.timedelta(days=7 * i + 1 if i else 0)
        end = today + datetime.timedelta(days=7 * i + 7)
        first = f"{start.day}" if start.month == end.month else f"{start:%-d %b}"
        when = f"{first} to {end:%-d %b}" if i else "in the next 7 days"
        result.append({
            "start": start, "when": when, "label": when if i else "Next 7 days", "rows": week,
            "height": round(100 * len(week) / max(top, 4)),  # one or two people never fill the chart
            "chosen": i == busiest,
        })
    return {"weeks": result, "total": total, "soonest": []}


def whatsapp_number(phone: str) -> str:
    """
    wa.me wants the number in international form, digits only. Phones at
    signup are 10-15 digits, optionally with "+". A plain 10-digit number is
    an Indian mobile, so it gets the 91 country code.
    """
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    return digits


def renewal_message(membership: Membership) -> str:
    first_name = membership.user.get_short_name()
    gym = membership.gym.name
    when = membership.end_date.strftime("%-d %b")
    if membership.end_date < timezone.localdate():
        return (
            f"Hi {first_name}, your {gym} membership ended on {when}. "
            f"Would you like to renew? Reply here and we'll set it up."
        )
    return (
        f"Hi {first_name}, your {gym} membership ends on {when}. "
        f"Would you like to renew? Reply here and we'll set it up."
    )


def whatsapp_url(membership: Membership) -> str | None:
    """The wa.me link with the member's number and the renewal message, or None with no phone."""
    number = whatsapp_number(membership.user.phone or "")
    if not number:
        return None
    return f"https://wa.me/{number}?text={quote(renewal_message(membership))}"


def record_nudge(membership: Membership, owner) -> NudgeTap:
    """Counts the tap for S3 (PRD section 1)."""
    return NudgeTap.objects.create(membership=membership, tapped_by=owner)
