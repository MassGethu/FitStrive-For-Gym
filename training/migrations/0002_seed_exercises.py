"""
The seeded exercise library (PRD T1: "about 80 seeded gym exercises").

It lives in a data migration so every database (local, test, production)
gets exactly the same list. To change it later, add a new migration; never
edit this one, because databases that already ran it won't run it again.
The list is copied here rather than imported, so later code changes can't
change what this migration does.
"""

from django.db import migrations

EXERCISES = [
    # name, muscle_group, equipment
    # Chest
    ("Barbell bench press", "chest", "barbell"),
    ("Incline barbell bench press", "chest", "barbell"),
    ("Decline barbell bench press", "chest", "barbell"),
    ("Dumbbell bench press", "chest", "dumbbell"),
    ("Incline dumbbell press", "chest", "dumbbell"),
    ("Dumbbell fly", "chest", "dumbbell"),
    ("Machine chest press", "chest", "machine"),
    ("Pec deck", "chest", "machine"),
    ("Cable crossover", "chest", "cable"),
    ("Push-up", "chest", "bodyweight"),
    ("Chest dip", "chest", "bodyweight"),
    # Back
    ("Deadlift", "back", "barbell"),
    ("Barbell row", "back", "barbell"),
    ("T-bar row", "back", "barbell"),
    ("One-arm dumbbell row", "back", "dumbbell"),
    ("Lat pulldown", "back", "cable"),
    ("Close-grip lat pulldown", "back", "cable"),
    ("Seated cable row", "back", "cable"),
    ("Straight-arm pulldown", "back", "cable"),
    ("Machine row", "back", "machine"),
    ("Pull-up", "back", "bodyweight"),
    ("Chin-up", "back", "bodyweight"),
    ("Assisted pull-up", "back", "machine"),
    ("Back extension", "back", "bodyweight"),
    # Shoulders
    ("Overhead press", "shoulders", "barbell"),
    ("Seated dumbbell shoulder press", "shoulders", "dumbbell"),
    ("Arnold press", "shoulders", "dumbbell"),
    ("Machine shoulder press", "shoulders", "machine"),
    ("Dumbbell lateral raise", "shoulders", "dumbbell"),
    ("Cable lateral raise", "shoulders", "cable"),
    ("Dumbbell front raise", "shoulders", "dumbbell"),
    ("Reverse pec deck", "shoulders", "machine"),
    ("Face pull", "shoulders", "cable"),
    ("Barbell upright row", "shoulders", "barbell"),
    ("Barbell shrug", "shoulders", "barbell"),
    ("Dumbbell shrug", "shoulders", "dumbbell"),
    # Biceps
    ("Barbell curl", "biceps", "barbell"),
    ("EZ-bar curl", "biceps", "barbell"),
    ("Dumbbell curl", "biceps", "dumbbell"),
    ("Hammer curl", "biceps", "dumbbell"),
    ("Incline dumbbell curl", "biceps", "dumbbell"),
    ("Preacher curl", "biceps", "machine"),
    ("Cable curl", "biceps", "cable"),
    ("Concentration curl", "biceps", "dumbbell"),
    # Triceps
    ("Triceps pushdown", "triceps", "cable"),
    ("Rope pushdown", "triceps", "cable"),
    ("Overhead cable triceps extension", "triceps", "cable"),
    ("Skull crusher", "triceps", "barbell"),
    ("Close-grip bench press", "triceps", "barbell"),
    ("Dumbbell overhead triceps extension", "triceps", "dumbbell"),
    ("Bench dip", "triceps", "bodyweight"),
    ("Triceps dip", "triceps", "bodyweight"),
    # Quads
    ("Back squat", "quads", "barbell"),
    ("Front squat", "quads", "barbell"),
    ("Goblet squat", "quads", "dumbbell"),
    ("Leg press", "quads", "machine"),
    ("Hack squat", "quads", "machine"),
    ("Leg extension", "quads", "machine"),
    ("Walking lunge", "quads", "dumbbell"),
    ("Bulgarian split squat", "quads", "dumbbell"),
    ("Step-up", "quads", "dumbbell"),
    ("Smith machine squat", "quads", "machine"),
    # Hamstrings
    ("Romanian deadlift", "hamstrings", "barbell"),
    ("Dumbbell Romanian deadlift", "hamstrings", "dumbbell"),
    ("Lying leg curl", "hamstrings", "machine"),
    ("Seated leg curl", "hamstrings", "machine"),
    ("Good morning", "hamstrings", "barbell"),
    # Glutes
    ("Hip thrust", "glutes", "barbell"),
    ("Glute bridge", "glutes", "bodyweight"),
    ("Cable kickback", "glutes", "cable"),
    ("Hip abduction machine", "glutes", "machine"),
    ("Sumo deadlift", "glutes", "barbell"),
    # Calves
    ("Standing calf raise", "calves", "machine"),
    ("Seated calf raise", "calves", "machine"),
    ("Leg press calf raise", "calves", "machine"),
    # Core
    ("Plank", "core", "bodyweight"),
    ("Side plank", "core", "bodyweight"),
    ("Crunch", "core", "bodyweight"),
    ("Hanging leg raise", "core", "bodyweight"),
    ("Cable crunch", "core", "cable"),
    ("Russian twist", "core", "bodyweight"),
    ("Ab wheel rollout", "core", "other"),
    # Full body
    ("Kettlebell swing", "full_body", "kettlebell"),
    ("Burpee", "full_body", "bodyweight"),
    ("Farmer's walk", "full_body", "dumbbell"),
    # Cardio
    ("Treadmill", "cardio", "machine"),
    ("Stationary bike", "cardio", "machine"),
    ("Rowing machine", "cardio", "machine"),
    ("Cross trainer", "cardio", "machine"),
    ("Skipping rope", "cardio", "other"),
]


def seed(apps, schema_editor):
    Exercise = apps.get_model("training", "Exercise")
    Exercise.objects.bulk_create(
        [Exercise(name=n, muscle_group=m, equipment=e, gym=None) for n, m, e in EXERCISES]
    )


def unseed(apps, schema_editor):
    Exercise = apps.get_model("training", "Exercise")
    Exercise.objects.filter(gym__isnull=True, name__in=[n for n, _, _ in EXERCISES]).delete()


class Migration(migrations.Migration):
    dependencies = [("training", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
