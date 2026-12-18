"""
Tests for the exercise library, templates, assigning a template as the
member's own copy, editing a member's program, and trainer assignment
(PRD T1-T5, O5, O7, O8, O9), plus the section 7 permission rules: trainer
reassignment and a member leaving the gym.

Run with: python manage.py test training
"""

from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.permissions import clients_of, is_assigned_trainer
from gyms.models import Gym, GymRole
from gyms.tests import make_user
from memberships.models import MembershipPlan

from . import services, starters
from .models import (
    Exercise,
    Program,
    ProgramExercise,
    Template,
    TemplateDay,
    TemplateExercise,
    TrainerAssignment,
)

Role, Status = GymRole.Role, GymRole.Status


class TrainingTestCase(TestCase):
    """
    Iron Temple with an owner, two trainers (Tara, Tom) and two members
    (Priya, Rahul) assigned to Tara. Plus another gym with its own trainer.
    """

    def setUp(self):
        self.gym = Gym.objects.create(name="Iron Temple")
        self.owner = self.person("owner@example.com", "Vikram Owner", Role.OWNER)
        self.tara = self.person("tara@example.com", "Tara Trainer", Role.TRAINER)
        self.tom = self.person("tom@example.com", "Tom Trainer", Role.TRAINER)
        self.priya = self.person("priya@example.com", "Priya Sharma", Role.MEMBER, phone="9876543210")
        self.rahul = self.person("rahul@example.com", "Rahul Mehta", Role.MEMBER)
        services.assign_trainer(self.priya, self.gym, self.tara)
        services.assign_trainer(self.rahul, self.gym, self.tara)

        self.other_gym = Gym.objects.create(name="Other Gym")
        self.otto = self.person("otto@example.com", "Otto Elsewhere", Role.TRAINER, gym=self.other_gym)

        self.squat = Exercise.objects.get(name="Back squat", gym__isnull=True)
        self.bench = Exercise.objects.get(name="Barbell bench press", gym__isnull=True)

    def person(self, email, name, role, gym=None, **extra):
        user = make_user(email, name=name, **extra)
        GymRole.objects.create(user=user, gym=gym or self.gym, role=role, status=Status.ACTIVE)
        return user

    def make_template(self, trainer=None, name="Beginner split"):
        """A two-day template: Day A squat 3×5 @ 40 kg, Day B bench 3×8."""
        template = Template.objects.create(trainer=trainer or self.tara, gym=self.gym, name=name)
        day_a = services.add_day(template, "Day A · Legs")
        services.add_item(day_a, self.squat, 3, 5, Decimal("40"))
        day_b = services.add_day(template, "Day B · Push")
        services.add_item(day_b, self.bench, 3, 8)
        return template


# --- Exercise library (T1) --------------------------------------------------------------------


class ExerciseLibraryTests(TrainingTestCase):
    def test_library_is_seeded(self):
        seeded = Exercise.objects.filter(gym__isnull=True)
        self.assertGreaterEqual(seeded.count(), 80)
        self.assertTrue(all(e.muscle_group and e.equipment for e in seeded))

    def test_custom_exercise_is_seen_only_by_its_gym(self):
        self.client.force_login(self.tara)
        response = self.client.post(
            reverse("training:exercises"),
            {"name": "Sled push", "muscle_group": "full_body", "equipment": "other"},
        )
        self.assertRedirects(response, reverse("training:exercises"))
        sled = Exercise.objects.get(name="Sled push")
        self.assertEqual((sled.gym, sled.created_by), (self.gym, self.tara))

        self.assertIn(sled, services.exercises_for(self.gym))
        self.assertNotIn(sled, services.exercises_for(self.other_gym))
        self.client.force_login(self.otto)
        self.assertNotContains(self.client.get(reverse("training:exercises")), "Sled push")

    def test_seeded_name_warns_then_can_be_added_anyway(self):
        self.client.force_login(self.tara)
        data = {"name": "back SQUAT", "muscle_group": "quads", "equipment": "barbell"}
        response = self.client.post(reverse("training:exercises"), data)
        self.assertContains(response, "is already in the library")
        self.assertContains(response, "Add anyway")
        self.assertFalse(Exercise.objects.filter(gym=self.gym).exists())

        response = self.client.post(reverse("training:exercises"), {**data, "confirm_duplicate": "True"})
        self.assertRedirects(response, reverse("training:exercises"))
        self.assertTrue(Exercise.objects.filter(gym=self.gym, name="back SQUAT").exists())

    def test_same_custom_name_twice_in_one_gym_is_refused(self):
        Exercise.objects.create(gym=self.gym, name="Sled push", muscle_group="full_body", equipment="other")
        self.client.force_login(self.tom)
        response = self.client.post(
            reverse("training:exercises"),
            {"name": "sled  push", "muscle_group": "full_body", "equipment": "other"},
        )
        self.assertContains(response, "already has an exercise with this name")

    def test_search_and_muscle_filter(self):
        names = {e.name for e in services.search_exercises(self.gym, "curl", "biceps")}
        self.assertIn("Hammer curl", names)
        self.assertNotIn("Lying leg curl", names)


