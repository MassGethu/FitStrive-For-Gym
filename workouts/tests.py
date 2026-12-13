"""
Tests for the Today screen and logging (PRD M1-M4): the suggested next day,
prefill from last time, saving a finished workout once even when the phone
sends it twice, refusing data that isn't the person's own, personal bests,
and who can see a session (PRD section 7).

The in-browser part (saving on the phone, retrying) is JavaScript and is
checked by hand; these tests cover everything the server decides.

Run with: python manage.py test workouts
"""

import datetime
import json
import uuid
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from gyms.models import Gym, GymRole
from gyms.tests import make_user
from training import services as training_services
from training.models import Exercise, Program, Template

from . import services
from .models import SetLog, WorkoutSession

Role, Status = GymRole.Role, GymRole.Status


class WorkoutTestCase(TestCase):
    """Iron Temple: trainer Tara, member Priya with a two-day program, member Rahul with none."""

    def setUp(self):
        self.gym = Gym.objects.create(name="Iron Temple")
        self.tara = self.person("tara@example.com", "Tara Trainer", Role.TRAINER)
        self.priya = self.person("priya@example.com", "Priya Sharma", Role.MEMBER)
        self.rahul = self.person("rahul@example.com", "Rahul Mehta", Role.MEMBER)
        training_services.assign_trainer(self.priya, self.gym, self.tara)

        self.squat = Exercise.objects.get(name="Back squat", gym__isnull=True)
        self.bench = Exercise.objects.get(name="Barbell bench press", gym__isnull=True)
        template = Template.objects.create(trainer=self.tara, gym=self.gym, name="Beginner split")
        day_a = training_services.add_day(template, "Day A · Legs")
        training_services.add_item(day_a, self.squat, 3, 5, Decimal("40"))
        day_b = training_services.add_day(template, "Day B · Push")
        training_services.add_item(day_b, self.bench, 3, 8)
        self.program = training_services.assign_template(template, self.priya, self.tara)
        self.day_a, self.day_b = list(self.program.days.all())

    def person(self, email, name, role, gym=None):
        user = make_user(email, name=name)
        GymRole.objects.create(user=user, gym=gym or self.gym, role=role, status=Status.ACTIVE)
        return user

    def payload(self, day=None, sets=None, exercise=None, started=None, minutes=45, **extra):
        """A finished workout as the phone sends it: by default 2 done squat sets and 1 not done."""
        started = started or timezone.now() - datetime.timedelta(hours=1)
        data = {
            "clientId": str(uuid.uuid4()),
            "programDayId": day.pk if day else None,
            "startedAt": started.isoformat(),
            "endedAt": (started + datetime.timedelta(minutes=minutes)).isoformat(),
            "exercises": [
                {
                    "exerciseId": (exercise or self.squat).pk,
                    "sets": sets
                    if sets is not None
                    else [
                        {"reps": 5, "weight": 40, "done": True},
                        {"reps": 5, "weight": 42.5, "done": True},
                        {"reps": 5, "weight": 45, "done": False},
                    ],
                }
            ],
        }
        data.update(extra)
        return data

    def post_sync(self, data):
        return self.client.post(reverse("workouts:sync"), json.dumps(data), content_type="application/json")


# --- Saving a finished workout (M3) -------------------------------------------------------------


