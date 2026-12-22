"""
Exercises, trainer templates, members' programs and trainer assignments
(PRD T1-T4, O7, section 8).

Two shapes of the same thing:

- Template -> TemplateDay -> TemplateExercise belongs to the *trainer*.
- Program  -> ProgramDay  -> ProgramExercise  belongs to the *member*.

Assigning a template copies it into a new Program (AGENTS.md rule 4), so the
two never share rows: editing one can't change the other. The day and target
fields are shared through two small abstract models, so they can't drift apart.
"""

from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, URLValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone

# --- Exercise library (T1) ------------------------------------------------------------------


YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


def validate_youtube(url):
    """Members tap this link, so a trainer can't send them to any other site with it."""
    if urlsplit(url).hostname not in YOUTUBE_HOSTS:
        raise ValidationError("Paste a YouTube link, for example https://www.youtube.com/watch?v=…")


class Exercise(models.Model):
    class Muscle(models.TextChoices):
        CHEST = "chest", "Chest"
        BACK = "back", "Back"
        SHOULDERS = "shoulders", "Shoulders"
        BICEPS = "biceps", "Biceps"
        TRICEPS = "triceps", "Triceps"
        QUADS = "quads", "Quads"
        HAMSTRINGS = "hamstrings", "Hamstrings"
        GLUTES = "glutes", "Glutes"
        CALVES = "calves", "Calves"
        CORE = "core", "Core"
        FULL_BODY = "full_body", "Full body"
        CARDIO = "cardio", "Cardio"

    class Equipment(models.TextChoices):
        BARBELL = "barbell", "Barbell"
        DUMBBELL = "dumbbell", "Dumbbell"
        MACHINE = "machine", "Machine"
        CABLE = "cable", "Cable"
        BODYWEIGHT = "bodyweight", "Bodyweight"
        KETTLEBELL = "kettlebell", "Kettlebell"
        BAND = "band", "Band"
        OTHER = "other", "Other"

    name = models.CharField(max_length=80)
    muscle_group = models.CharField(max_length=20, choices=Muscle.choices)
    equipment = models.CharField(max_length=20, choices=Equipment.choices)
    # A "how to" video. A plain link: nothing from YouTube loads on our pages.
    video_url = models.URLField(
        "YouTube link",
        blank=True,
        validators=[URLValidator(schemes=["http", "https"]), validate_youtube],
    )
    # Who sees it. Neither gym nor owner = the seeded library, for everyone.
    # gym = a custom exercise only this gym sees (T1). owner = private to one
    # member (M11). Never both. Read them through services.exercises_for.
    gym = models.ForeignKey(
        "gyms.Gym", on_delete=models.CASCADE, null=True, blank=True, related_name="exercises"
    )
    # CASCADE, never SET_NULL: an exercise with no owner and no gym counts as
    # seeded, so a deleted member's private exercises would appear for everyone.
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
        related_name="private_exercises",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["name"]
        constraints = [
            # Case-insensitive: "Bench press" and "bench press" are one exercise.
            models.UniqueConstraint(
                Lower("name"),
                condition=Q(gym__isnull=True, owner__isnull=True),
                name="unique_seeded_exercise_name",
            ),
            models.UniqueConstraint(Lower("name"), "gym", name="unique_custom_exercise_name_per_gym"),
            models.UniqueConstraint(Lower("name"), "owner", name="unique_private_exercise_name_per_owner"),
            models.CheckConstraint(
                condition=Q(gym__isnull=True) | Q(owner__isnull=True), name="exercise_gym_or_owner_not_both"
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def is_custom(self):
        return self.gym_id is not None

    @property
    def is_private(self):
        return self.owner_id is not None


# --- Shared shape of a day and of one exercise's targets -------------------------------------


class DayBase(models.Model):
    """One day of a repeating plan, such as "Day A · Push" (PRD section 5)."""

    name = models.CharField(max_length=60)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        abstract = True
        ordering = ["order", "pk"]

    def __str__(self):
        return self.name


class TargetBase(models.Model):
    """One exercise on a day, with target sets × reps × weight (weight optional)."""

    # RESTRICT, like PROTECT, refuses to delete an exercise that's in use. The
    # difference: deleting a member's account may take their private exercises
    # along, because everything that uses those is deleted with them.
    exercise = models.ForeignKey(Exercise, on_delete=models.RESTRICT, related_name="+")
    order = models.PositiveSmallIntegerField(default=0)
    target_sets = models.PositiveSmallIntegerField(
        default=3, validators=[MinValueValidator(1), MaxValueValidator(20)]
    )
    target_reps = models.PositiveSmallIntegerField(
        default=10, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    # Weights are always kilograms (AGENTS.md). Blank = bodyweight or "pick a weight".
    target_weight_kg = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)]
    )

    class Meta:
        abstract = True
        ordering = ["order", "pk"]

    def __str__(self):
        return f"{self.exercise} {self.target_sets}×{self.target_reps}"


