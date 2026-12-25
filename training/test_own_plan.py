"""
Tests for plans members make themselves (PRD M9-M12) and their section 7
permission rows: who may see and change a member-made plan, before and after
the trainer changes or the member leaves, and who can find a private exercise.

Run with: python manage.py test training.test_own_plan
"""

import datetime
import json
import uuid
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from core.permissions import programs_member_can_edit, programs_trainer_can_edit
from core.services import pilot_report
from gyms.models import GymRole
from gyms.services import end_member_role
from workouts import services as workout_services
from workouts.models import SetLog

from . import services, starters
from .models import Exercise, Program, ProgramExercise
from .tests import TrainingTestCase


class OwnPlanTestCase(TrainingTestCase):
    def setUp(self):
        super().setUp()
        self.row = Exercise.objects.get(name="Barbell row", owner__isnull=True)

    def own_plan(self, member=None, days=("Push",)):
        plan = services.start_own_plan(member or self.priya, self.gym, days=services.blank_days(days))
        services.add_item(plan.days.first(), self.bench, 3, 10)
        return plan

    def private(self, member=None, name="Priya's cable thing"):
        return services.add_private_exercise(member or self.priya, name, "chest", "cable")

    def log(self, exercises, member=None, day=None, logged_by=None):
        """exercises: [(exercise, [(reps, kg), ...]), ...]"""
        member = member or self.priya
        started = timezone.now() - datetime.timedelta(hours=1)
        data = {
            "clientId": str(uuid.uuid4()),
            "startedAt": started.isoformat(),
            "endedAt": timezone.now().isoformat(),
            "exercises": [
                {"exerciseId": e.pk, "sets": [{"reps": r, "weight": w, "done": True} for r, w in sets]}
                for e, sets in exercises
            ],
        }
        if day:
            data["programDayId"] = day.pk
        return workout_services.record_session(member, data, logged_by=logged_by).session

    def items(self, day):
        return [
            (i.exercise.name, i.target_sets, i.target_reps, i.target_weight_kg)
            for i in day.items.select_related("exercise")
        ]


# --- Section 7: who may see and change a member-made plan ------------------------------------------


class PermissionTests(OwnPlanTestCase):
    def editor_urls(self, plan, kind="own"):
        day = plan.days.first()
        item = day.items.first()
        return [
            reverse(f"training:{kind}", args=[plan.pk]),
            reverse(f"training:{kind}_day", args=[plan.pk, day.pk]),
            reverse(f"training:{kind}_item_pick", args=[plan.pk, day.pk]),
            reverse(f"training:{kind}_item", args=[plan.pk, item.pk]),
        ]

    def assert_all(self, user, urls, code):
        self.client.force_login(user)
        for url in urls:
            with self.subTest(url=url, user=user.name):
                self.assertEqual(self.client.get(url).status_code, code)

    def test_member_edits_own_plan(self):
        plan = self.own_plan()
        self.assert_all(self.priya, self.editor_urls(plan), 200)
        item = ProgramExercise.objects.get(day__program=plan)
        self.client.post(
            reverse("training:own_item", args=[plan.pk, item.pk]),
            {"target_sets": "4", "target_reps": "8", "target_weight_kg": "30"},
        )
        self.assertEqual(self.items(plan.days.first()), [("Barbell bench press", 4, 8, Decimal("30"))])
        self.client.post(reverse("training:own", args=[plan.pk]), {"name": "Summer plan"})
        plan.refresh_from_db()
        self.assertEqual(plan.name, "Summer plan")

    def test_nobody_else_opens_the_members_editor(self):
        urls = self.editor_urls(self.own_plan())
        for user in (self.rahul, self.tara, self.owner):
            self.assert_all(user, urls, 404)

    def test_assigned_trainer_views_but_cannot_edit(self):
        plan = self.own_plan()
        self.assert_all(self.tara, self.editor_urls(plan, "program"), 404)
        page = self.client.get(reverse("training:client", args=[self.priya.pk]))
        self.assertContains(page, "Barbell bench press")
        self.assertContains(page, "only they can change it")
        self.assertNotContains(page, reverse("training:program", args=[plan.pk]))
        item = ProgramExercise.objects.get(day__program=plan)
        self.client.post(
            reverse("training:program_item", args=[plan.pk, item.pk]), {"target_sets": "9", "target_reps": "9"}
        )
        item.refresh_from_db()
        self.assertEqual(item.target_sets, 3)

    def test_member_cannot_edit_a_trainers_program(self):
        program = services.assign_template(self.make_template(), self.priya, self.tara)
        self.assert_all(self.priya, self.editor_urls(program), 404)

    def test_a_program_whose_trainers_account_is_gone_is_not_member_made(self):
        program = services.assign_template(self.make_template(), self.priya, self.tara)
        Program.objects.filter(pk=program.pk).update(assigned_by=None)
        self.assertIn(program, programs_trainer_can_edit(self.tara))
        self.assertNotIn(program, programs_member_can_edit(self.priya))
        self.assertFalse(Program.objects.get(pk=program.pk).is_member_made)

    def test_reassignment_moves_the_view(self):
        self.own_plan()
        services.assign_trainer(self.priya, self.gym, self.tom)
        url = reverse("training:client", args=[self.priya.pk])
        self.client.force_login(self.tara)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.tom)
        self.assertContains(self.client.get(url), "Barbell bench press")

    def test_leaving_the_gym_ends_the_trainers_view_but_not_the_members(self):
        plan = self.own_plan()
        end_member_role(GymRole.objects.get(user=self.priya, gym=self.gym))
        self.client.force_login(self.tara)
        self.assertEqual(self.client.get(reverse("training:client", args=[self.priya.pk])).status_code, 404)
        self.assert_all(self.priya, self.editor_urls(plan) + [reverse("workouts:program")], 200)

    def test_owner_and_trainer_without_a_member_role_cannot_make_a_plan(self):
        for user in (self.owner, self.tara):
            self.assert_all(user, [reverse("training:own_new")], 403)