class RecordSessionTests(WorkoutTestCase):
    def test_saves_only_done_sets_under_the_person(self):
        saved = services.record_session(self.priya, self.payload(self.day_a))
        session = saved.session
        self.assertTrue(saved.created)
        self.assertEqual(session.user, self.priya)
        self.assertEqual(session.gym, self.gym)
        self.assertEqual(session.title, "Day A · Legs")
        self.assertEqual(
            [(s.set_no, s.reps, s.weight_kg) for s in session.sets.all()],
            [(1, 5, Decimal("40.00")), (2, 5, Decimal("42.50"))],
        )

    def test_same_workout_sent_twice_is_saved_once(self):
        data = self.payload(self.day_a)
        first = services.record_session(self.priya, data)
        again = services.record_session(self.priya, data)
        self.assertFalse(again.created)
        self.assertEqual(again.session, first.session)
        self.assertEqual(WorkoutSession.objects.count(), 1)
        self.assertEqual(SetLog.objects.count(), 2)

    def test_empty_workout_and_bodyweight_sets(self):
        data = self.payload(sets=[{"reps": 12, "weight": None, "done": True}])
        session = services.record_session(self.priya, data).session
        self.assertEqual(session.title, "Workout")
        self.assertIsNone(session.program_day)
        self.assertIsNone(session.sets.get().weight_kg)

    def test_refuses_someone_elses_program_day(self):
        with self.assertRaises(services.SyncError):
            services.record_session(self.rahul, self.payload(self.day_a))
        self.assertFalse(WorkoutSession.objects.exists())

    def test_refuses_another_gyms_custom_exercise(self):
        other = Gym.objects.create(name="Other Gym")
        secret = Exercise.objects.create(name="Their own lift", gym=other, muscle_group="chest", equipment="other")
        with self.assertRaises(services.SyncError):
            services.record_session(self.priya, self.payload(exercise=secret))

    def test_refuses_numbers_out_of_range(self):
        for bad in ({"reps": -1, "weight": 40}, {"reps": 5, "weight": 5000}, {"reps": "lots", "weight": 1}):
            with self.subTest(bad=bad), self.assertRaises(services.SyncError):
                services.record_session(self.priya, self.payload(sets=[{**bad, "done": True}]))
        self.assertFalse(WorkoutSession.objects.exists())

    def test_clock_in_the_future_and_long_sessions_are_capped(self):
        future = timezone.now() + datetime.timedelta(days=2)
        session = services.record_session(self.priya, self.payload(started=future)).session
        self.assertLessEqual(session.started_at, timezone.now())
        long = services.record_session(
            self.priya, self.payload(started=timezone.now() - datetime.timedelta(days=2), minutes=60 * 30)
        ).session
        self.assertEqual(long.ended_at - long.started_at, services.AUTO_CLOSE_AFTER)

    def test_auto_closed_flag_is_kept(self):
        session = services.record_session(self.priya, self.payload(autoClosed=True)).session
        self.assertTrue(session.auto_closed)

    def test_workout_on_a_day_of_an_archived_program_still_saves(self):
        # Started before the trainer assigned a new program, finished after.
        template = Template.objects.create(trainer=self.tara, gym=self.gym, name="New plan")
        training_services.add_day(template, "Full body")
        training_services.assign_template(template, self.priya, self.tara)
        session = services.record_session(self.priya, self.payload(self.day_a)).session
        self.assertEqual(session.program_day, self.day_a)


class SyncEndpointTests(WorkoutTestCase):
    def test_member_syncs_and_gets_summary_url(self):
        self.client.force_login(self.priya)
        response = self.post_sync(self.payload(self.day_a))
        self.assertEqual(response.status_code, 201)
        session = WorkoutSession.objects.get()
        self.assertEqual(response.json()["url"], reverse("workouts:session", args=[session.pk]))

    def test_repeat_answers_200(self):
        self.client.force_login(self.priya)
        data = self.payload()
        self.post_sync(data)
        self.assertEqual(self.post_sync(data).status_code, 200)

    def test_logged_out_gets_401_json_not_a_redirect(self):
        # The phone must keep the workout and ask to log in, not follow a redirect.
        response = self.post_sync(self.payload())
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"], "login")

    def test_bad_json_and_bad_data_are_400(self):
        self.client.force_login(self.priya)
        bad = self.client.post(reverse("workouts:sync"), "not json", content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.post_sync({"clientId": "nope"}).status_code, 400)

    def test_trainer_without_member_role_cannot_log(self):
        self.client.force_login(self.tara)
        self.assertEqual(self.post_sync(self.payload()).status_code, 403)

    def test_member_who_left_cannot_log(self):
        GymRole.objects.filter(user=self.priya).update(status=Status.ENDED)
        self.client.force_login(self.priya)
        self.assertEqual(self.post_sync(self.payload()).status_code, 403)


# --- Today screen and prefill (M1, M2) -----------------------------------------------------------


