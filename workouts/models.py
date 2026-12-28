"""
Workout sessions and the sets logged in them (PRD M2-M4, section 8).

These belong to the person (AGENTS.md rule 1): `user` owns the session, and
`gym` only records where it happened. Reading them always goes through the
helpers in core/permissions.py (AGENTS.md rule 2).

Personal bests are not stored: they're worked out from SetLog when needed
(AGENTS.md rule 3).
"""

import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


class WorkoutSession(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="workout_sessions"
    )
    # Which program day this followed, if any. SET_NULL: editing or deleting a
    # program later never deletes a logged workout.
    program_day = models.ForeignKey(
        "training.ProgramDay", on_delete=models.SET_NULL, null=True, blank=True, related_name="sessions"
    )
    # Context only: where it happened. Null later means a home workout.
    gym = models.ForeignKey(
        "gyms.Gym", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # The name shown in history, copied at the time ("Day A · Legs" or
    # "Workout"), so renaming the program day later doesn't rewrite history.
    title = models.CharField(max_length=80)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField()
    # Who pressed Finish: the member, or later their trainer (T8).
    logged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    # True when the phone closed it after 12 hours without a Finish (M4).
    auto_closed = models.BooleanField(default=False)
    # M16: the member chose the lighter version. Never used to fill in the next
    # workout. For the member only: no trainer or owner page may show it, and
    # the feeling itself isn't stored.
    light = models.BooleanField(default=False)
    # M19: logged after the day it happened. The day is right but the time isn't
    # known, so pages show the date and "Added later" instead of a clock time.
    # db_default (here and on SetLog.drop) lets the version of the site that is
    # still live keep saving workouts between running the migration and deploying.
    added_later = models.BooleanField(default=False, db_default=False)
    # Made on the phone when the workout starts. Sending the same workout
    # twice (a retry after a dropped connection) finds this and doesn't
    # create a duplicate.
    client_id = models.UUIDField(default=uuid.uuid4)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "client_id"], name="one_session_per_client_id"),
            models.CheckConstraint(
                condition=models.Q(ended_at__gte=models.F("started_at")), name="session_ends_after_start"
            ),
        ]

    def __str__(self):
        return f"{self.user} · {self.title} · {self.started_at:%d %b %Y}"

    @property
    def duration_minutes(self) -> int:
        return round((self.ended_at - self.started_at).total_seconds() / 60)


class SetLog(models.Model):
    session = models.ForeignKey(WorkoutSession, on_delete=models.CASCADE, related_name="sets")
    # RESTRICT: see TargetBase.exercise in training/models.py.
    exercise = models.ForeignKey("training.Exercise", on_delete=models.RESTRICT, related_name="+")
    # Order of the exercise within the session, then the set number within it.
    position = models.PositiveSmallIntegerField()
    set_no = models.PositiveSmallIntegerField()
    reps = models.PositiveSmallIntegerField(validators=[MaxValueValidator(1000)])
    # Kilograms (AGENTS.md). Null for bodyweight sets.
    weight_kg = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(1000)],
    )
    # M20: done straight after the set before it, with less weight and no rest.
    # Never the first set of an exercise (services.renumber_sets).
    drop = models.BooleanField(default=False, db_default=False)

    class Meta:
        ordering = ["position", "set_no"]

    def __str__(self):
        weight = f" × {self.weight_kg} kg" if self.weight_kg is not None else ""
        return f"{self.exercise} {self.reps}{weight}"


class SessionComment(models.Model):
    """
    T7: a trainer's short note on a logged session, shown to the member on
    that session. One per trainer per session (the trainer can edit theirs).

    It belongs with the session, so the member keeps it after the trainer
    is reassigned or leaves (PRD section 7).
    """

    MAX_LENGTH = 280

    session = models.ForeignKey(WorkoutSession, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    # Kept so the member still sees who wrote it if the author's account goes.
    author_name = models.CharField(max_length=150)
    text = models.CharField(max_length=MAX_LENGTH)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["session", "author"], name="one_comment_per_trainer_per_session"),
        ]

    def __str__(self):
        return f"{self.author_name}: {self.text[:40]}"


