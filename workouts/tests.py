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
from core.permissions import owner_activity, own_sessions, sessions_visible_to

from .models import SessionComment, SetLog, WorkoutSession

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
        self.assertContains(response, "Day A · Legs: how are you feeling?")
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
        self.assertContains(response, "New best")
        self.assertContains(response, "2.5 kg more")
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


# =====================================================================================================
# Feature 6: history, progress and the trainer and owner views (M5-M7, T5-T8, O9)
# =====================================================================================================


class HistoryTestCase(WorkoutTestCase):
    """Adds Tom, a second trainer, and the gym's owner Olga, to the logging setup."""

    def setUp(self):
        super().setUp()
        self.tom = self.person("tom@example.com", "Tom Trainer", Role.TRAINER)
        self.olga = self.person("olga@example.com", "Olga Owner", Role.OWNER)

    def log(self, user=None, sets=None, days_ago=0, day=None, exercise=None):
        # An hour before now, but never before the start of that local day: between
        # midnight and 1am "an hour ago" would be yesterday (or last week on a Monday),
        # and the "this week" and "days since" tests would fail.
        now = timezone.localtime() - datetime.timedelta(days=days_ago)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        started = max(now - datetime.timedelta(hours=1), day_start)
        data = self.payload(day=day, exercise=exercise, started=started,
                            sets=[{**s, "done": True} for s in sets] if sets else None)
        return services.record_session(user or self.priya, data).session


class MemberHistoryTests(HistoryTestCase):
    def test_history_lists_own_sessions_only(self):
        mine = self.log()
        theirs = self.log(user=self.rahul)
        self.client.force_login(self.priya)
        response = self.client.get(reverse("workouts:history"))
        self.assertContains(response, reverse("workouts:session", args=[mine.pk]))
        self.assertNotContains(response, reverse("workouts:session", args=[theirs.pk]))

    def test_member_edits_a_set_and_removes_one(self):
        session = self.log(sets=[{"reps": 5, "weight": 40}, {"reps": 5, "weight": 42.5}, {"reps": 5, "weight": 45}])
        first, second, third = session.sets.all()
        self.client.force_login(self.priya)
        data = {"form-TOTAL_FORMS": "3", "form-INITIAL_FORMS": "3"}
        for i, (s, reps, weight, delete) in enumerate(
            [(first, 6, "40", False), (second, 5, "42.5", True), (third, 5, "47.5", False)]
        ):
            data |= {f"form-{i}-id": s.pk, f"form-{i}-reps": reps, f"form-{i}-weight_kg": weight}
            if delete:
                data[f"form-{i}-DELETE"] = "on"
        response = self.client.post(reverse("workouts:session_edit", args=[session.pk]), data)
        self.assertRedirects(response, reverse("workouts:session", args=[session.pk]))
        self.assertEqual(
            [(s.set_no, s.reps, s.weight_kg) for s in session.sets.all()],
            [(1, 6, Decimal("40.00")), (2, 5, Decimal("47.50"))],  # renumbered after the removal
        )

    def test_edit_refuses_out_of_range_numbers(self):
        session = self.log()
        s = session.sets.first()
        self.client.force_login(self.priya)
        data = {"form-TOTAL_FORMS": "1", "form-INITIAL_FORMS": "1",
                "form-0-id": s.pk, "form-0-reps": 5, "form-0-weight_kg": "5000"}
        self.client.post(reverse("workouts:session_edit", args=[session.pk]), data)
        s.refresh_from_db()
        self.assertEqual(s.weight_kg, Decimal("40.00"))

    def test_member_deletes_own_session_after_confirming(self):
        session = self.log()
        self.client.force_login(self.priya)
        url = reverse("workouts:session_delete", args=[session.pk])
        self.assertContains(self.client.get(url), "can't be undone")
        self.assertTrue(WorkoutSession.objects.filter(pk=session.pk).exists())  # GET deletes nothing
        self.client.post(url)
        self.assertFalse(WorkoutSession.objects.filter(pk=session.pk).exists())

    def test_cannot_edit_or_delete_someone_elses_session(self):
        session = self.log(user=self.rahul)
        self.client.force_login(self.priya)
        for name in ("workouts:session", "workouts:session_edit", "workouts:session_delete"):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name, args=[session.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("workouts:session_delete", args=[session.pk])).status_code, 404)
        self.assertTrue(WorkoutSession.objects.filter(pk=session.pk).exists())

    def test_trainer_cannot_edit_clients_session(self):
        # PRD section 7: the trainer may view, comment and log on behalf, not edit.
        session = self.log()
        self.client.force_login(self.tara)
        self.assertEqual(self.client.get(reverse("workouts:session_edit", args=[session.pk])).status_code, 404)

    def test_member_who_left_keeps_history_progress_and_comments(self):
        session = self.log()
        services.save_comment(session, self.tara, "Great depth today")
        GymRole.objects.filter(user=self.priya).update(status=Status.ENDED)
        self.client.force_login(self.priya)
        self.assertContains(self.client.get(reverse("workouts:history")), session.title)
        self.assertContains(self.client.get(reverse("workouts:session", args=[session.pk])), "Great depth today")
        self.assertContains(self.client.get(reverse("workouts:progress")), "Back squat")
        # ...but can't log new workouts here.
        self.assertEqual(self.client.get(reverse("workouts:today")).status_code, 403)