# --- Templates: the trainer's (T2) ------------------------------------------------------------


class Template(models.Model):
    trainer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="templates"
    )
    # Where it was made, so its custom exercises make sense. Null leaves room
    # for independent trainers later (PRD section 11).
    gym = models.ForeignKey(
        "gyms.Gym", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    name = models.CharField(max_length=80)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.name


class TemplateDay(DayBase):
    template = models.ForeignKey(Template, on_delete=models.CASCADE, related_name="days")


class TemplateExercise(TargetBase):
    day = models.ForeignKey(TemplateDay, on_delete=models.CASCADE, related_name="items")


# --- Programs: the member's own copy (T3, T4) --------------------------------------------------


class Program(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    # The member. The program is theirs and stays theirs if they leave the gym
    # or change trainer (PRD section 7, AGENTS.md rule 1).
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="programs"
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # Only a note of where the copy came from. SET_NULL: deleting the template
    # later leaves every member's program untouched.
    source_template = models.ForeignKey(
        Template, on_delete=models.SET_NULL, null=True, blank=True, related_name="copies"
    )
    gym = models.ForeignKey(
        "gyms.Gym", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    name = models.CharField(max_length=80)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(default=timezone.now)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # T3: "A member has at most one active program."
            models.UniqueConstraint(
                fields=["user"], condition=Q(status="active"), name="one_active_program_per_member"
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.user})"

    @property
    def is_member_made(self):
        """M9-M12: made by the member, not given by a trainer. In queries: MEMBER_MADE."""
        return self.assigned_by_id is not None and self.assigned_by_id == self.user_id


# The same test as Program.is_member_made, for .filter(). For "not member-made"
# use .exclude(MEMBER_MADE), which keeps programs whose trainer's account is gone.
MEMBER_MADE = Q(assigned_by=F("user"))


class ProgramDay(DayBase):
    program = models.ForeignKey(Program, on_delete=models.CASCADE, related_name="days")


class ProgramExercise(TargetBase):
    day = models.ForeignKey(ProgramDay, on_delete=models.CASCADE, related_name="items")


# --- Trainer assignment (O7) ----------------------------------------------------------------------


class TrainerAssignment(models.Model):
    """
    "This trainer coaches this member at this gym", from started_at until
    ended_at. Access to workout data follows an open row (ended_at is null),
    checked through core/permissions.py (AGENTS.md rule 2). Rows are ended,
    never deleted, so the history of who coached whom stays.
    """

    trainer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="clients_assigned"
    )
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trainers_assigned"
    )
    gym = models.ForeignKey("gyms.Gym", on_delete=models.CASCADE, related_name="trainer_assignments")
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            # One current trainer per member per gym.
            models.UniqueConstraint(
                fields=["member", "gym"],
                condition=Q(ended_at__isnull=True),
                name="one_open_trainer_per_member_gym",
            )
        ]

    def __str__(self):
        return f"{self.trainer} → {self.member} at {self.gym}"
