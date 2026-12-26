"""
Adding a past workout (PRD M19), drop sets (M20) and adding a forgotten set (M5).

What log.js does on the phone (where a drop set goes, the resumed draft) is
checked by hand; these tests cover what the server decides.
"""

import datetime
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from training.models import ProgramExercise

from . import coaching, services
from .tests import HistoryTestCase


def done(reps, weight, drop=False):
    return {"reps": reps, "weight": weight, "done": True, "drop": drop}


class PastWorkoutTests(HistoryTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.priya)
        self.today = timezone.localdate()

    def open(self, days_ago, minutes=45, **extra):
        date = (self.today - datetime.timedelta(days=days_ago)).isoformat()
        return self.client.get(reverse("workouts:workout"), {"date": date, "minutes": minutes, **extra})

    def send(self, days_ago, minutes=45, day=None):
        """Open the screen for that day and send back the times it was given, as log.js does."""
        past = self.open(days_ago, minutes).context["config"]["past"]
        data = self.payload(day, startedAt=past["startedAt"], endedAt=past["endedAt"], addedLater=True)
        self.assertEqual(self.post_sync(data).status_code, 201)
        return self.priya.workout_sessions.latest("created_at")

    def test_form_offers_today_and_the_last_seven_days(self):
        page = self.client.get(reverse("workouts:past"))
        self.assertEqual(page.context["dates"][0], self.today)
        self.assertEqual(page.context["dates"][-1], self.today - datetime.timedelta(days=7))
        self.assertContains(page, "Day A · Legs")
        self.assertContains(self.client.get(reverse("workouts:today")), reverse("workouts:past"))

    def test_saved_on_the_day_and_for_the_time_picked(self):
        session = self.send(days_ago=3, minutes=60)
        self.assertEqual(timezone.localtime(session.started_at).date(), self.today - datetime.timedelta(days=3))
        self.assertEqual(session.duration_minutes, 60)
        self.assertTrue(session.added_later)

    def test_earlier_today_is_today_and_not_in_the_future(self):
        session = self.send(days_ago=0)
        self.assertEqual(timezone.localtime(session.started_at).date(), self.today)
        self.assertLessEqual(session.ended_at, timezone.now())

    def test_too_old_future_or_made_up_choices_go_back_to_the_form(self):
        for days_ago, minutes in ((8, 45), (-1, 45), (1, 999), (1, "x")):
            with self.subTest(days_ago=days_ago, minutes=minutes):
                self.assertRedirects(self.open(days_ago, minutes), reverse("workouts:past"))
        bad = self.client.get(reverse("workouts:workout"), {"date": "nonsense"})
        self.assertRedirects(bad, reverse("workouts:past"))

    def test_no_feeling_suggestion_or_warm_up(self):
        for ago in (9, 8):
            self.log(sets=[{"reps": 5, "weight": 40}] * 3, days_ago=ago, day=self.day_a)
        config = self.open(1, day=self.day_a.pk, feel="tired").context["config"]
        self.assertFalse(config["light"])
        self.assertEqual(config["warmUp"], "")
        self.assertIsNone(config["exercises"][0]["suggest"])
        self.assertEqual(len(config["exercises"][0]["sets"]), 3)

    def test_an_ordinary_workout_is_not_marked(self):
        self.assertIsNone(self.client.get(reverse("workouts:workout")).context["config"]["past"])
        self.assertFalse(self.log().added_later)

    def test_page_says_added_later_and_shows_no_clock_time(self):
        session = self.send(days_ago=2)
        self.client.force_login(self.tara)
        for user, url in (
            (self.priya, reverse("workouts:session", args=[session.pk])),
            (self.tara, reverse("workouts:client_session", args=[self.priya.pk, session.pk])),
        ):
            self.client.force_login(user)
            page = self.client.get(url)
            self.assertContains(page, "Added later")
            self.assertContains(page, "about 45 min")
            self.assertNotContains(page, "12:00")

    def test_does_not_replace_a_newer_workout_as_last_time(self):
        self.log(sets=[{"reps": 5, "weight": 60}], days_ago=1)
        self.send(days_ago=3)  # 40 and 42.5 kg
        self.assertEqual(services.last_sets(self.priya, self.squat.pk), [{"reps": 5, "weight": 60}])

    def test_next_day_follows_the_date_not_when_it_was_typed_in(self):
        self.log(days_ago=1, day=self.day_b, exercise=self.bench)
        self.send(days_ago=3, day=self.day_a)
        self.assertEqual(services.suggested_day(self.priya, self.program), self.day_a)

    def test_members_only_and_a_trainer_cannot_mark_one(self):
        self.client.force_login(self.tara)
        self.assertEqual(self.client.get(reverse("workouts:past")).status_code, 403)
        page = self.client.get(
            reverse("workouts:client_workout", args=[self.priya.pk]), {"date": self.today.isoformat(), "minutes": 45}
        )
        self.assertIsNone(page.context["config"]["past"])
        saved = services.record_session(self.priya, self.payload(addedLater=True), logged_by=self.tara)
        self.assertFalse(saved.session.added_later)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("workouts:past")).status_code, 302)


