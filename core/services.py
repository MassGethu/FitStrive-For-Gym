"""
The pilot numbers (PRD section 1), for the developer's internal page.

    S1  members logging at least 2 workouts in week 2       target: 50% or more
    S2  trainers assigning a program without help            target: every trainer, at least once
    S3  owner using the expiring list (WhatsApp taps)        target: at least once
    S4  rethink trigger: fewer than 3 members still logging in week 2

Pilot weeks are 7-day blocks from settings.PILOT_START (Dec 20 is a Sunday,
so week 1 is Sun 20 - Sat 26 Dec), not calendar weeks.

Everything here is counts. Workout data is read only through
core.permissions.pilot_activity (AGENTS.md rule 2).
"""

import datetime
from dataclasses import dataclass, field
from urllib.parse import quote

from django.conf import settings
from django.db.models import Count, F, Q

from gyms.models import GymRole
from memberships.models import NudgeTap
from memberships.services import whatsapp_number
from training.models import MEMBER_MADE, Program
from workouts.models import WorkoutSession

from .permissions import pilot_activity

S1_TARGET = 0.5  # half of pilot members
S4_MINIMUM = 3   # fewer still logging than this in week 2 means rethink


@dataclass
class MemberLine:
    user: object
    status: str
    per_week: list  # sessions in pilot week 1, 2, ...
    total: int
    last: datetime.date | None


@dataclass
class TrainerLine:
    user: object
    programs: int
    on_behalf: int


@dataclass
class PilotReport:
    gym: object
    start: datetime.date
    today: datetime.date
    weeks: list  # (number, first day, last day)
    members: list = field(default_factory=list)
    trainers: list = field(default_factory=list)
    days: list = field(default_factory=list)  # (date, sessions), newest first
    taps: int = 0
    last_tap: datetime.datetime | None = None

    @property
    def week_two(self):
        return [m.per_week[1] for m in self.members] if len(self.weeks) > 1 else []

    @property
    def s1_count(self):
        return sum(1 for n in self.week_two if n >= 2)

    @property
    def s1_share(self):
        return self.s1_count / len(self.members) if self.members else 0

    @property
    def s1_met(self):
        return bool(self.members) and self.s1_share >= S1_TARGET

    @property
    def still_logging(self):
        return sum(1 for n in self.week_two if n >= 1)

    @property
    def s4_rethink(self):
        return self.still_logging < S4_MINIMUM

    @property
    def s2_count(self):
        return sum(1 for t in self.trainers if t.programs)

    @property
    def s2_met(self):
        return bool(self.trainers) and self.s2_count == len(self.trainers)

    @property
    def week_two_started(self):
        return len(self.weeks) > 1 and self.today >= self.weeks[1][1]

    @property
    def week_two_over(self):
        return len(self.weeks) > 1 and self.today > self.weeks[1][2]


def pilot_weeks(start, today, minimum=2):
    """7-day blocks from the start, up to the one holding today, at least `minimum` of them."""
    count = max(minimum, (today - start).days // 7 + 1)
    return [(n + 1, start + datetime.timedelta(days=7 * n), start + datetime.timedelta(days=7 * n + 6)) for n in range(count)]


def pilot_members(gym, start):
    """Everyone who was an approved member during the pilot: active now, or left after it began."""
    return (
        GymRole.objects.filter(gym=gym, role=GymRole.Role.MEMBER)
        .filter(Q(status=GymRole.Status.ACTIVE) | Q(status=GymRole.Status.ENDED, ended_at__date__gte=start))
        .select_related("user")
        .order_by("user__name")
    )


def pilot_report(gym, start, today) -> PilotReport:
    weeks = pilot_weeks(start, today)
    report = PilotReport(gym=gym, start=start, today=today, weeks=weeks)
    activity = pilot_activity(gym, start, weeks[-1][2])

    for role in pilot_members(gym, start):
        by_day = activity.get(role.user_id, {})
        per_week = [sum(n for d, n in by_day.items() if first <= d <= last) for _, first, last in weeks]
        report.members.append(
            MemberLine(
                user=role.user,
                status=role.get_status_display(),
                per_week=per_week,
                total=sum(per_week),
                last=max(by_day) if by_day else None,
            )
        )

    trainers = (
        GymRole.objects.filter(gym=gym, role=GymRole.Role.TRAINER, status=GymRole.Status.ACTIVE)
        .select_related("user")
        .order_by("user__name")
    )
    programs = dict(
        # S2 is about trainers: plans members made themselves don't count, also
        # when a trainer who trains here made one for themself.
        Program.objects.filter(gym=gym, created_at__date__gte=start)
        .exclude(MEMBER_MADE)
        .order_by().values("assigned_by").annotate(n=Count("pk")).values_list("assigned_by", "n")
    )
    # T8 sessions: logged_by is the member themself for their own workouts,
    # so "on behalf" means logged_by is someone else. Only a count per
    # trainer, nothing about the workout, so no permission helper is needed.
    on_behalf = dict(
        WorkoutSession.objects.filter(gym=gym, started_at__date__gte=start, logged_by__isnull=False)
        .exclude(logged_by=F("user"))
        .order_by().values("logged_by").annotate(n=Count("pk")).values_list("logged_by", "n")
    )
    report.trainers = [
        TrainerLine(user=r.user, programs=programs.get(r.user_id, 0), on_behalf=on_behalf.get(r.user_id, 0))
        for r in trainers
    ]

    per_day: dict = {}
    for by_day in activity.values():
        for d, n in by_day.items():
            per_day[d] = per_day.get(d, 0) + n
    report.days = sorted(per_day.items(), reverse=True)

    taps = NudgeTap.objects.filter(membership__gym=gym, tapped_at__date__gte=start)
    report.taps = taps.count()
    report.last_tap = taps.order_by("-tapped_at").values_list("tapped_at", flat=True).first()
    return report


# --- The public landing page ---------------------------------------------------------------


def landing_contact() -> dict:
    """
    Where "Bring it to your gym" goes: a WhatsApp chat and an email draft, each
    with the message already started. The owner fills in the blanks and sends
    it from their own phone, so we store nothing about them.
    """
    message = "Hi, I'd like FitStrive for my gym.\n\nMy name: \nGym and city: \nRoughly how many members: "
    contact = {}
    if number := whatsapp_number(settings.LANDING_WHATSAPP):
        contact["whatsapp"] = f"https://wa.me/{number}?text={quote(message)}"
    if settings.LANDING_EMAIL:
        # Email apps want %20 and CRLF line breaks (RFC 6068), which quote() gives us.
        body = quote(message.replace("\n", "\r\n"))
        contact["email"] = f"mailto:{settings.LANDING_EMAIL}?subject={quote('FitStrive for my gym')}&body={body}"
    return contact