class ProgressTests(HistoryTestCase):
    def test_best_and_vs_first_session(self):
        self.log(sets=[{"reps": 5, "weight": 40}], days_ago=10)
        self.log(sets=[{"reps": 5, "weight": 45}, {"reps": 8, "weight": 40}], days_ago=5)
        self.log(sets=[{"reps": 3, "weight": 50}], days_ago=1)
        squat = services.progress(own_sessions(self.priya))[0]
        self.assertEqual(squat.best.weight_kg, Decimal("50.00"))
        self.assertEqual(squat.session_count, 3)
        self.assertEqual(squat.vs_first, "+10 kg vs your first session (40 kg)")
        self.assertEqual(squat.chart["count"], 3)

    def test_bodyweight_progress_counts_reps(self):
        self.log(sets=[{"reps": 8, "weight": None}], days_ago=3)
        self.log(sets=[{"reps": 12, "weight": None}], days_ago=1)
        pushups = services.progress(own_sessions(self.priya))[0]
        self.assertEqual(pushups.vs_first, "+4 reps vs your first session (8)")

    def test_one_session_has_no_chart(self):
        self.log()
        self.assertIsNone(services.progress(own_sessions(self.priya))[0].chart)

    def test_weekly_counts_cover_five_weeks_and_zero_is_just_zero(self):
        self.log(days_ago=0)
        self.log(days_ago=14)
        weeks = services.weekly_counts(own_sessions(self.priya))
        self.assertEqual(len(weeks), 5)
        self.assertTrue(weeks[0]["is_current"])
        self.assertEqual(sum(w["count"] for w in weeks), 2)
        self.assertIn(0, [w["count"] for w in weeks])

    def test_progress_page_has_no_streak_words(self):
        self.log()
        self.client.force_login(self.priya)
        page = self.client.get(reverse("workouts:progress")).content.decode().lower()
        page = page.split("<main", 1)[1]  # the menu around it links to the opt-in leaderboard (M14)
        for word in ("streak", "missed", "rank", "leaderboard"):
            self.assertNotIn(word, page)


class MyGymTests(HistoryTestCase):
    def test_shows_trainer_plan_and_end_date(self):
        from memberships.models import MembershipPlan
        from memberships.services import create_membership

        plan = MembershipPlan.objects.create(gym=self.gym, name="Quarterly", duration_days=90, price=Decimal("4500"))
        membership = create_membership(self.priya, self.gym, plan, timezone.localdate())
        self.client.force_login(self.priya)
        response = self.client.get(reverse("workouts:my_gym"))
        self.assertContains(response, "Tara Trainer")
        self.assertContains(response, "Quarterly")
        self.assertContains(response, f"{membership.end_date:%-d %b %Y}")