class DropSetTests(HistoryTestCase):
    def save(self, *sets, days_ago=0, day=None):
        when = timezone.now() - datetime.timedelta(days=days_ago, hours=1)
        return services.record_session(self.priya, self.payload(day, sets=list(sets), started=when)).session

    def test_saved_in_order_and_shown_to_member_and_trainer(self):
        session = self.save(done(8, 40), done(8, 30, drop=True), done(8, 40))
        self.assertEqual([(s.set_no, s.drop) for s in session.sets.all()], [(1, False), (2, True), (3, False)])
        for user, url in (
            (self.priya, reverse("workouts:session", args=[session.pk])),
            (self.tara, reverse("workouts:client_session", args=[self.priya.pk, session.pk])),
        ):
            self.client.force_login(user)
            self.assertContains(self.client.get(url), "(drop set)", count=1)

    def test_first_saved_set_is_never_a_drop(self):
        session = self.save({**done(8, 40), "done": False}, done(8, 30, drop=True))
        self.assertFalse(session.sets.get().drop)

    def test_not_used_to_fill_in_next_time(self):
        self.save(done(8, 40), done(8, 30, drop=True))
        expected = [{"reps": 8, "weight": 40}]
        self.assertEqual(services.last_sets(self.priya, self.squat.pk), expected)
        self.assertEqual(services.history_prefill(self.priya)[self.squat.pk], expected)

    def test_does_not_earn_a_heavier_suggestion(self):
        # Two real sets of the three planned; the third is only a drop set at the same weight.
        item = ProgramExercise.objects.get(day=self.day_a)
        item.target_weight_kg = None
        item.save()
        sets = [done(5, 40), done(5, 40), done(5, 40, drop=True)]
        self.save(*sets, days_ago=2)
        self.assertIsNone(coaching.suggestion(self.priya, item, coaching.STRONG))
        self.save(done(5, 40), *sets, days_ago=1)
        self.assertEqual(coaching.suggestion(self.priya, item, coaching.STRONG)["weight"], 42.5)

    def test_left_out_of_a_saved_plan_day(self):
        session = self.save(done(8, 40), done(8, 40), done(12, 30, drop=True), done(12, 25, drop=True), done(12, 20, drop=True))
        self.assertEqual(services._day_items(session), [(self.squat, 2, 8, Decimal("40.00"))])

    def test_starting_weight(self):
        for kg, bar, expected in ((40, True, 30), (22.5, True, 20), (22.5, False, 17.5), (2.5, False, 2.5), (None, False, None)):
            with self.subTest(kg=kg, bar=bar):
                self.assertEqual(coaching.drop_weight(kg, bar), expected)


class AddForgottenSetTests(HistoryTestCase):
    def setUp(self):
        super().setUp()
        self.session = self.log(sets=[{"reps": 5, "weight": 40}, {"reps": 6, "weight": 50}])
        self.url = reverse("workouts:session_edit", args=[self.session.pk])
        self.client.force_login(self.priya)

    def post(self, remove=(), reps=None, **button):
        data = {}
        sets = list(self.session.sets.all())
        for i, s in enumerate(sets):
            data |= {f"form-{i}-id": s.pk, f"form-{i}-reps": reps or s.reps, f"form-{i}-weight_kg": s.weight_kg}
            if i in remove:
                data[f"form-{i}-DELETE"] = "on"
        data |= {"form-TOTAL_FORMS": len(sets), "form-INITIAL_FORMS": len(sets), **button}
        return self.client.post(self.url, data)

    def rows(self):
        return [(s.set_no, s.reps, s.weight_kg, s.drop) for s in self.session.sets.all()]

    def test_add_set_copies_the_last_and_keeps_what_was_typed(self):
        response = self.post(reps=7, add_set=1)
        added = self.session.sets.last()
        self.assertRedirects(response, f"{self.url}#set-{added.pk}", fetch_redirect_response=False)
        self.assertEqual(self.rows(), [(1, 7, 40, False), (2, 7, 50, False), (3, 7, 50, False)])

    def test_add_drop_set_is_lighter_and_the_next_set_is_not(self):
        self.post(add_drop=1)
        self.post(add_set=1)
        self.assertEqual(self.rows()[2:], [(3, 6, 40, True), (4, 6, 50, False)])
        self.assertContains(self.client.get(self.url), "Drop</span>")

    def test_a_drop_set_left_first_becomes_an_ordinary_set(self):
        self.post(add_drop=1)
        self.post(remove=(0, 1))
        self.assertEqual(self.rows(), [(1, 6, 40, False)])

    def test_made_up_exercise_adds_nothing(self):
        for value in ("99", "x", ""):
            self.post(add_set=value)
        self.assertEqual(len(self.rows()), 2)

    def test_not_past_the_limit_or_on_someone_elses_workout(self):
        services.SetLog.objects.bulk_create(
            services.SetLog(session=self.session, exercise=self.squat, position=1, set_no=n, reps=5)
            for n in range(3, services.MAX_SETS + 1)
        )
        self.assertIsNone(services.add_set(self.session, 1))
        self.client.force_login(self.rahul)
        self.assertEqual(self.client.post(self.url, {"add_set": 1}).status_code, 404)
