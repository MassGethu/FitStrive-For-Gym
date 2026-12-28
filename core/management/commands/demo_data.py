"""
python manage.py demo_data [--reset] [--password ...]

Fills a local database with one demo gym and a person in every state the
walkthrough needs (docs/WALKTHROUGH.md), so each role can be checked on a
phone in minutes instead of being set up by hand:

    owner@demo.test    Olivia, the owner
    karan@demo.test    Karan, trainer of Asha, Meera and Bina
    tanvi@demo.test    Tanvi, trainer of Chirag, no templates yet
    asha@demo.test     4 weeks of logged workouts, a FitScore, a comment and a 💪 from Karan, paid in full
    meera@demo.test    Karan's too: 3 workouts a week, then only 1 (he should check in with her)
    bina@demo.test     a program but no workouts yet; membership ends in 3 days, half paid
    chirag@demo.test   membership expired 5 days ago
    dev@demo.test      waiting for approval
    farah, gopal, hina, ishaan, jaya @demo.test   on the leaderboard (Asha hasn't joined it)
    esha@demo.test     left the gym; keeps her workouts and program

Everyone gets the same password: --password, else $DEMO_PASSWORD, else a
random one printed at the end. The .test addresses can never receive mail.

It refuses to run with DEBUG off, so it can't fill a live database by
mistake. --reset deletes the previous demo gym and its people first.

It goes through the same service functions the app's pages use, so the demo
data obeys the same rules (copies on assign, trainer access, and so on).
"""

import datetime
import os
import secrets
import uuid
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from gyms import services as gym_services
from gyms.models import Gym, GymRole
from memberships.models import MembershipPlan
from memberships.services import create_membership, record_payment
from training import services as training_services
from training.models import Template
from workouts import services as workout_services
from workouts import leaderboard, standing

User = get_user_model()
DOMAIN = "demo.test"
GYM_NAME = "Demo Strength Club"
Role, Status = GymRole.Role, GymRole.Status