# --- Templates (T2) -------------------------------------------------------------------------------


class ExerciseVideoTests(TrainingTestCase):
    """T1 and M8: every seeded exercise has a how-to video; members see a read-only guide."""

    def test_every_seeded_exercise_has_its_own_youtube_video(self):
        seeded = Exercise.objects.filter(gym__isnull=True)
        for exercise in seeded:
            with self.subTest(exercise=exercise.name):
                self.assertRegex(exercise.video_url, r"^https://www\.youtube\.com/watch\?v=[\w-]{11}$")
        urls = set(seeded.values_list("video_url", flat=True))
        self.assertEqual(len(urls), seeded.count())

    def test_library_shows_the_link_under_the_name(self):
        self.client.force_login(self.tara)
        page = self.client.get(reverse("training:exercises"), {"q": "Back squat"})
        self.assertContains(page, "Back squat")
        self.assertContains(page, f'href="{self.squat.video_url}"')

    def add(self, **extra):
        data = {"name": "Sled push", "muscle_group": "full_body", "equipment": "other", **extra}
        return self.client.post(reverse("training:exercises"), data)

    def test_trainer_can_add_a_video_to_a_custom_exercise(self):
        self.client.force_login(self.tara)
        self.add(video_url="https://youtu.be/abcdefghijk")
        self.assertEqual(Exercise.objects.get(name="Sled push").video_url, "https://youtu.be/abcdefghijk")

    def test_only_youtube_links_are_accepted(self):
        self.client.force_login(self.tara)
        for bad in (
            "https://example.com/watch?v=abcdefghijk",
            "https://youtube.com.example.com/watch",
            "https://youtube.com@example.com/",
            "javascript:alert(1)//youtube.com",
            "ftp://youtube.com/watch",
        ):
            with self.subTest(url=bad):
                self.assertEqual(self.add(video_url=bad).status_code, 200)  # the form again, with an error
                self.assertFalse(Exercise.objects.filter(name="Sled push").exists())

    def test_member_guide_shows_the_library_and_only_their_own_gyms_exercises(self):
        for gym, name in ((self.gym, "Sled push"), (self.other_gym, "Secret lift")):
            Exercise.objects.create(gym=gym, name=name, muscle_group="full_body", equipment="other")
        self.client.force_login(self.priya)
        page = self.client.get(reverse("workouts:exercise_guide"))
        self.assertContains(page, self.squat.video_url)
        self.assertContains(page, "Sled push")
        self.assertNotContains(page, "Secret lift")
        self.assertNotContains(page, "Add an exercise")  # read-only

    def test_admin_can_swap_a_video_but_not_rename_a_seeded_exercise(self):
        admin = make_user("admin@example.com", name="Admin", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("admin:training_exercise_changelist")).status_code, 200)
        url = "https://www.youtube.com/watch?v=abcdefghijk"
        self.client.post(
            reverse("admin:training_exercise_change", args=[self.squat.pk]),
            {"name": "Renamed", "muscle_group": "quads", "equipment": "barbell", "video_url": url},
        )
        self.squat.refresh_from_db()
        self.assertEqual((self.squat.name, self.squat.video_url), ("Back squat", url))
        delete = reverse("admin:training_exercise_delete", args=[self.squat.pk])
        self.assertEqual(self.client.get(delete).status_code, 403)

    def test_former_member_sees_the_seeded_library_only(self):
        Exercise.objects.create(gym=self.gym, name="Sled push", muscle_group="full_body", equipment="other")
        GymRole.objects.filter(user=self.priya).update(status=Status.ENDED, ended_at=timezone.now())
        self.client.force_login(self.priya)
        page = self.client.get(reverse("workouts:exercise_guide"))
        self.assertContains(page, "Back squat")
        self.assertNotContains(page, "Sled push")