# --- Trainer (T5-T8) and section 7 ----------------------------------------------------------------


class TrainerClientTests(HistoryTestCase):
    def test_client_list_sorted_longest_since_last_workout_first(self):
        training_services.assign_trainer(self.rahul, self.gym, self.tara)
        anil = self.person("anil@example.com", "Anil Kumar", Role.MEMBER)
        training_services.assign_trainer(anil, self.gym, self.tara)
        self.log(user=self.priya, days_ago=1)
        self.log(user=self.rahul, days_ago=6)
        rows = services.client_rows(self.tara, self.gym)
        # Anil never logged, so he's first; then Rahul (6 days), then Priya (1 day).
        self.assertEqual([r.user for r in rows], [anil, self.rahul, self.priya])
        self.assertEqual(rows[2].days_since, 1)

    def test_client_list_counts_sessions_this_week(self):
        self.log(days_ago=0)
        self.log(days_ago=0)
        self.log(days_ago=30)
        row = services.client_rows(self.tara, self.gym)[0]
        self.assertEqual(row.this_week, 2)

    def test_client_detail_shows_sets_and_best(self):
        self.log(sets=[{"reps": 5, "weight": 42.5}])
        self.client.force_login(self.tara)
        response = self.client.get(reverse("training:client", args=[self.priya.pk]))
        self.assertContains(response, "Recent workouts")
        self.assertContains(response, "5 × 42.5 kg")
        self.assertContains(response, "Best sets")

    def test_trainer_comments_and_member_sees_it(self):
        session = self.log()
        self.client.force_login(self.tara)
        url = reverse("workouts:client_session", args=[self.priya.pk, session.pk])
        self.client.post(url, {"text": "  Keep the chest   up  "})
        comment = SessionComment.objects.get()
        self.assertEqual((comment.text, comment.author), ("Keep the chest up", self.tara))
        # Posting again edits the same comment rather than adding a second.
        self.client.post(url, {"text": "Nice work"})
        self.assertEqual(SessionComment.objects.get().text, "Nice work")
        self.client.force_login(self.priya)
        self.assertContains(self.client.get(reverse("workouts:session", args=[session.pk])), "Nice work")

    def test_empty_comment_removes_it(self):
        session = self.log()
        services.save_comment(session, self.tara, "Hi")
        services.save_comment(session, self.tara, "   ")
        self.assertFalse(SessionComment.objects.exists())

    def test_reassignment_moves_access_and_member_keeps_comment(self):
        session = self.log()
        services.save_comment(session, self.tara, "Great depth")
        training_services.assign_trainer(self.priya, self.gym, self.tom)
        tara_urls = [
            reverse("training:client", args=[self.priya.pk]),
            reverse("workouts:client_session", args=[self.priya.pk, session.pk]),
            reverse("workouts:client_progress", args=[self.priya.pk]),
            reverse("workouts:client_workout", args=[self.priya.pk]),
        ]
        self.client.force_login(self.tara)
        for url in tara_urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
        with self.assertRaises(PermissionError):
            services.save_comment(session, self.tara, "Sneaky")
        self.assertFalse(sessions_visible_to(self.tara, self.priya).exists())
        # Tom sees the session and Tara's comment, and can add his own.
        self.client.force_login(self.tom)
        response = self.client.get(reverse("workouts:client_session", args=[self.priya.pk, session.pk]))
        self.assertContains(response, "Great depth")
        services.save_comment(session, self.tom, "Welcome aboard")
        self.assertEqual(session.comments.count(), 2)

    def test_member_leaving_ends_trainer_access(self):
        session = self.log()
        GymRole.objects.filter(user=self.priya).update(status=Status.ENDED)
        self.client.force_login(self.tara)
        url = reverse("workouts:client_session", args=[self.priya.pk, session.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(services.client_rows(self.tara, self.gym), [])

    def test_trainer_who_isnt_assigned_sees_nothing(self):
        session = self.log()
        self.client.force_login(self.tom)
        self.assertEqual(
            self.client.get(reverse("workouts:client_session", args=[self.priya.pk, session.pk])).status_code, 404
        )
        self.assertEqual(self.client.get(reverse("workouts:client_progress", args=[self.priya.pk])).status_code, 404)

    def test_session_id_of_another_member_under_own_client_is_404(self):
        # A trainer can't read Rahul's session by putting it under Priya's URL.
        rahuls = self.log(user=self.rahul)
        self.client.force_login(self.tara)
        url = reverse("workouts:client_session", args=[self.priya.pk, rahuls.pk])
        self.assertEqual(self.client.get(url).status_code, 404)


class LogOnBehalfTests(HistoryTestCase):
    def sync_for(self, member, data):
        return self.client.post(
            reverse("workouts:client_sync", args=[member.pk]), json.dumps(data), content_type="application/json"
        )

    def test_trainer_logs_for_client_and_session_records_who(self):
        self.client.force_login(self.tara)
        page = self.client.get(reverse("workouts:client_workout", args=[self.priya.pk]), {"day": self.day_a.pk})
        self.assertEqual(page.context["config"]["storageKey"], f"fitstrive.workout.{self.tara.pk}.for.{self.priya.pk}")
        response = self.sync_for(self.priya, self.payload(self.day_a))
        self.assertEqual(response.status_code, 201)
        session = WorkoutSession.objects.get()
        self.assertEqual((session.user, session.logged_by), (self.priya, self.tara))
        self.assertEqual(response.json()["url"], reverse("workouts:client_session", args=[self.priya.pk, session.pk]))
        # The member sees it in their history, marked as logged by Tara.
        self.client.force_login(self.priya)
        self.assertContains(self.client.get(reverse("workouts:session", args=[session.pk])), "Logged by Tara Trainer")

    def test_cannot_log_for_someone_not_your_client(self):
        self.client.force_login(self.tom)
        self.assertEqual(self.sync_for(self.priya, self.payload()).status_code, 403)
        self.client.force_login(self.priya)  # a member, not a trainer
        self.assertEqual(self.sync_for(self.rahul, self.payload()).status_code, 403)
        self.assertFalse(WorkoutSession.objects.exists())

    def test_logged_out_gets_401(self):
        self.assertEqual(self.sync_for(self.priya, self.payload()).status_code, 401)


# --- Owner (O9) -----------------------------------------------------------------------------------------


class OwnerActivityTests(HistoryTestCase):
    def test_owner_sees_last_date_and_count_only(self):
        self.log(sets=[{"reps": 5, "weight": 77.5}], days_ago=0)
        activity = owner_activity(self.gym)
        self.assertEqual(set(activity[self.priya.pk]), {"last", "this_week"})
        self.assertEqual(activity[self.priya.pk]["this_week"], 1)
        self.client.force_login(self.olga)
        for url in (reverse("memberships:members"), reverse("memberships:member", args=[self.priya.pk])):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "Last workout")
                self.assertNotContains(response, "77.5")
                self.assertNotContains(response, "Back squat")

    def test_owner_cannot_open_workout_pages(self):
        session = self.log()
        self.client.force_login(self.olga)
        self.assertEqual(self.client.get(reverse("workouts:session", args=[session.pk])).status_code, 404)
        self.assertEqual(
            self.client.get(reverse("workouts:client_session", args=[self.priya.pk, session.pk])).status_code, 403
        )

    def test_member_who_left_drops_out_of_owner_activity(self):
        self.log()
        GymRole.objects.filter(user=self.priya, role=Role.MEMBER).update(status=Status.ENDED)
        self.assertNotIn(self.priya.pk, owner_activity(self.gym))

    def test_sessions_at_another_gym_are_not_counted(self):
        other = Gym.objects.create(name="Other Gym")
        session = self.log()
        WorkoutSession.objects.filter(pk=session.pk).update(gym=other)
        self.assertNotIn(self.priya.pk, owner_activity(self.gym))