class TodayTests(WorkoutTestCase):
    def test_suggests_first_day_then_the_one_after_the_last_logged(self):
        self.assertEqual(services.suggested_day(self.priya, self.program), self.day_a)
        services.record_session(self.priya, self.payload(self.day_a))
        self.assertEqual(services.suggested_day(self.priya, self.program), self.day_b)
        services.record_session(self.priya, self.payload(self.day_b, exercise=self.bench))
        # After the last day it wraps round to the first.
        self.assertEqual(services.suggested_day(self.priya, self.program), self.day_a)

    def test_today_page_shows_suggested_day_and_empty_workout(self):
        self.client.force_login(self.priya)
        response = self.client.get(reverse("workouts:today"))
        self.assertContains(response, "Start Day A · Legs")
        self.assertContains(response, "Start empty workout")

    def test_member_without_program_can_still_log(self):
        self.client.force_login(self.rahul)
        response = self.client.get(reverse("workouts:today"))
        self.assertContains(response, "No program yet")
        self.assertEqual(self.client.get(reverse("workouts:workout")).status_code, 200)

    def test_prefill_uses_target_first_then_last_time(self):
        plan = services.day_plan(self.priya, self.day_a)
        self.assertEqual(plan[0]["sets"], [{"reps": 5, "weight": 40, "done": False}] * 3)
        services.record_session(self.priya, self.payload(self.day_a))  # 5×40, 5×42.5 done
        plan = services.day_plan(self.priya, self.day_a)
        # Three sets, as the target says; the third repeats last time's last set.
        self.assertEqual(
            [(s["reps"], s["weight"]) for s in plan[0]["sets"]],
            [(5, 40), (5, 42.5), (5, 42.5)],
        )

    def test_history_prefill_is_per_person(self):
        services.record_session(self.priya, self.payload())
        self.assertIn(self.squat.pk, services.history_prefill(self.priya))
        self.assertEqual(services.history_prefill(self.rahul), {})

    def test_cannot_open_someone_elses_program_day(self):
        self.client.force_login(self.rahul)
        response = self.client.get(reverse("workouts:workout"), {"day": self.day_a.pk})
        self.assertEqual(response.status_code, 404)

    def test_cannot_open_a_day_of_an_archived_program(self):
        Program.objects.filter(pk=self.program.pk).update(status=Program.Status.ARCHIVED)
        self.client.force_login(self.priya)
        response = self.client.get(reverse("workouts:workout"), {"day": self.day_a.pk})
        self.assertEqual(response.status_code, 404)

    def test_logging_page_carries_plan_in_config(self):
        self.client.force_login(self.priya)
        response = self.client.get(reverse("workouts:workout"), {"day": self.day_a.pk})
        config = response.context["config"]
        self.assertEqual(config["day"]["id"], self.day_a.pk)
        self.assertEqual(config["exercises"][0]["name"], "Back squat")
        self.assertContains(response, 'id="log-config"')


# --- Summary and personal bests (M4) ----------------------------------------------------------------


class SummaryTests(WorkoutTestCase):
    def log(self, sets, days_ago):
        started = timezone.now() - datetime.timedelta(days=days_ago)
        data = self.payload(sets=[{**s, "done": True} for s in sets], started=started)
        return services.record_session(self.priya, data).session

    def test_first_time_is_not_a_personal_best(self):
        session = self.log([{"reps": 5, "weight": 40}], days_ago=3)
        self.assertFalse(services.summary(session)[0].is_new_best)

    def test_heavier_set_is_a_new_best(self):
        self.log([{"reps": 5, "weight": 40}], days_ago=3)
        session = self.log([{"reps": 5, "weight": 40}, {"reps": 3, "weight": 45}], days_ago=1)
        block = services.summary(session)[0]
        self.assertTrue(block.is_new_best)
        self.assertEqual(block.best.weight_kg, Decimal("45.00"))
        self.assertEqual(block.previous_best.weight_kg, Decimal("40.00"))

    def test_more_reps_at_same_weight_is_a_best_and_lighter_is_not(self):
        self.log([{"reps": 5, "weight": 40}], days_ago=3)
        more = self.log([{"reps": 6, "weight": 40}], days_ago=2)
        lighter = self.log([{"reps": 12, "weight": 30}], days_ago=1)
        self.assertTrue(services.summary(more)[0].is_new_best)
        self.assertFalse(services.summary(lighter)[0].is_new_best)

    def test_summary_page_shows_best(self):
        self.log([{"reps": 5, "weight": 40}], days_ago=3)
        session = self.log([{"reps": 5, "weight": 42.5}], days_ago=1)
        self.client.force_login(self.priya)
        response = self.client.get(reverse("workouts:session", args=[session.pk]) + "?done=1")
        self.assertContains(response, "New personal best")
        self.assertContains(response, "5 × 42.5 kg")


# --- Who can see a session (PRD section 7) ---------------------------------------------------------


class SessionAccessTests(WorkoutTestCase):
    def setUp(self):
        super().setUp()
        self.session = services.record_session(self.priya, self.payload(self.day_a)).session
        self.url = reverse("workouts:session", args=[self.session.pk])

    def test_owner_of_the_workout_sees_it(self):
        self.client.force_login(self.priya)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_another_member_gets_404(self):
        self.client.force_login(self.rahul)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_session_survives_leaving_the_gym_and_program_changes(self):
        # Rule 1: the workout is the person's. Leaving, or the program being
        # deleted, doesn't remove it.
        GymRole.objects.filter(user=self.priya).update(status=Status.ENDED)
        self.program.delete()
        self.session.refresh_from_db()
        self.assertIsNone(self.session.program_day)
        self.assertEqual(self.session.sets.count(), 2)

    def test_logged_out_is_sent_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])