class StarterProgramTests(TrainingTestCase):
    """T9: ready-made programs a trainer copies into their own templates."""

    def test_every_starter_is_valid(self):
        slugs = [s.slug for s in starters.STARTERS]
        self.assertEqual(len(slugs), len(set(slugs)))
        for starter in starters.STARTERS:
            with self.subTest(starter=starter.slug):
                self.assertTrue(starter.based_on)
                # full_clean catches names or targets the database would refuse.
                Template(trainer=self.tara, gym=self.gym, name=starter.name).full_clean()
                for day in services.starter_outline(starter):  # KeyError if a name isn't seeded
                    day.full_clean(exclude=["template"])
                    self.assertTrue(day.ordered_items)
                    for item in day.ordered_items:
                        item.full_clean(exclude=["day"])
                        self.assertNotEqual(item.exercise.muscle_group, Exercise.Muscle.CARDIO)

    def test_pages_show_every_starter(self):
        self.client.force_login(self.tara)
        page = self.client.get(reverse("training:starters"))
        for starter in starters.STARTERS:
            url = reverse("training:starter", args=[starter.slug])
            self.assertContains(page, url)
            detail = self.client.get(url)
            self.assertContains(detail, starter.days[0][1][0][0])
            self.assertContains(detail, starter.based_on[0][1])
        self.assertEqual(self.client.get(reverse("training:starter", args=["nope"])).status_code, 404)
        self.assertFalse(Template.objects.exists())  # looking never adds anything

    def test_adding_one_makes_the_trainers_own_editable_copy(self):
        starter = starters.STARTERS[0]
        self.client.force_login(self.tara)
        response = self.client.post(reverse("training:starter", args=[starter.slug]))
        template = Template.objects.get()
        self.assertRedirects(response, reverse("training:template", args=[template.pk]))
        self.assertEqual((template.trainer, template.gym, template.name), (self.tara, self.gym, starter.name))
        copied = tuple(
            (day.name, tuple((i.exercise.name, i.target_sets, i.target_reps) for i in day.ordered_items))
            for day in services.plan_outline(template)
        )
        self.assertEqual(copied, starter.days)

        # Another trainer can't open it, and changing it doesn't change the starter.
        self.client.force_login(self.tom)
        self.assertEqual(self.client.get(reverse("training:template", args=[template.pk])).status_code, 404)
        TemplateExercise.objects.filter(day__template=template).update(target_sets=9)
        second = services.add_starter(starter, self.tom, self.gym)
        self.assertEqual(services.plan_outline(second)[0].ordered_items[0].target_sets, starter.days[0][1][0][1])

    def test_a_copied_starter_can_be_assigned(self):
        template = services.add_starter(starters.STARTERS[1], self.tara, self.gym)
        program = services.assign_template(template, self.priya, self.tara)
        self.assertEqual(program.days.count(), len(starters.STARTERS[1].days))

    def test_only_trainers(self):
        url = reverse("training:starter", args=[starters.STARTERS[0].slug])
        for person in (self.owner, self.priya):
            self.client.force_login(person)
            self.assertEqual(self.client.get(reverse("training:starters")).status_code, 403)
            self.assertEqual(self.client.post(url).status_code, 403)
        self.assertFalse(Template.objects.exists())