class SessionReaction(models.Model):
    """
    T10: a trainer's one-tap reaction to a logged session. One per trainer per
    session; choosing another replaces it. Like a comment, it belongs with the
    session, so the member keeps it when the trainer changes.
    """

    class Kind(models.TextChoices):
        STRONG = "strong", "Strong"
        CLAP = "clap", "Well done"
        FIRE = "fire", "On fire"

    # The word is stored, not the emoji, so the picture can change later.
    EMOJI = {Kind.STRONG: "💪", Kind.CLAP: "👏", Kind.FIRE: "🔥"}

    session = models.ForeignKey(WorkoutSession, on_delete=models.CASCADE, related_name="reactions")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    # Kept so the member still sees who it was from if the author's account goes.
    author_name = models.CharField(max_length=150)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    # When this reaction was chosen: changing it counts as a new one.
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["session", "author"], name="one_reaction_per_trainer_per_session"),
        ]

    def __str__(self):
        return f"{self.author_name}: {self.get_kind_display()}"

    @property
    def emoji(self) -> str:
        return self.EMOJI[self.kind]


# --- FitScore settings (M13) -------------------------------------------------------------------


class ScoreProfile(models.Model):
    """
    What the FitScore needs that workouts can't tell it. The row exists only
    for people who changed something; everyone else gets the usual values from
    workouts/standing.py. The score itself is never stored
    (AGENTS.md rule 3): workouts/standing.py works it out from the logs.
    """

    class View(models.TextChoices):
        ASCENT = "ascent", "Ascent"
        BAR = "bar", "Loaded bar"

    # Two at least: with one planned day, turning up once a week would be full marks.
    MIN_DAYS, MAX_DAYS = 2, 6

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="score_profile")
    days_per_week = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(MIN_DAYS), MaxValueValidator(MAX_DAYS)]
    )
    view = models.CharField(max_length=10, choices=View.choices, default=View.ASCENT)
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.user}: {self.days_per_week} days a week"


class BodyWeight(models.Model):
    """
    The person's weight on one day. Dated, so losing fat while keeping your
    lifts shows as progress. Only they see it: no trainer or owner page reads it.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="body_weights")
    date = models.DateField(default=timezone.localdate)
    kg = models.DecimalField(
        max_digits=4, decimal_places=1, validators=[MinValueValidator(30), MaxValueValidator(300)]
    )

    class Meta:
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["user", "date"], name="one_body_weight_per_day")]

    def __str__(self):
        return f"{self.user} on {self.date:%d %b %Y}"


class LeaderboardEntry(models.Model):
    """
    M14: one person's choice to show their FitScore on one gym's leaderboard.
    No row means they aren't on it, so nobody is on it by default, and leaving
    deletes the row. The score isn't here: workouts/leaderboard.py works it out.

    Read entries through core.permissions (live_leaderboard_entries,
    leaderboard_visible_to). A row alone isn't enough to be shown.
    """

    # The wording on the join screen (leaderboard_join.html). Raise it if what
    # others can see ever changes: agreeing to one wording isn't agreeing to the next.
    CURRENT_TERMS = 1

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="leaderboard_entries")
    gym = models.ForeignKey("gyms.Gym", on_delete=models.CASCADE, related_name="leaderboard_entries")
    name = models.CharField("Name on the leaderboard", max_length=30)
    terms = models.PositiveSmallIntegerField(default=CURRENT_TERMS)
    joined_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "gym"], name="one_leaderboard_entry_per_gym"),
            # Lower(): "Asha" and "asha" would look like the same person.
            models.UniqueConstraint(Lower("name"), "gym", name="leaderboard_name_once_per_gym"),
        ]

    def __str__(self):
        return f"{self.name} at {self.gym}"
