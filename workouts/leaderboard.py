"""
M14: the gym's opt-in FitScore leaderboard.

Nobody is on it unless they join, and only people on it can see it. Who counts
is decided in core/permissions.py. This module works out their scores and
passes on only what the join screen promises: name, score, rank and planned
days. Pages get a Row, never the whole Standing, so a template can't show
someone's bodyweight or lifts by mistake.
"""

from dataclasses import dataclass, field

from django.db import IntegrityError, transaction

from core.permissions import leaderboard_visible_to, live_leaderboard_entries

from .models import LeaderboardEntry
from .standing import standing

OPENS_AT = 5  # a ranking of two or three people says "you're last" more than anything else
ROWS_SHOWN = 10  # nobody below this is named; they see their own place privately


class NameTaken(Exception):
    """Someone on this leaderboard already uses that name."""


@dataclass(frozen=True)
class Row:
    place: int
    name: str
    score: int
    rank: str
    days: int
    is_me: bool


@dataclass
class Board:
    entry: LeaderboardEntry  # the viewer's own
    ready: int = 0  # how many people have a score to show
    rows: list = field(default_factory=list)  # the top ten; empty until it opens
    mine: Row | None = None  # None if the viewer has no score right now
    opens_at: int = OPENS_AT

    @property
    def is_open(self) -> bool:
        return self.ready >= self.opens_at

    @property
    def below_the_list(self) -> bool:
        return self.is_open and self.mine is not None and self.mine not in self.rows


def entry_of(user, gym) -> LeaderboardEntry | None:
    return live_leaderboard_entries(gym).filter(user=user).first()


def can_join(where) -> bool:
    """
    `where` is their Standing. The rank must be revealed: two workouts say
    little. And the weight must be theirs: a guess is fine to look at alone,
    but not to rank people by.
    """
    return where.revealed and not where.weight_is_typical


def board(viewer, gym) -> Board | None:
    """The leaderboard as this person may see it, or None if they haven't joined."""
    entries = list(leaderboard_visible_to(viewer, gym))
    mine = next((e for e in entries if e.user_id == viewer.pk), None)
    if mine is None:
        return None
    found = [(e, standing(e.user)) for e in entries]
    # A score can go away again, if workouts are deleted or are too long ago.
    found = [(e, s) for e, s in found if can_join(s)]
    found.sort(key=lambda pair: (-pair[1].score.total, pair[0].name.lower()))
    totals = [s.score.total for _, s in found]
    rows = [
        # Equal scores share a place: index() finds the first one.
        Row(totals.index(s.score.total) + 1, e.name, s.score.total, s.rank, s.profile.days_per_week, e == mine)
        for e, s in found
    ]
    result = Board(mine, ready=len(rows), mine=next((r for r in rows if r.is_me), None))
    if result.is_open:
        result.rows = rows[:ROWS_SHOWN]
    return result


def join(user, gym, name) -> LeaderboardEntry:
    """Put them on the leaderboard, or change the name of someone already on it."""
    try:
        with transaction.atomic():
            # Rows of people who left the gym are never shown; don't let them hold a name.
            live = live_leaderboard_entries(gym)
            LeaderboardEntry.objects.filter(gym=gym).exclude(pk__in=live.values("pk")).delete()
            entry, _ = LeaderboardEntry.objects.update_or_create(user=user, gym=gym, defaults={"name": name})
            return entry
    except IntegrityError as error:
        # The database decides, so two people picking a name at once can't both get it.
        raise NameTaken from error


def leave(user, gym):
    LeaderboardEntry.objects.filter(user=user, gym=gym).delete()