class Command(BaseCommand):
    help = "Create a demo gym with people in every state, for walkthroughs. Local only."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete the previous demo data first.")
        parser.add_argument("--password", help="Password for every demo account (default: random).")

    def handle(self, *args, reset=False, password=None, **options):
        if not settings.DEBUG:
            raise CommandError("demo_data only runs with DEBUG on, so it never touches a live database.")
        existing = User.objects.filter(email__endswith=f"@{DOMAIN}")
        if existing.exists() and not reset:
            raise CommandError("Demo data already exists. Run with --reset to start again.")
        self.password = password or os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(9)
        with transaction.atomic():
            if reset:
                # Deleting the users removes their sessions, programs, roles and
                # memberships (CASCADE); then the gym, its plans and templates.
                existing.delete()
                Gym.objects.filter(name=GYM_NAME).delete()
            self.build()

        self.stdout.write(self.style.SUCCESS(f"Demo gym ready: {self.gym.name}"))
        self.stdout.write(f"Invite link: /join/{self.gym.invite_code}/")
        self.stdout.write(f"Accounts: owner, karan, tanvi, asha, meera, bina, chirag, dev, esha, farah, gopal, hina, ishaan, jaya @{DOMAIN}")
        if not (password or os.environ.get("DEMO_PASSWORD")):
            self.stdout.write(f"Password for all of them: {self.password}")

    # -- people ------------------------------------------------------------------------------

    def person(self, short, name, dob=datetime.date(1994, 6, 1)):
        self.count = getattr(self, "count", 0) + 1
        return User.objects.create_user(
            email=f"{short}@{DOMAIN}", password=self.password, name=name,
            phone=f"98765{self.count:05d}", date_of_birth=dob,
        )

    def staff(self, short, name, role):
        user = self.person(short, name)
        GymRole.objects.create(user=user, gym=self.gym, role=role, status=Status.ACTIVE, started_at=timezone.now())
        return user

    def member(self, short, name, approve=True):
        # The real path: consent on the invite link, then the owner approves.
        user = self.person(short, name)
        role = gym_services.request_to_join(user, self.gym)
        if approve:
            gym_services.approve_member(role)
        return user

    # -- the gym -------------------------------------------------------------------------------

    def build(self):
        today = timezone.localdate()
        self.gym = Gym.objects.create(name=GYM_NAME)
        self.staff("owner", "Olivia Owner", Role.OWNER)
        karan = self.staff("karan", "Karan Mehta", Role.TRAINER)
        tanvi = self.staff("tanvi", "Tanvi Rao", Role.TRAINER)

        monthly = MembershipPlan.objects.create(gym=self.gym, name="Monthly", duration_days=30, price=Decimal("1500"))
        quarterly = MembershipPlan.objects.create(gym=self.gym, name="Quarterly", duration_days=90, price=Decimal("4000"))

        asha = self.member("asha", "Asha Iyer")
        meera = self.member("meera", "Meera Pillai")
        bina = self.member("bina", "Bina Kapoor")
        chirag = self.member("chirag", "Chirag Shah")
        esha = self.member("esha", "Esha Nair")
        self.member("dev", "Dev Malhotra", approve=False)

        # Memberships: one active and paid, one expiring in 3 days and half
        # paid (shows on the expiring list with a WhatsApp link), one expired.
        m = create_membership(asha, self.gym, quarterly, today - datetime.timedelta(days=45))
        record_payment(m, Decimal("4000"), m.start_date, "upi")
        m = create_membership(meera, self.gym, quarterly, today - datetime.timedelta(days=69))
        record_payment(m, Decimal("4000"), m.start_date, "upi")
        m = create_membership(bina, self.gym, monthly, today - datetime.timedelta(days=26))
        record_payment(m, Decimal("750"), m.start_date, "cash", "Rest next week")
        m = create_membership(chirag, self.gym, monthly, today - datetime.timedelta(days=34))
        record_payment(m, Decimal("1500"), m.start_date, "cash")
        m = create_membership(esha, self.gym, monthly, today - datetime.timedelta(days=40))
        record_payment(m, Decimal("1500"), m.start_date, "upi")

        for client, trainer in ((asha, karan), (meera, karan), (bina, karan), (esha, karan), (chirag, tanvi)):
            training_services.assign_trainer(client, self.gym, trainer)

        template = self.strength_template(karan)
        asha_program = training_services.assign_template(template, asha, karan)
        training_services.assign_template(template, bina, karan)
        esha_program = training_services.assign_template(template, esha, karan)

        # Asha: two workouts a week for four weeks through days A, B, C,
        # about 5% heavier each week, so her progress charts go up.
        days = list(asha_program.days.all())
        count = 0
        for week in range(4, 0, -1):
            for offset in (7 * week - 1, 7 * week - 4):
                self.workout(asha, days[count % len(days)], offset, step=4 - week)
                count += 1
        last = self.workout(asha, days[count % len(days)], 1, step=4)
        workout_services.save_comment(last, karan, "Strong session. Add 2.5 kg to your first lift next time.")
        workout_services.save_reaction(last, karan, "strong")

        # Meera: 3 workouts a week for three weeks, then 1 a week (T5, "Check in with").
        squat = training_services.seeded_exercises().get(name="Back squat")
        for days_ago in (33, 31, 29, 26, 24, 22, 19, 17, 15, 12, 5):
            self.free_workout(meera, [(squat, 8, Decimal("35"))] * 3, days_ago)

        # Asha's FitScore (M13). Bina hasn't turned hers on, so both screens can be seen.
        standing.save_settings(asha, kg=Decimal("58"), days_per_week=2, view="ascent")

        self.leaderboard_people(quarterly, today)

        # Chirag: a free workout (no program) logged by Tanvi on his behalf.
        self.free_workout(chirag, [(squat, 5, Decimal("50"))] * 3, days_ago=3, logged_by=tanvi)

        # Esha trained, then left. Her workouts and program stay hers.
        esha_days = list(esha_program.days.all())
        self.workout(esha, esha_days[0], 20)
        self.workout(esha, esha_days[1], 17)
        gym_services.end_member_role(GymRole.objects.get(user=esha, gym=self.gym, role=Role.MEMBER))

    def leaderboard_people(self, plan, today):
        """M14: five members who joined the leaderboard, just enough to open it."""
        lifts = [training_services.seeded_exercises().get(name=n) for n in ("Back squat", "Barbell bench press", "Barbell row")]
        for short, name, nick, kg, days, visits, ends_in in (  # ends_in: days, spread out for Renewals ahead (O10)
            ("farah", "Farah Khan", "Farah", 55, 3, 9, 9),
            ("gopal", "Gopal Das", "GD", 80, 4, 6, 11),
            ("hina", "Hina Patel", "Hina", 30, 2, 8, 12),
            ("ishaan", "Ishaan Roy", "Ishaan the Consistent", 45, 5, 14, 29),
            ("jaya", "Jaya Menon", "JM", 25, 3, 4, 39),
        ):
            user = self.member(short, name)
            m = create_membership(user, self.gym, plan, today + datetime.timedelta(days=ends_in + 1 - plan.duration_days))
            record_payment(m, plan.price, m.start_date, "upi")
            for n in range(visits):
                self.free_workout(user, [(e, 8, Decimal(kg)) for e in lifts for _ in range(3)], days_ago=2 * n + 1)
            standing.save_settings(user, kg=Decimal("65"), days_per_week=days, view="ascent")
            leaderboard.join(user, self.gym, nick)

    def strength_template(self, trainer):
        template = Template.objects.create(trainer=trainer, gym=self.gym, name="Strength base")
        plan = {
            "Day A · Legs": [("Back squat", 3, 5, "40"), ("Dumbbell Romanian deadlift", 3, 10, "14"), ("Glute bridge", 3, 12, None)],
            "Day B · Push": [("Barbell bench press", 3, 5, "30"), ("Dumbbell lateral raise", 3, 12, "5")],
            "Day C · Pull": [("Barbell row", 3, 8, "30"), ("Assisted pull-up", 3, 8, None), ("Face pull", 3, 15, "10")],
        }
        for day_name, items in plan.items():
            day = training_services.add_day(template, day_name)
            for name, sets, reps, kg in items:
                exercise = training_services.seeded_exercises().get(name=name)
                training_services.add_item(day, exercise, sets, reps, Decimal(kg) if kg else None)
        return template

    # -- workouts --------------------------------------------------------------------------------

    def workout(self, user, day, days_ago, step=0):
        """Log a program day as done to target, 5% heavier per `step`, to the nearest 0.5 kg."""
        sets = []
        for item in day.items.select_related("exercise").order_by("order"):
            kg = None
            if item.target_weight_kg:
                kg = (item.target_weight_kg * Decimal(1 + 0.05 * step) * 2).quantize(Decimal("1")) / 2
            sets.extend([(item.exercise, item.target_reps, kg)] * item.target_sets)
        return self.free_workout(user, sets, days_ago, program_day=day)

    def free_workout(self, user, sets, days_ago, program_day=None, logged_by=None):
        started = timezone.now().replace(hour=7, minute=10) - datetime.timedelta(days=days_ago)
        exercises = {}
        for exercise, reps, kg in sets:
            exercises.setdefault(exercise.pk, []).append(
                {"reps": reps, "weight": str(kg) if kg is not None else "", "done": True}
            )
        data = {
            "clientId": str(uuid.uuid4()),
            "startedAt": started.isoformat(),
            "endedAt": (started + datetime.timedelta(minutes=48)).isoformat(),
            "exercises": [{"exerciseId": pk, "sets": s} for pk, s in exercises.items()],
        }
        if program_day:
            data["programDayId"] = program_day.pk
        return workout_services.record_session(user, data, logged_by=logged_by).session