class TemplateBuilderTests(TrainingTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.tara)

    def test_build_a_template_through_the_pages(self):
        response = self.client.post(reverse("training:templates"), {"name": "Push pull legs"})
        template = Template.objects.get(name="Push pull legs")
        self.assertRedirects(response, reverse("training:template", args=[template.pk]))
        self.assertEqual((template.trainer, template.gym), (self.tara, self.gym))

        self.client.post(reverse("training:template_day_add", args=[template.pk]), {"day-name": "Day A · Push"})
        day = template.days.get()
        pick = self.client.get(reverse("training:template_item_pick", args=[template.pk, day.pk]), {"q": "bench"})
        self.assertContains(pick, "Barbell bench press")

        url = reverse("training:template_item_add", args=[template.pk, day.pk, self.bench.pk])
        response = self.client.post(url, {"target_sets": "4", "target_reps": "6", "target_weight_kg": "50"})
        self.assertRedirects(response, reverse("training:template", args=[template.pk]))
        item = TemplateExercise.objects.get(day=day)
        self.assertEqual((item.target_sets, item.target_reps, item.target_weight_kg), (4, 6, Decimal("50")))

        # Weight is optional (bodyweight exercises).
        pushup = Exercise.objects.get(name="Push-up")
        self.client.post(
            reverse("training:template_item_add", args=[template.pk, day.pk, pushup.pk]),
            {"target_sets": "3", "target_reps": "15", "target_weight_kg": ""},
        )
        self.assertIsNone(TemplateExercise.objects.get(exercise=pushup).target_weight_kg)

        page = self.client.get(reverse("training:template", args=[template.pk]))
        self.assertContains(page, "Day A · Push")
        self.assertContains(page, "4 × 6 · 50 kg")

    def test_edit_move_and_remove(self):
        template = self.make_template()
        day_a, day_b = template.days.all()
        self.client.post(reverse("training:template_day_move", args=[template.pk, day_b.pk]), {"up": "1"})
        self.assertEqual([d.name for d in template.days.all()], ["Day B · Push", "Day A · Legs"])

        item = day_a.items.get()
        self.client.post(
            reverse("training:template_item", args=[template.pk, item.pk]),
            {"target_sets": "5", "target_reps": "5", "target_weight_kg": "45"},
        )
        item.refresh_from_db()
        self.assertEqual((item.target_sets, item.target_weight_kg), (5, Decimal("45")))

        self.client.post(reverse("training:template_item", args=[template.pk, item.pk]), {"delete": "1"})
        self.assertFalse(day_a.items.exists())
        self.client.post(reverse("training:template_day", args=[template.pk, day_a.pk]), {"delete": "1"})
        self.assertEqual(template.days.count(), 1)

    def test_bad_targets_are_refused(self):
        template = self.make_template()
        item = TemplateExercise.objects.filter(day__template=template).first()
        response = self.client.post(
            reverse("training:template_item", args=[template.pk, item.pk]),
            {"target_sets": "0", "target_reps": "10", "target_weight_kg": "-5"},
        )
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.target_sets, 3)

    def test_templates_belong_to_the_trainer(self):
        # PRD section 7: "Own templates only". Another trainer at the same gym,
        # the owner and members can't open or change it.
        template = self.make_template()
        day = template.days.first()
        item = TemplateExercise.objects.filter(day=day).first()
        self.client.force_login(self.tom)
        for url in (
            reverse("training:template", args=[template.pk]),
            reverse("training:template_day", args=[template.pk, day.pk]),
            reverse("training:template_item", args=[template.pk, item.pk]),
            reverse("training:template_item_pick", args=[template.pk, day.pk]),
        ):
            with self.subTest(url):
                self.assertEqual(self.client.get(url).status_code, 404)
        response = self.client.post(reverse("training:template_delete", args=[template.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertNotContains(self.client.get(reverse("training:templates")), "Beginner split")

    def test_cannot_add_another_gyms_custom_exercise(self):
        template = self.make_template()
        theirs = Exercise.objects.create(gym=self.other_gym, name="Their move", muscle_group="core", equipment="other")
        url = reverse("training:template_item_add", args=[template.pk, template.days.first().pk, theirs.pk])
        response = self.client.post(url, {"target_sets": "3", "target_reps": "10"})
        self.assertEqual(response.status_code, 404)


# --- Assigning a template as the member's own copy (T3) --------------------------------------


class AssignTests(TrainingTestCase):
    def setUp(self):
        super().setUp()
        self.template = self.make_template()
        self.client.force_login(self.tara)

    def assign(self, member, template=None):
        return self.client.post(
            reverse("training:assign", args=[member.pk]), {"template": (template or self.template).pk}
        )

    def test_trainer_builds_a_template_and_assigns_it_to_two_members(self):
        # PRD section 10, "done when" for this feature.
        self.assertRedirects(self.assign(self.priya), reverse("training:client", args=[self.priya.pk]))
        self.assign(self.rahul)
        priya_program = Program.objects.get(user=self.priya)
        rahul_program = Program.objects.get(user=self.rahul)
        self.assertNotEqual(priya_program.pk, rahul_program.pk)
        for program in (priya_program, rahul_program):
            with self.subTest(program.user.email):
                self.assertEqual(program.status, Program.Status.ACTIVE)
                self.assertEqual((program.source_template, program.assigned_by), (self.template, self.tara))
                self.assertEqual(
                    [d.name for d in program.days.all()], ["Day A · Legs", "Day B · Push"]
                )
                squat = ProgramExercise.objects.get(day__program=program, exercise=self.squat)
                self.assertEqual((squat.target_sets, squat.target_reps, squat.target_weight_kg), (3, 5, Decimal("40")))

    def test_copy_and_template_never_change_each_other(self):
        self.assign(self.priya)
        program = Program.objects.get(user=self.priya)
        copy_squat = ProgramExercise.objects.get(day__program=program, exercise=self.squat)
        template_squat = TemplateExercise.objects.get(day__template=self.template, exercise=self.squat)

        # T4 on the copy: raise Priya's squat to 45 kg.
        self.client.post(
            reverse("training:program_item", args=[program.pk, copy_squat.pk]),
            {"target_sets": "3", "target_reps": "5", "target_weight_kg": "45"},
        )
        template_squat.refresh_from_db()
        self.assertEqual(template_squat.target_weight_kg, Decimal("40"))

        # And the other way: editing the template leaves the copy alone.
        self.client.post(
            reverse("training:template_item", args=[self.template.pk, template_squat.pk]),
            {"target_sets": "5", "target_reps": "5", "target_weight_kg": "60"},
        )
        services.add_day(self.template, "Day C · Pull")
        copy_squat.refresh_from_db()
        self.assertEqual((copy_squat.target_sets, copy_squat.target_weight_kg), (3, Decimal("45")))
        self.assertEqual(program.days.count(), 2)

    def test_deleting_the_template_keeps_assigned_programs(self):
        self.assign(self.priya)
        self.client.post(reverse("training:template_delete", args=[self.template.pk]))
        program = Program.objects.get(user=self.priya)
        self.assertIsNone(program.source_template)
        self.assertEqual(ProgramExercise.objects.filter(day__program=program).count(), 2)

    def test_new_program_archives_the_old_one(self):
        self.assign(self.priya)
        second = self.make_template(name="Strength block")
        self.assign(self.priya, second)
        programs = Program.objects.filter(user=self.priya)
        self.assertEqual(programs.count(), 2)
        self.assertEqual(programs.filter(status=Program.Status.ACTIVE).get().name, "Strength block")
        old = programs.get(name="Beginner split")
        self.assertEqual(old.status, Program.Status.ARCHIVED)
        self.assertIsNotNone(old.archived_at)

    def test_cannot_assign_to_someone_who_is_not_their_client(self):
        stranger = self.person("stranger@example.com", "Stranger", Role.MEMBER)
        self.assertEqual(self.assign(stranger).status_code, 404)
        self.assertFalse(Program.objects.exists())

    def test_cannot_assign_another_trainers_template(self):
        toms = self.make_template(trainer=self.tom, name="Tom's plan")
        self.assign(self.priya, toms)
        self.assertFalse(Program.objects.exists())
        with self.assertRaises(services.NotAllowed):
            services.assign_template(toms, self.priya, self.tara)


# --- Editing a member's program, and who may (T4, PRD section 7) ------------------------------


class ProgramAccessTests(TrainingTestCase):
    def setUp(self):
        super().setUp()
        self.program = services.assign_template(self.make_template(), self.priya, self.tara)
        self.item = ProgramExercise.objects.filter(day__program=self.program).first()
        self.edit_url = reverse("training:program", args=[self.program.pk])
        self.item_url = reverse("training:program_item", args=[self.program.pk, self.item.pk])

    def test_assigned_trainer_edits_the_program(self):
        self.client.force_login(self.tara)
        self.assertEqual(self.client.get(self.edit_url).status_code, 200)
        self.client.post(self.item_url, {"target_sets": "4", "target_reps": "5", "target_weight_kg": "45"})
        self.item.refresh_from_db()
        self.assertEqual(self.item.target_weight_kg, Decimal("45"))

    def test_other_trainer_owner_and_member_cannot_edit(self):
        for person in (self.tom, self.otto):
            with self.subTest(person.email):
                self.client.force_login(person)
                self.assertEqual(self.client.get(self.edit_url).status_code, 404)
                self.assertEqual(self.client.get(reverse("training:client", args=[self.priya.pk])).status_code, 404)
        for person in (self.owner, self.priya):
            with self.subTest(person.email):
                self.client.force_login(person)
                self.assertEqual(self.client.get(self.edit_url).status_code, 403)

    def test_reassignment_moves_access_at_once(self):
        # PRD section 7: "the old trainer loses access immediately".
        services.assign_trainer(self.priya, self.gym, self.tom)
        self.assertFalse(is_assigned_trainer(self.tara, self.priya))
        self.assertTrue(is_assigned_trainer(self.tom, self.priya))

        self.client.force_login(self.tara)
        self.assertEqual(self.client.get(self.edit_url).status_code, 404)
        self.assertNotContains(self.client.get(reverse("training:clients")), "Priya Sharma")

        self.client.force_login(self.tom)
        self.assertEqual(self.client.get(self.edit_url).status_code, 200)
        self.assertContains(self.client.get(reverse("training:clients")), "Priya Sharma")

        # "The member keeps everything, including the program copy."
        self.program.refresh_from_db()
        self.assertEqual((self.program.user, self.program.status), (self.priya, Program.Status.ACTIVE))
        # History of who trained whom is kept, not deleted.
        self.assertEqual(TrainerAssignment.objects.filter(member=self.priya).count(), 2)

    def test_member_leaving_the_gym_ends_trainer_access(self):
        # PRD section 7: the owner ends their member role.
        GymRole.objects.filter(user=self.priya, gym=self.gym, role=Role.MEMBER).update(
            status=Status.ENDED, ended_at=timezone.now()
        )
        self.assertNotIn(self.priya, clients_of(self.tara))
        self.client.force_login(self.tara)
        self.assertEqual(self.client.get(self.edit_url).status_code, 404)
        self.assertEqual(self.client.get(reverse("training:client", args=[self.priya.pk])).status_code, 404)
        # The member keeps their program.
        self.assertTrue(Program.objects.filter(pk=self.program.pk, user=self.priya).exists())

    def test_trainer_leaving_the_gym_ends_their_access(self):
        GymRole.objects.filter(user=self.tara, role=Role.TRAINER).update(status=Status.ENDED)
        self.assertFalse(is_assigned_trainer(self.tara, self.priya))

    def test_archived_programs_are_read_only(self):
        services.assign_template(self.make_template(name="Next block"), self.priya, self.tara)
        self.client.force_login(self.tara)
        self.assertEqual(self.client.get(self.edit_url).status_code, 404)

    def test_trainer_sees_the_members_name_only(self):
        # PRD section 7: profile for the assigned trainer is "Name only".
        self.client.force_login(self.tara)
        page = self.client.get(reverse("training:client", args=[self.priya.pk]))
        self.assertContains(page, "Priya Sharma")
        self.assertNotContains(page, "priya@example.com")
        self.assertNotContains(page, "9876543210")


# --- Trainer assignment by the owner (O5, O7, O8, O9) -----------------------------------------


class OwnerAssignsTrainerTests(TrainingTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.owner)

    def test_owner_changes_a_members_trainer(self):
        url = reverse("memberships:member_trainer", args=[self.priya.pk])
        self.assertRedirects(self.client.post(url, {"trainer": self.tom.pk}), reverse("memberships:member", args=[self.priya.pk]))
        self.assertEqual(services.current_trainer(self.priya, self.gym), self.tom)
        old = TrainerAssignment.objects.get(member=self.priya, trainer=self.tara)
        self.assertIsNotNone(old.ended_at)

        # "No trainer" removes it.
        self.client.post(url, {"trainer": ""})
        self.assertIsNone(services.current_trainer(self.priya, self.gym))
        self.assertFalse(is_assigned_trainer(self.tom, self.priya))

    def test_owner_cannot_pick_another_gyms_trainer(self):
        self.client.post(reverse("memberships:member_trainer", args=[self.priya.pk]), {"trainer": self.otto.pk})
        self.assertEqual(services.current_trainer(self.priya, self.gym), self.tara)
        with self.assertRaises(services.NotAllowed):
            services.assign_trainer(self.priya, self.gym, self.otto)

    def test_picking_the_same_trainer_again_changes_nothing(self):
        before = TrainerAssignment.objects.get(member=self.priya)
        services.assign_trainer(self.priya, self.gym, self.tara)
        self.assertEqual(TrainerAssignment.objects.get(member=self.priya), before)

    def test_approve_with_a_trainer(self):
        neha = make_user("neha@example.com", name="Neha Pending")
        role = GymRole.objects.create(user=neha, gym=self.gym, role=Role.MEMBER, status=Status.PENDING)
        plan = MembershipPlan.objects.create(gym=self.gym, name="Monthly", duration_days=30, price=1500)
        self.client.post(
            reverse("gyms:approve", args=[role.pk]),
            {"plan": plan.pk, "start_date": "2026-12-20", "trainer": self.tom.pk},
        )
        self.assertTrue(is_assigned_trainer(self.tom, neha))

    def test_member_list_shows_trainer_and_filters_by_trainer(self):
        services.assign_trainer(self.rahul, self.gym, self.tom)
        page = self.client.get(reverse("memberships:members"))
        self.assertContains(page, "Tara Trainer")
        self.assertContains(page, "Tom Trainer")
        toms = self.client.get(reverse("memberships:members"), {"trainer": self.tom.pk})
        self.assertContains(toms, "Rahul Mehta")
        self.assertNotContains(toms, "Priya Sharma")

    def test_home_shows_clients_per_trainer(self):
        load = {t.name: t.client_count for t in services.clients_per_trainer(self.gym)}
        self.assertEqual(load, {"Tara Trainer": 2, "Tom Trainer": 0})
        page = self.client.get(reverse("core:home"))
        self.assertContains(page, "Clients per trainer")
        self.assertContains(page, "2 clients")

    def test_only_owners_assign_trainers(self):
        self.client.force_login(self.tara)
        response = self.client.post(reverse("memberships:member_trainer", args=[self.priya.pk]), {"trainer": self.tara.pk})
        self.assertEqual(response.status_code, 403)


class TrainerPageAccessTests(TrainingTestCase):
    def test_non_trainers_are_refused(self):
        for person in (self.owner, self.priya):
            self.client.force_login(person)
            for name in ("training:clients", "training:templates", "training:exercises"):
                with self.subTest(person=person.email, page=name):
                    self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_client_list_shows_only_own_clients(self):
        services.assign_trainer(self.rahul, self.gym, self.tom)
        self.client.force_login(self.tara)
        page = self.client.get(reverse("training:clients"))
        self.assertContains(page, "Priya Sharma")
        self.assertNotContains(page, "Rahul Mehta")