# --- M11: private exercises -----------------------------------------------------------------------


class PrivateExerciseTests(OwnPlanTestCase):
    def test_only_its_owner_finds_it(self):
        mine = self.private()
        self.assertIn(mine, services.exercises_for(self.gym, self.priya))
        self.assertNotIn(mine, services.exercises_for(self.gym, self.rahul))
        self.assertNotIn(mine, services.exercises_for(self.gym))
        self.assertNotIn(mine, services.exercises_for(None))  # no gym must not mean "everything"
        self.client.force_login(self.priya)
        self.assertContains(self.client.get(reverse("workouts:exercise_guide")), "Priya&#x27;s cable thing")

        plan = self.own_plan(self.rahul)
        self.client.force_login(self.rahul)
        for url in (
            reverse("training:own_item_pick", args=[plan.pk, plan.days.first().pk]),
            reverse("workouts:exercise_guide"),
            reverse("workouts:workout"),
        ):
            with self.subTest(url):
                self.assertNotContains(self.client.get(url), "cable thing")

    def test_another_member_cannot_use_it_by_id(self):
        mine = self.private()
        plan = self.own_plan(self.rahul)
        day = plan.days.first()
        self.client.force_login(self.rahul)
        self.client.post(reverse("training:own_item_pick", args=[plan.pk, day.pk]), {"exercise": [mine.pk]})
        self.assertFalse(day.items.filter(exercise=mine).exists())
        with self.assertRaises(workout_services.SyncError):
            self.log([(mine, [(10, 20)])], member=self.rahul)

    def test_trainer_sees_it_in_sessions_and_plan_but_not_in_any_picker(self):
        mine = self.private()
        plan = self.own_plan()
        day = plan.days.first()
        services.add_items(day, [mine])
        self.log([(mine, [(10, 20)])], day=day)
        self.client.force_login(self.tara)
        self.assertContains(self.client.get(reverse("training:client", args=[self.priya.pk])), "cable thing")
        self.assertNotContains(self.client.get(reverse("training:exercises")), "cable thing")

        url = reverse("workouts:client_workout", args=[self.priya.pk])
        config = self.client.get(url, {"day": day.pk}).context["config"]
        self.assertIn(mine.pk, [e["exerciseId"] for e in config["exercises"]])
        self.assertNotIn(mine.pk, [e["id"] for e in config["catalog"]])
        # And the trainer can still log that day for them (T8).
        self.log([(mine, [(10, 20)])], day=day, logged_by=self.tara)

    def test_added_from_the_picker_together_with_ticked_ones(self):
        plan = self.own_plan()
        day = plan.days.first()
        self.client.force_login(self.priya)
        self.client.post(
            reverse("training:own_item_pick", args=[plan.pk, day.pk]),
            {"exercise": [self.row.pk], "new-name": "  Sled   push ", "new-muscle_group": "quads", "new-equipment": "other"},
        )
        sled = Exercise.objects.get(name="Sled push")
        self.assertEqual((sled.owner, sled.gym), (self.priya, None))
        self.assertEqual([i[0] for i in self.items(day)], ["Barbell bench press", "Barbell row", "Sled push"])

    def test_a_library_name_warns_and_ticks_the_existing_one(self):
        plan = self.own_plan()
        url = reverse("training:own_item_pick", args=[plan.pk, plan.days.first().pk])
        data = {"new-name": "back SQUAT", "new-muscle_group": "quads", "new-equipment": "barbell"}
        self.client.force_login(self.priya)
        page = self.client.post(url, data)
        self.assertContains(page, "is already in the list")
        self.assertIn(self.squat.pk, page.context["ticked"])
        self.assertFalse(Exercise.objects.filter(owner=self.priya).exists())
        self.client.post(url, {**data, "new-add_anyway": "on"})
        self.assertTrue(Exercise.objects.filter(owner=self.priya, name="back SQUAT").exists())
        # The seeded one is still the one starters use.
        self.assertEqual(services.seeded_duplicate("Back squat"), self.squat)
        # A second private one with the same name is never offered.
        self.assertNotContains(self.client.post(url, {**data, "new-add_anyway": "on"}), "add it anyway")

    def test_missing_exercise_needs_its_muscle_group(self):
        plan = self.own_plan()
        self.client.force_login(self.priya)
        page = self.client.post(
            reverse("training:own_item_pick", args=[plan.pk, plan.days.first().pk]), {"new-name": "Sled push"}
        )
        self.assertContains(page, "Pick one.")

    def test_never_in_a_gym_and_private_at_once(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Exercise.objects.create(name="Both", gym=self.gym, owner=self.priya, muscle_group="core", equipment="other")

    def test_deleting_the_account_takes_its_exercises_and_nothing_else(self):
        mine = self.private()
        plan = self.own_plan()
        services.add_items(plan.days.first(), [mine])
        self.log([(mine, [(10, 20)]), (self.squat, [(5, 40)])])
        self.priya.delete()
        self.assertFalse(Exercise.objects.filter(pk=mine.pk).exists())
        self.assertFalse(SetLog.objects.exists())
        self.assertTrue(Exercise.objects.filter(pk=self.squat.pk).exists())


# --- M9: save a workout as a plan day -------------------------------------------------------------


class SaveDayTests(OwnPlanTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.priya)

    def save(self, session, **data):
        return self.client.post(reverse("workouts:session_save_day", args=[session.pk]), data)

    def test_targets_come_from_the_logged_sets(self):
        session = self.log([
            (self.bench, [(10, 40), (10, 42.5), (3, 60)]),  # 60 kg was a triple, not a 10
            (self.squat, [(8, 50), (5, 70)]),               # a tie: the heavier set's reps
            (self.row, [(12, None), (12, None), (0, None)]),  # bodyweight; a failed set isn't a target
        ])
        self.save(session, name="Big day")
        plan = Program.objects.get(user=self.priya)
        self.assertTrue(plan.is_member_made)
        self.assertIsNone(plan.source_template)
        day = plan.days.get()
        self.assertEqual(day.name, "Big day")
        self.assertEqual(self.items(day), [
            ("Barbell bench press", 3, 10, Decimal("42.5")),
            ("Back squat", 2, 5, Decimal("70")),
            ("Barbell row", 2, 12, None),
        ])

    def test_offer_on_the_summary_with_a_name_filled_in(self):
        session = self.log([(self.bench, [(10, 40)])])
        page = self.client.get(reverse("workouts:session", args=[session.pk]) + "?done=1")
        self.assertContains(page, "Save as a plan day")
        self.assertEqual(page.context["offer"]["name"], "Push")
        self.save(session, name=" ")  # emptied: falls back to the suggestion
        self.assertEqual(Program.objects.get(user=self.priya).days.get().name, "Push")

    def test_second_workout_joins_the_same_plan_and_today_moves_on(self):
        self.save(self.log([(self.bench, [(10, 40)])]), name="Push")
        self.save(self.log([(self.row, [(10, 40)])]), name="Pull")
        plan = Program.objects.get(user=self.priya)
        self.assertEqual([d.name for d in plan.days.all()], ["Push", "Pull"])
        self.assertEqual(workout_services.suggested_day(self.priya, plan).name, "Push")

    def test_a_double_tap_saves_once(self):
        session = self.log([(self.bench, [(10, 40)])])
        self.save(session, name="Push")
        self.save(session, name="Push")
        self.assertEqual(Program.objects.get(user=self.priya).days.count(), 1)

    def test_no_offer_after_following_the_active_program(self):
        program = services.assign_template(self.make_template(), self.priya, self.tara)
        session = self.log([(self.squat, [(5, 40)])], day=program.days.first())
        self.assertNotContains(self.client.get(reverse("workouts:session", args=[session.pk])), "Save as a plan day")

    def test_asks_before_replacing_a_trainers_program(self):
        program = services.assign_template(self.make_template(), self.priya, self.tara)
        session = self.log([(self.bench, [(10, 40)])])
        page = self.client.get(reverse("workouts:session", args=[session.pk]))
        self.assertContains(page, "Save and switch to my plan")
        self.assertContains(page, "This replaces “Beginner split” from Tara Trainer")
        self.save(session, name="Push")  # without having been asked
        program.refresh_from_db()
        self.assertEqual(program.status, Program.Status.ACTIVE)
        self.save(session, name="Push", replacing=program.pk)
        program.refresh_from_db()
        self.assertEqual(program.status, Program.Status.ARCHIVED)
        self.assertTrue(services.active_program(self.priya).is_member_made)

    def test_switching_goes_back_to_the_latest_own_plan(self):
        plan = self.own_plan()
        program = services.assign_template(self.make_template(), self.priya, self.tara)
        self.save(self.log([(self.row, [(10, 40)])]), name="Pull", replacing=program.pk)
        self.assertEqual(services.active_program(self.priya), plan)
        self.assertEqual([d.name for d in plan.days.all()], ["Push", "Pull"])

    def test_days_never_share_a_name_even_in_a_restored_plan(self):
        plan = self.own_plan()  # has a Push
        program = services.assign_template(self.make_template(), self.priya, self.tara)
        session = self.log([(self.bench, [(10, 40)])])
        page = self.client.get(reverse("workouts:session", args=[session.pk]))
        self.assertEqual(page.context["offer"]["name"], "Push 2")
        self.save(session, name="Push", replacing=program.pk)  # typed by hand
        self.assertEqual([d.name for d in plan.days.all()], ["Push", "Push 2"])

    def test_only_your_own_workout(self):
        session = self.log([(self.bench, [(10, 40)])], member=self.rahul)
        self.assertEqual(self.save(session, name="Push").status_code, 404)

    def test_day_names_from_muscles(self):
        for muscles, name in (
            ({"chest", "triceps"}, "Push"), ({"back", "biceps"}, "Pull"), ({"quads", "calves", "core"}, "Legs"),
            ({"chest", "back"}, "Upper"), ({"biceps", "triceps"}, "Arms"), ({"core"}, "Core"),
            ({"chest", "quads"}, "Full body"), ({"cardio"}, "Cardio"),
        ):
            with self.subTest(name):
                self.assertEqual(services.suggest_day_name(muscles), name)


# --- M10: build a plan ------------------------------------------------------------------------------


class BuildTests(OwnPlanTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.priya)

    def test_days_then_exercises_then_done(self):
        response = self.client.post(reverse("training:own_new"), {"days": ["Pull", "Push"]})
        plan = Program.objects.get(user=self.priya)
        push, pull = plan.days.all()
        self.assertEqual((push.name, pull.name), ("Push", "Pull"))
        self.assertRedirects(response, reverse("training:own_item_pick", args=[plan.pk, push.pk]))
        # Adding to the first day leads on to the next empty one, then to the plan.
        response = self.client.post(response.url, {"exercise": [self.squat.pk, self.bench.pk]})
        self.assertRedirects(response, reverse("training:own_item_pick", args=[plan.pk, pull.pk]))
        response = self.client.post(response.url, {"exercise": [self.row.pk]})
        self.assertRedirects(response, reverse("training:own", args=[plan.pk]))
        # Bench first: it's the push exercise.
        self.assertEqual(self.items(push), [("Barbell bench press", 3, 10, None), ("Back squat", 3, 10, None)])

    def test_needs_a_day(self):
        self.assertContains(self.client.post(reverse("training:own_new")), "Tap at least one day.")
        self.assertFalse(Program.objects.exists())

    def test_other_day_gets_the_members_own_name(self):
        url = reverse("training:own_new")
        response = self.client.post(url, {"days": ["Cardio"], "other": "on", "other_name": "  Yoga  flow "})
        plan = Program.objects.get(user=self.priya)
        self.assertEqual([d.name for d in plan.days.all()], ["Cardio", "Yoga flow"])
        self.assertEqual([label for label, _ in self.client.get(response.url).context["first"]], ["Cardio"])
        # A name that says nothing about muscles: the whole library, nothing hidden.
        page = self.client.get(reverse("training:own_item_pick", args=[plan.pk, plan.days.last().pk]))
        self.assertEqual(page.context["first"], [])
        self.assertContains(page, "Barbell bench press")
        self.assertNotContains(page, "All other exercises")

    def test_other_needs_a_name_only_when_ticked(self):
        url = reverse("training:own_new")
        page = self.client.post(url, {"days": ["Push"], "other": "on", "other_name": " "})
        self.assertContains(page, "Type a name for this day.")
        self.assertEqual(page.context["chosen"], ["Push"])  # what they tapped is kept
        self.assertFalse(Program.objects.exists())
        self.client.post(url, {"days": ["Push"], "other": "on", "other_name": "push"})
        self.assertEqual([d.name for d in Program.objects.get().days.all()], ["Push"])

    def test_crossfit_starts_with_full_body_and_cardio(self):
        plan = self.own_plan(days=("CrossFit",))
        first, _ = services.pick_groups(self.gym, self.priya, plan.days.first())
        self.assertEqual([label for label, _ in first][:2], ["Full body", "Cardio"])

    def test_nothing_ticked_says_so(self):
        plan = self.own_plan()
        url = reverse("training:own_item_pick", args=[plan.pk, plan.days.first().pk])
        self.assertContains(self.client.post(url), "Tick at least one exercise.")

    def test_day_type_groups_come_first_and_nothing_is_left_out(self):
        plan = self.own_plan()
        first, rest = services.pick_groups(self.gym, self.priya, plan.days.first())
        self.assertEqual([label for label, _ in first], ["Chest", "Shoulders", "Triceps"])
        total = sum(len(found) for _, found in first + rest)
        self.assertEqual(total, services.exercises_for(self.gym, self.priya).count())
        self.assertEqual(services.groups_for_day("Day A · Leg day"), services.DAY_TYPES["Legs"])
        self.assertEqual(services.groups_for_day("Monday"), ())

    def test_copying_a_ready_made_plan(self):
        starter = starters.STARTERS[0]
        url = reverse("training:own_starter", args=[starter.slug])
        self.assertContains(self.client.get(url), "Use this plan")
        self.client.post(url)
        plan = services.active_program(self.priya)
        self.assertTrue(plan.is_member_made)
        self.assertEqual([d.name for d in plan.days.all()], [name for name, _ in starter.days])
        self.assertEqual(plan.days.first().items.count(), len(starter.days[0][1]))

    def test_add_another_day_by_type(self):
        plan = self.own_plan()
        response = self.client.post(reverse("training:own_day_add", args=[plan.pk]), {"day-name": "Push"})
        day = plan.days.last()
        self.assertEqual(day.name, "Push 2")
        self.assertRedirects(response, reverse("training:own_item_pick", args=[plan.pk, day.pk]))


# --- M12: one active plan --------------------------------------------------------------------------


class OneActivePlanTests(OwnPlanTestCase):
    def test_making_a_plan_asks_before_replacing(self):
        program = services.assign_template(self.make_template(), self.priya, self.tara)
        self.client.force_login(self.priya)
        for url, data in (
            (reverse("training:own_new"), {"days": ["Push"]}),
            (reverse("training:own_starter", args=[starters.STARTERS[0].slug]), {}),
        ):
            with self.subTest(url):
                self.assertContains(self.client.post(url, data), "This replaces “Beginner split”")
                self.assertEqual(services.active_program(self.priya), program)
        self.client.post(reverse("training:own_new"), {"days": ["Push"], "replacing": program.pk})
        self.assertTrue(services.active_program(self.priya).is_member_made)
        self.assertEqual(Program.objects.filter(user=self.priya).count(), 2)  # kept, not deleted

    def test_trainer_is_warned_then_archives_it_and_the_member_restores_it(self):
        plan = self.own_plan()
        template = self.make_template()
        url = reverse("training:assign", args=[self.priya.pk])
        self.client.force_login(self.tara)
        self.assertContains(
            self.client.get(reverse("training:client", args=[self.priya.pk])), "Priya has their own plan."
        )
        self.client.post(url, {"template": template.pk})  # a page from before the plan existed
        self.assertEqual(services.active_program(self.priya), plan)
        self.client.post(url, {"template": template.pk, "replacing": plan.pk})
        program = services.active_program(self.priya)
        self.assertEqual(program.assigned_by, self.tara)

        self.client.force_login(self.priya)
        self.assertContains(self.client.get(reverse("workouts:program")), "Switch to this one")
        self.client.post(reverse("training:own_restore", args=[plan.pk]))
        self.assertEqual(services.active_program(self.priya), plan)
        self.assertEqual(plan.days.first().items.count(), 1)
        # And back again, while Tara is still their trainer.
        self.client.post(reverse("training:own_restore", args=[program.pk]))
        self.assertEqual(services.active_program(self.priya), program)

    def test_a_former_trainers_program_stays_read_only_history(self):
        program = services.assign_template(self.make_template(), self.priya, self.tara)
        plan = self.own_plan()
        services.assign_trainer(self.priya, self.gym, self.tom)
        self.client.force_login(self.priya)
        self.client.post(reverse("training:own_restore", args=[program.pk]))
        self.assertEqual(services.active_program(self.priya), plan)

    def test_nobody_else_can_switch_it(self):
        plan = self.own_plan()
        self.own_plan()
        self.client.force_login(self.rahul)
        self.assertEqual(self.client.post(reverse("training:own_restore", args=[plan.pk])).status_code, 404)

    def test_today_works_the_same(self):
        plan = self.own_plan()
        self.client.force_login(self.priya)
        self.assertContains(self.client.get(reverse("workouts:today")), "Push: how are you feeling?")
        config = self.client.get(reverse("workouts:workout"), {"day": plan.days.first().pk}).context["config"]
        self.assertEqual(json.loads(json.dumps(config["exercises"]))[0]["name"], "Barbell bench press")


# --- S2 -------------------------------------------------------------------------------------------------


class PilotNumbersTests(OwnPlanTestCase):
    def test_s2_ignores_member_made_plans(self):
        # Tara also trains here, and makes herself a plan. That isn't assigning one.
        GymRole.objects.create(user=self.tara, gym=self.gym, role=GymRole.Role.MEMBER, status=GymRole.Status.ACTIVE)
        self.own_plan(self.tara)
        self.own_plan(self.priya)

        def programs():
            report = pilot_report(self.gym, timezone.localdate(), timezone.localdate())
            return {t.user: t.programs for t in report.trainers}

        self.assertEqual(programs(), {self.tara: 0, self.tom: 0})
        services.assign_template(self.make_template(), self.priya, self.tara)
        self.assertEqual(programs()[self.tara], 1)
