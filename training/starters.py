"""
Starter programs: ready-made plans a trainer can copy into their own
templates (PRD T9) and then change however they like.

They live here as plain Python, not in the database, because nobody edits
them in the app. Adding one copies it into an ordinary Template the trainer
owns (services.add_starter), so changing this file never changes a template
someone already added. That is the same idea as assigning a template
(AGENTS.md rule 4).

We wrote the plans ourselves from published guidance. `based_on` says where
each one's structure comes from. What they share:

- Big muscle groups come up about twice a week where the days allow it:
  Schoenfeld 2016, https://doi.org/10.1007/s40279-016-0543-8
- More weekly sets build more muscle, so plans for experienced members have
  more: Schoenfeld 2017, https://doi.org/10.1080/02640414.2016.1210197
- Split or full body makes little difference at equal sets, so pick by how
  many days someone can come: Ramos-Campo 2024,
  https://doi.org/10.1519/jsc.0000000000004774

Weights are left empty on purpose: the trainer sets them for the person.
Timed exercises (plank, treadmill) are left out because targets are in reps.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Starter:
    slug: str             # used in the URL, so don't change it later
    name: str             # becomes the template's name (80 characters at most)
    level: str
    schedule: str
    who: str
    rest: str
    progress: str         # how to move on; the app doesn't do this by itself (PRD section 5)
    days: tuple           # ((day name, ((exercise name, sets, reps), ...)), ...)
    based_on: tuple       # ((label, url), ...)


FREQUENCY = ("Training frequency review, 2016", "https://doi.org/10.1007/s40279-016-0543-8")
VOLUME = ("Weekly sets review, 2017", "https://doi.org/10.1080/02640414.2016.1210197")
SPLIT = ("Split or full body review, 2024", "https://doi.org/10.1519/jsc.0000000000004774")
MINIMAL = ("Minimal-dose strength training overview, 2024", "https://doi.org/10.1007/s40279-024-02009-0")
OLDER = ("NSCA position on older adults, 2019", "https://doi.org/10.1519/jsc.0000000000003230")

STARTERS = (
    Starter(
        slug="first-month-machines",
        name="First month on machines",
        level="New to the gym",
        schedule="2 or 3 days a week, taking turns between A and B",
        who="Someone in their first weeks. Machines guide the movement, so they can learn effort and "
        "routine before free weights.",
        rest="60 to 90 seconds",
        progress="When all sets reach the target reps with good control, move one plate up. After 4 to "
        "6 weeks, try Beginner full body.",
        days=(
            ("Day A", (
                ("Leg press", 3, 12),
                ("Machine chest press", 3, 12),
                ("Seated cable row", 3, 12),
                ("Seated leg curl", 2, 12),
                ("Machine shoulder press", 2, 12),
                ("Crunch", 2, 12),
            )),
            ("Day B", (
                ("Leg extension", 3, 12),
                ("Lat pulldown", 3, 12),
                ("Pec deck", 2, 12),
                ("Lying leg curl", 3, 12),
                ("Triceps pushdown", 2, 12),
                ("Cable curl", 2, 12),
            )),
        ),
        based_on=(
            ("PureGym machine routine", "https://puregym.com/us/blog/gym-machine-workout-routine-for-beginners"),
            ("Coach machine plan", "https://www.coachmag.co.uk/full-body-workouts/8460/gym-machine-workout-plan-for-beginners"),
            FREQUENCY,
        ),
    ),
    Starter(
        slug="beginner-full-body",
        name="Beginner full body",
        level="Beginner",
        schedule="3 days a week, taking turns between A and B",
        who="Someone ready to learn the main barbell lifts. Beginners improve quickly on a few big "
        "exercises done often.",
        rest="2 to 3 minutes on the first three exercises, 1 to 2 minutes on the rest",
        progress="Add 2.5 kg whenever every rep is clean. If they can't finish the reps, drop the "
        "weight 10% and build back.",
        days=(
            ("Day A", (
                ("Back squat", 3, 5),
                ("Barbell bench press", 3, 5),
                ("Barbell row", 3, 8),
                ("Crunch", 3, 15),
            )),
            ("Day B", (
                ("Deadlift", 2, 5),
                ("Overhead press", 3, 5),
                ("Lat pulldown", 3, 8),
                ("Walking lunge", 2, 10),
            )),
        ),
        based_on=(
            ("r/Fitness beginner routine", "https://thefitness.wiki/routines/r-fitness-basic-beginner-routine/"),
            ("NASM beginner guide", "https://www.nasm.org/resource-center/blog/training/beginner-fitness-routine"),
            FREQUENCY,
        ),
    ),
    Starter(
        slug="busy-two-day",
        name="Busy week, 2 days",
        level="Any level",
        schedule="2 days a week, with at least one day between",
        who="Someone who can only promise two visits. Two full-body sessions cover every big muscle twice.",
        rest="2 minutes",
        progress="Add a little weight when all sets reach the target reps. If they find a third day, "
        "repeat Day 1.",
        days=(
            ("Day 1", (
                ("Back squat", 3, 8),
                ("Dumbbell bench press", 3, 10),
                ("Seated cable row", 3, 10),
                ("Romanian deadlift", 2, 10),
                ("Dumbbell lateral raise", 2, 12),
            )),
            ("Day 2", (
                ("Leg press", 3, 10),
                ("Lat pulldown", 3, 10),
                ("Incline dumbbell press", 3, 10),
                ("Hip thrust", 3, 10),
                ("Crunch", 2, 15),
            )),
        ),
        based_on=(MINIMAL, FREQUENCY),
    ),
    Starter(
        slug="dumbbells-only",
        name="Dumbbells only, 3 days",
        level="Beginner to intermediate",
        schedule="3 days a week, full body",
        who="Someone who prefers dumbbells, or trains when the racks and machines are full.",
        rest="90 seconds to 2 minutes",
        progress="Do 1 or 2 more reps each week. At 12 clean reps, take the next dumbbells and go back "
        "to the target.",
        days=(
            ("Day 1", (
                ("Goblet squat", 3, 10),
                ("Dumbbell bench press", 3, 10),
                ("One-arm dumbbell row", 3, 10),
                ("Dumbbell lateral raise", 2, 12),
                ("Dumbbell curl", 2, 12),
            )),
            ("Day 2", (
                ("Dumbbell Romanian deadlift", 3, 10),
                ("Seated dumbbell shoulder press", 3, 10),
                ("One-arm dumbbell row", 3, 10),
                ("Step-up", 2, 10),
                ("Dumbbell overhead triceps extension", 2, 12),
            )),
            ("Day 3", (
                ("Bulgarian split squat", 3, 8),
                ("Incline dumbbell press", 3, 10),
                ("Dumbbell Romanian deadlift", 3, 10),
                ("Hammer curl", 2, 12),
                ("Dumbbell shrug", 2, 12),
            )),
        ),
        based_on=(
            ("Jefit dumbbell plan", "https://www.jefit.com/blog/dumbbell-only-workout-plan"),
            VOLUME,
        ),
    ),
    Starter(
        slug="upper-lower",
        name="Upper / lower, 4 days",
        level="Intermediate",
        schedule="4 days a week, for example Mon, Tue, Thu, Fri",
        who="Someone with about 6 months of regular training who wants more muscle and can come 4 times.",
        rest="2 to 3 minutes on the first two exercises, 1 to 2 minutes on the rest",
        progress="Add reps first, then weight. Stop each set with 1 to 3 good reps left.",
        days=(
            ("Upper 1", (
                ("Barbell bench press", 4, 6),
                ("Barbell row", 4, 8),
                ("Seated dumbbell shoulder press", 3, 10),
                ("Lat pulldown", 3, 10),
                ("Dumbbell curl", 2, 12),
                ("Triceps pushdown", 2, 12),
            )),
            ("Lower 1", (
                ("Back squat", 4, 6),
                ("Romanian deadlift", 3, 8),
                ("Leg extension", 3, 12),
                ("Standing calf raise", 4, 12),
                ("Crunch", 3, 15),
            )),
            ("Upper 2", (
                ("Incline dumbbell press", 4, 10),
                ("Seated cable row", 4, 10),
                ("Dumbbell lateral raise", 3, 15),
                ("Face pull", 3, 15),
                ("Hammer curl", 2, 12),
                ("Rope pushdown", 2, 12),
            )),
            ("Lower 2", (
                ("Leg press", 4, 10),
                ("Hip thrust", 3, 10),
                ("Lying leg curl", 4, 12),
                ("Seated calf raise", 4, 15),
                ("Cable crunch", 3, 12),
            )),
        ),
        based_on=(
            ("Weightology upper / lower split", "https://weightology.net/muscle-gain/4-day-per-week-upper-lower-hypertrophy-split/"),
            ("Jefit upper / lower split", "https://www.jefit.com/blog/4-day-upper-lower-split"),
            VOLUME,
        ),
    ),
    Starter(
        slug="strength-base",
        name="Strength base, 3 days",
        level="Intermediate",
        schedule="3 days a week, with a rest day between",
        who="Someone with steady technique who wants a bigger squat, bench press and deadlift.",
        rest="3 to 5 minutes on the first exercise, 2 minutes on the rest",
        progress="Add 2.5 kg to the first exercise each week. When the reps slow right down, take one "
        "lighter week.",
        days=(
            ("Squat day", (
                ("Back squat", 5, 5),
                ("Barbell bench press", 3, 8),
                ("Barbell row", 3, 8),
                ("Hanging leg raise", 3, 10),
            )),
            ("Bench day", (
                ("Barbell bench press", 5, 5),
                ("Romanian deadlift", 3, 8),
                ("Lat pulldown", 3, 8),
                ("Close-grip bench press", 3, 8),
            )),
            ("Deadlift day", (
                ("Deadlift", 4, 4),
                ("Overhead press", 4, 6),
                ("Front squat", 3, 6),
                ("Seated cable row", 3, 10),
            )),
        ),
        based_on=(
            ("ACSM 2026 resistance training update", "https://acsm.org/resistance-training-guidelines-update-2026/"),
            FREQUENCY,
        ),
    ),
    Starter(
        slug="push-pull-legs",
        name="Push / pull / legs",
        level="Experienced",
        schedule="6 days a week, going round twice. At 3 days each muscle gets trained only once a week.",
        who="Someone who has trained for a year or more, recovers well and enjoys being in the gym most days.",
        rest="2 to 3 minutes on the first two exercises, 1 to 2 minutes on the rest",
        progress="Add reps first, then 2.5 kg (upper body) or 5 kg (legs). If sleep or joints suffer, "
        "switch to Upper / lower.",
        days=(
            ("Push", (
                ("Barbell bench press", 3, 8),
                ("Overhead press", 3, 8),
                ("Incline dumbbell press", 2, 10),
                ("Dumbbell lateral raise", 3, 15),
                ("Triceps pushdown", 3, 12),
            )),
            ("Pull", (
                ("Barbell row", 3, 8),
                ("Lat pulldown", 3, 10),
                ("Seated cable row", 2, 10),
                ("Face pull", 3, 15),
                ("Dumbbell curl", 3, 12),
            )),
            ("Legs", (
                ("Back squat", 3, 8),
                ("Romanian deadlift", 3, 10),
                ("Leg press", 2, 12),
                ("Lying leg curl", 2, 12),
                ("Standing calf raise", 4, 12),
            )),
        ),
        based_on=(
            ("Push / pull / legs overview, Lift Vault", "https://liftvault.com/programs/bodybuilding/metallicadpa-ppl/"),
            VOLUME,
            SPLIT,
        ),
    ),
    Starter(
        slug="glutes-legs",
        name="Glutes and legs focus, 3 days",
        level="Beginner to intermediate",
        schedule="3 days a week, with a rest day between",
        who="Someone whose main goal is stronger glutes and legs. Upper body still gets trained every week.",
        rest="2 minutes on the first two exercises, 60 to 90 seconds on the rest",
        progress="Add reps up to 12, then weight. On hip thrusts, pause for a second at the top.",
        days=(
            ("Day 1 · Glutes", (
                ("Hip thrust", 4, 8),
                ("Back squat", 3, 8),
                ("Lat pulldown", 3, 10),
                ("Hip abduction machine", 3, 15),
            )),
            ("Day 2 · Legs back", (
                ("Romanian deadlift", 4, 8),
                ("Walking lunge", 3, 10),
                ("Dumbbell bench press", 3, 10),
                ("Seated leg curl", 3, 12),
            )),
            ("Day 3 · Legs and upper", (
                ("Leg press", 3, 12),
                ("Hip thrust", 3, 12),
                ("Seated cable row", 3, 10),
                ("Seated dumbbell shoulder press", 3, 10),
                ("Cable kickback", 2, 15),
            )),
        ),
        based_on=(
            ("Hip thrust and squat comparison, 2019", "https://doi.org/10.1519/jsc.0000000000003290"),
            VOLUME,
        ),
    ),
    Starter(
        slug="gentle-start",
        name="Gentle start, 2 days",
        level="Older or returning member",
        schedule="2 days a week, or 3 when it feels easy",
        who="An older member, or someone back after a long break. Anyone with a heart condition, high "
        "blood pressure or joint trouble should ask their doctor first.",
        rest="2 minutes, or longer if they want it",
        progress="Warm up for 5 to 10 minutes on the bike. Start light and stay smooth. Add a set before adding weight, and never train to failure.",
        days=(
            ("Day 1", (
                ("Leg press", 2, 12),
                ("Machine chest press", 2, 12),
                ("Seated cable row", 2, 12),
                ("Back extension", 2, 10),
                ("Standing calf raise", 2, 12),
            )),
            ("Day 2", (
                ("Goblet squat", 2, 10),
                ("Machine chest press", 2, 12),
                ("Lat pulldown", 2, 12),
                ("Seated leg curl", 2, 12),
                ("Glute bridge", 2, 12),
            )),
        ),
        based_on=(
            OLDER,
            ("Summary of the NSCA position, University of New Mexico", "https://www.unm.edu/~lkravitz/Article%20folder/NSCApositionstand.html"),
        ),
    ),
)

BY_SLUG = {starter.slug: starter for starter in STARTERS}
