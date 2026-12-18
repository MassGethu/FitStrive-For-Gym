"""
Gives every seeded exercise a "how to" video on YouTube (PRD T1).

Picked on Dec 18, 2026 by title and channel: the exact exercise rather than a
variation, a how-to rather than a highlight clip, and a channel known for
teaching. All were public that day. The name after each line is the channel.
The footage itself has not been watched by a trainer. To replace one, edit the exercise in Django
admin; no migration needed.
"""

from django.db import migrations

# (seeded exercise, YouTube video id)
VIDEOS = [
    ("Barbell bench press", "xFMElpKwhfs"),  # SET FOR SET
    ("Incline barbell bench press", "5kyLUGVq_pk"),  # Colossus Fitness
    ("Decline barbell bench press", "iVh4B5bJ5OI"),  # MyTraining App
    ("Dumbbell bench press", "DEuVNH1ZVOE"),  # Nuffield Health
    ("Incline dumbbell press", "awEEyL5zGvU"),  # Colossus Fitness
    ("Dumbbell fly", "QENKPHhQVi4"),  # Mind Pump TV
    ("Machine chest press", "n1Dyy3De1Rc"),  # Travis Tarrant
    ("Pec deck", "Dbly77Jgbo8"),  # Physique Development
    ("Cable crossover", "aoP0s_MjN-g"),  # Bodybuilding.com
    ("Push-up", "IODxDxX7oi4"),  # Calisthenicmovement
    ("Chest dip", "yN6Q1UI_xkE"),  # Jeff Nippard
    ("Deadlift", "XxWcirHIwVo"),  # Jeremy Ethier
    ("Barbell row", "vT2GjY_Umpw"),  # Gabriel Sey
    ("T-bar row", "j3Igk5nyZE4"),  # ScottHermanFitness
    ("One-arm dumbbell row", "PgpQ4-jHiq4"),  # Bodybuilding.com
    ("Lat pulldown", "AOpi-p0cJkc"),  # SilverSneakers
    ("Close-grip lat pulldown", "8hzVLzu-RJk"),  # nutritioneering
    ("Seated cable row", "oFtfkSElE0s"),  # Hammer Fitness
    ("Straight-arm pulldown", "70Ajji0V9vk"),  # Horton Barbell
    ("Machine row", "FU6YQawma2Q"),  # Colossus Fitness
    ("Pull-up", "piCcdG1SwkM"),  # Testosterone Nation
    ("Chin-up", "brhRXlOhsAM"),  # Buff Dudes Workouts
    ("Assisted pull-up", "y00_rMYk1Oc"),  # AMOFitnessTraining
    ("Back extension", "qtjJUWCnDyE"),  # Bodybuilding.com
    ("Overhead press", "nNMR9fRGRjQ"),  # Barbell Logic
    ("Seated dumbbell shoulder press", "lfb3ffbrd4Q"),  # Buff Dudes Workouts
    ("Arnold press", "3VZGReJoRAM"),  # Colossus Fitness
    ("Machine shoulder press", "c3Z8NXdcvEs"),  # Travis Tarrant
    ("Dumbbell lateral raise", "3VcKaXpzqRo"),  # ScottHermanFitness
    ("Cable lateral raise", "eihMRam0P2Q"),  # Hammer Fitness
    ("Dumbbell front raise", "qmFQTDYwpsg"),  # Colossus Fitness
    ("Reverse pec deck", "5OI1CFf1oc8"),  # Jack Cooper
    ("Face pull", "jBY9Zdv600I"),  # Testosterone Nation
    ("Barbell upright row", "v7nsz05s9oM"),  # MuscleWiki
    ("Barbell shrug", "9xGqgGFAtiM"),  # Bodybuilding.com
    ("Dumbbell shrug", "qvvJUKq7_sU"),  # Buff Dudes Workouts
    ("Barbell curl", "QZEqB6wUPxQ"),  # ScottHermanFitness
    ("EZ-bar curl", "S_i3SEVgKWU"),  # Bodybuilding.com
    ("Dumbbell curl", "ykJmrZ5v0Oo"),  # Howcast
    ("Hammer curl", "zC3nLlEvin4"),  # ScottHermanFitness
    ("Incline dumbbell curl", "PAnypqTfEuU"),  # Colossus Fitness
    ("Preacher curl", "vngli9UR6Hw"),  # Jim Stoppani, PhD
    ("Cable curl", "pEVXvlVKm80"),  # Hammer Fitness
    ("Concentration curl", "0AUGkch3tzc"),  # Howcast
    ("Triceps pushdown", "E-cV_8XCw1o"),  # Rob Riches
    ("Rope pushdown", "K--j4Qh9d2s"),  # Germain Craddock's EVA
    ("Overhead cable triceps extension", "AUsSlsBu5eg"),  # Champion Method
    ("Skull crusher", "d_KZxkY_0cM"),  # ScottHermanFitness
    ("Close-grip bench press", "UYJsFzqdgK4"),  # ScottHermanFitness
    ("Dumbbell overhead triceps extension", "-Vyt2QdsR7E"),  # ScottHermanFitness
    ("Bench dip", "c3ZGl4pAwZ4"),  # ScottHermanFitness
    ("Triceps dip", "hsEKg3M45dc"),  # MuscleWiki
    ("Back squat", "gcNh17Ckjgg"),  # Jeremy Ethier
    ("Front squat", "tW2H0Ib_hQw"),  # Bodybuilding.com
    ("Goblet squat", "gm4ln6PO4rc"),  # Colossus Fitness
    ("Leg press", "K5n2vg3oZa4"),  # Colossus Fitness
    ("Hack squat", "fE5BWPy7uRc"),  # Colossus Fitness
    ("Leg extension", "ljO4jkwv8wQ"),  # Jeff Nippard
    ("Walking lunge", "Pbmj6xPo-Hw"),  # Buff Dudes Workouts
    ("Bulgarian split squat", "-4LVK1crLSw"),  # Squat University
    ("Step-up", "x0cFKaepMXo"),  # Colossus Fitness
    ("Smith machine squat", "iAcRGCsG_PY"),  # Travis Tarrant
    ("Romanian deadlift", "_oyxCn2iSjU"),  # Jeff Nippard
    ("Dumbbell Romanian deadlift", "hQgFixeXdZo"),  # Mike Dewar | J2FIT Strength & Conditioning
    ("Lying leg curl", "kLJlqfn_bDM"),  # Hammer Fitness
    ("Seated leg curl", "Z5pRnXaCjpM"),  # Hammer Fitness
    ("Good morning", "f23vXjoG2e8"),  # Jeff Nippard
    ("Hip thrust", "Zp26q4BY5HE"),  # Girls Gone Strong | Women's Health & Fitness
    ("Glute bridge", "OUgsJ8-Vi0E"),  # Airrosti Rehab Centers
    ("Cable kickback", "9sXPoONuduk"),  # Hammer Fitness
    ("Hip abduction machine", "5O_Y9l__iao"),  # Hammer Fitness
    ("Sumo deadlift", "TrNEnQ5XCBE"),  # Muscle & Motion
    ("Standing calf raise", "ucy86plaufg"),  # MenoMojo
    ("Seated calf raise", "arvYK3YwaIc"),  # White Lion Strong-Gym
    ("Leg press calf raise", "gU-NeDmjmIc"),  # Hammer Fitness
    ("Plank", "6LqqeBtFn9M"),  # Get Exercise Confident
    ("Side plank", "7Zat7RFY52Y"),  # MuscleWiki
    ("Crunch", "2R93PU2IM-Y"),  # Jessica Valant
    ("Hanging leg raise", "Nw0LOKe3_l8"),  # Bodybuilding.com
    ("Cable crunch", "0KEP6A1deBE"),  # Travis Tarrant
    ("Russian twist", "nhFynCkYtD4"),  # Get Exercise Confident
    ("Ab wheel rollout", "nCh8VfWY5_g"),  # Redefining Strength
    ("Kettlebell swing", "YSxHifyI6s8"),  # Men's Health
    ("Burpee", "ciTvVTP2DUg"),  # Get Exercise Confident
    ("Farmer's walk", "VBobkldqqvk"),  # SET FOR SET
    ("Treadmill", "b7PhZ5KMVNw"),  # SilverSneakers
    ("Stationary bike", "ugvxzl4ji4w"),  # BJC Health
    ("Rowing machine", "4zWu1yuJ0_g"),  # concept2usa
    ("Cross trainer", "5-6lVfTjKNk"),  # JTX Fitness
    ("Skipping rope", "kDOGb9C5kp0"),  # Jump Rope Dudes
]


def add_videos(apps, schema_editor):
    Exercise = apps.get_model("training", "Exercise")
    for name, video in VIDEOS:
        # gym=None: never touch a gym's own exercise that has the same name.
        Exercise.objects.filter(gym__isnull=True, name=name).update(
            video_url=f"https://www.youtube.com/watch?v={video}"
        )


def remove_videos(apps, schema_editor):
    Exercise = apps.get_model("training", "Exercise")
    Exercise.objects.filter(gym__isnull=True, name__in=[n for n, _ in VIDEOS]).update(video_url="")


class Migration(migrations.Migration):
    dependencies = [("training", "0003_exercise_video_url")]

    operations = [migrations.RunPython(add_videos, remove_videos)]
