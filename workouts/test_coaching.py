"""
Tests for the greeting, the feeling start, weight suggestions, the warm-up,
light days and the message after Finish (PRD M15-M18).

Run with: python manage.py test workouts.test_coaching
"""

import datetime
from decimal import Decimal

from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from training import services as training_services
from training.models import Exercise

from . import coaching, moments, services
from .models import WorkoutSession
from .tests import WorkoutTestCase

STRONG, NORMAL, TIRED = coaching.STRONG, coaching.NORMAL, coaching.TIRED


class CoachingTestCase(WorkoutTestCase):
    def setUp(self):
        super().setUp()
        # Weights the member chose, not the trainer: the normal rule applies.
        self.item = self.day_a.items.get()
        self.item.target_weight_kg = None
        self.item.save()

    def log(self, kg=40, reps=5, sets=3, days_ago=2, exercise=None, day=None, **extra):
        rows = [{"reps": reps, "weight": kg, "done": True}] * sets
        started = timezone.now() - datetime.timedelta(days=days_ago)
        data = self.payload(day or self.day_a, sets=rows, exercise=exercise, started=started, **extra)
        return services.record_session(self.priya, data).session

    def offer(self, feel=STRONG):
        """The weight and the reason only; whether it's filled in has its own test."""
        offer = services.day_plan(self.priya, self.day_a, feel)[0]["suggest"]
        return offer and {key: offer[key] for key in ("weight", "why")}


# --- M17: suggestions -----------------------------------------------------------------------------


class SuggestionTests(CoachingTestCase):
    def test_strong_needs_one_good_workout_and_normal_two(self):
        self.assertIsNone(self.offer())  # never done
        self.log(days_ago=5)
        self.assertEqual(self.offer(), {"weight": 42.5, "why": "You did every rep at 40 kg"})
        self.assertIsNone(self.offer(NORMAL))
        self.log(days_ago=2)
        self.assertEqual(self.offer(NORMAL), {"weight": 42.5, "why": "You did every rep at 40 kg twice in a row"})

    def test_strong_fills_it_in_and_normal_only_offers(self):
        self.log(days_ago=5)
        self.log(days_ago=2)
        strong, normal = (services.day_plan(self.priya, self.day_a, feel)[0] for feel in (STRONG, NORMAL))
        self.assertEqual([s["weight"] for s in strong["sets"]], [42.5] * 3)
        self.assertTrue(strong["suggest"]["used"])
        self.assertEqual(strong["suggest"]["before"], [40] * 3)  # what Undo puts back
        self.assertEqual([s["weight"] for s in normal["sets"]], [40] * 3)
        self.assertNotIn("used", normal["suggest"])

    def test_strong_changes_nothing_when_it_is_not_earned(self):
        self.log(reps=4)
        strong = services.day_plan(self.priya, self.day_a, STRONG)[0]
        self.assertEqual([s["weight"] for s in strong["sets"]], [40] * 3)

    def test_two_good_workouts_at_different_weights_are_not_two_in_a_row(self):
        self.log(37.5, days_ago=5)
        self.log(40, days_ago=2)
        self.assertIsNone(self.offer(NORMAL))

    def test_nothing_after_missed_reps_or_missed_sets(self):
        self.log(reps=4)
        self.assertIsNone(self.offer())
        self.log(sets=2, days_ago=1)
        self.assertIsNone(self.offer())

    def test_nothing_on_a_tired_day_or_after_a_break(self):
        self.log(days_ago=2)
        self.assertIsNone(self.offer(TIRED))
        WorkoutSession.objects.update(
            started_at=timezone.now() - datetime.timedelta(days=15), ended_at=timezone.now()
        )
        self.assertIsNone(self.offer())

    def test_nothing_for_small_weights_bodyweight_or_cardio(self):
        self.log(10)
        self.assertIsNone(self.offer())
        self.log(None, days_ago=1)
        self.assertIsNone(self.offer())
        cardio = Exercise.objects.filter(muscle_group="cardio", gym__isnull=True).first()
        item = training_services.add_item(self.day_a, cardio, 3, 5)
        self.log(40, exercise=cardio, days_ago=1)
        self.assertIsNone(coaching.suggestion(self.priya, item, STRONG))

    def test_the_trainers_weight_is_the_only_one_ever_offered(self):
        self.log(40)
        self.item.target_weight_kg = Decimal("45")
        self.item.save()
        for feel in (STRONG, NORMAL):
            self.assertEqual(self.offer(feel), {"weight": 45, "why": "Your trainer set this weight"})
        # Reached it, or been told to go lighter: never pushed past the trainer.
        for goal in ("40", "30"):
            self.item.target_weight_kg = Decimal(goal)
            self.item.save()
            self.assertIsNone(self.offer())

    def test_a_weight_in_the_members_own_plan_does_not_hold_them_back(self):
        training_services.start_own_plan(self.rahul, self.gym, days=training_services.blank_days(["Legs"]))
        plan = self.rahul.programs.get()
        day = plan.days.get()
        training_services.add_item(day, self.squat, 3, 5, Decimal("40"))
        started = timezone.now() - datetime.timedelta(days=2)
        rows = [{"reps": 5, "weight": 40, "done": True}] * 3
        services.record_session(self.rahul, self.payload(day, sets=rows, started=started))
        self.assertEqual(services.day_plan(self.rahul, day, STRONG)[0]["suggest"]["weight"], 42.5)

    def test_someone_elses_workouts_are_never_used(self):
        services.record_session(self.rahul, self.payload(sets=[{"reps": 5, "weight": 100, "done": True}] * 3))
        self.assertIsNone(self.offer())


# --- M16: light days --------------------------------------------------------------------------------


class LightDayTests(CoachingTestCase):
    def test_lighter_weights_land_on_real_plates(self):
        for kg, bar, expected in ((40, True, 35), (20, True, 20), (22.5, True, 20), (100, True, 90),
                                  (20, False, 17.5), (10, False, 10), (None, False, None)):
            with self.subTest(kg=kg, bar=bar):
                self.assertEqual(coaching.lighter_weight(kg, bar), expected)

    def test_tired_is_lighter_with_a_set_fewer_and_sends_the_usual_along(self):
        for exercise in (self.bench, Exercise.objects.get(name="Deadlift", gym__isnull=True)):
            training_services.add_item(self.day_a, exercise, 3, 5)
        self.log(40)
        block = services.day_plan(self.priya, self.day_a, TIRED)[0]
        self.assertEqual([s["weight"] for s in block["sets"]], [35, 35])
        self.assertEqual([s["weight"] for s in block["usual"]], [40, 40, 40])

    def test_being_tired_never_costs_the_visit(self):
        # Two exercises of 3 sets: one fewer each would be 4, and the FitScore needs 6.
        training_services.add_item(self.day_a, self.bench, 3, 5)
        plan = services.day_plan(self.priya, self.day_a, TIRED)
        self.assertEqual([len(b["sets"]) for b in plan], [3, 3])

    def test_a_light_day_does_not_fill_in_the_next_workout(self):
        self.log(40, days_ago=4)
        self.log(35, days_ago=1, light=True)
        self.assertEqual(services.day_plan(self.priya, self.day_a)[0]["sets"][0]["weight"], 40)
        self.assertEqual(services.history_prefill(self.priya)[self.squat.pk][0]["weight"], 40)
        self.assertEqual(self.offer()["weight"], 42.5)

    def test_a_light_day_is_used_when_there_is_nothing_else(self):
        self.log(35, light=True)
        self.assertEqual(services.day_plan(self.priya, self.day_a)[0]["sets"][0]["weight"], 35)
        self.assertEqual(services.history_prefill(self.priya)[self.squat.pk][0]["weight"], 35)

    def test_only_a_real_yes_from_the_member_marks_it(self):
        self.assertFalse(self.log().light)
        self.assertFalse(self.log(light="no").light)
        self.assertTrue(self.log(light=True).light)
        by_trainer = services.record_session(self.priya, self.payload(light=True), logged_by=self.tara)
        self.assertFalse(by_trainer.session.light)

    def test_the_trainer_is_never_told(self):
        session = self.log(35, light=True)
        self.client.force_login(self.tara)
        for page in (
            reverse("workouts:client_session", args=[self.priya.pk, session.pk]) + "?done=1",
            reverse("training:client", args=[self.priya.pk]),
            reverse("workouts:client_progress", args=[self.priya.pk]),
        ):
            response = self.client.get(page)
            self.assertEqual(response.status_code, 200)
            for word in ("Tired", "tired", "You showed up", "light day"):
                self.assertNotContains(response, word)


# --- The pages ------------------------------------------------------------------------------------------


class StartPagesTests(CoachingTestCase):
    def config(self, **query):
        return self.client.get(reverse("workouts:workout"), {"day": self.day_a.pk, **query}).context["config"]

    def test_today_offers_three_starts_and_the_bar(self):
        self.log(40, days_ago=2, exercise=self.bench, day=self.day_b)  # so Day A is next
        self.log(40, days_ago=3)
        self.client.force_login(self.priya)
        page = self.client.get(reverse("workouts:today"))
        start = f"{reverse('workouts:workout')}?day={self.day_a.pk}"
        for link in (f'{start}"', f"{start}&amp;feel=strong", f"{start}&amp;feel=tired"):
            self.assertContains(page, link)
        self.assertEqual(page.context["bar"], {"name": "Back squat", "normal": 40, "strong": 42.5, "tired": 35})
        self.assertContains(page, 'data-feel-kg="42.5"')

    def test_today_works_without_a_weight_to_draw(self):
        self.client.force_login(self.priya)
        page = self.client.get(reverse("workouts:today"))
        self.assertIsNone(page.context["bar"])
        self.assertNotContains(page, "today-bar")

    def test_home_starts_a_normal_day_with_the_other_two_beside_it(self):
        self.client.force_login(self.priya)
        page = self.client.get(reverse("core:home"))
        self.assertContains(page, f"?day={self.day_a.pk}&amp;feel=tired")
        self.assertContains(page, f"?day={self.day_a.pk}&amp;feel=strong")

    def test_the_workout_page_follows_the_feeling(self):
        self.log(40)
        self.client.force_login(self.priya)
        self.assertTrue(self.config(feel="tired")["light"])
        for feel in ("strong", "normal", "made-up", ""):
            self.assertFalse(self.config(feel=feel)["light"])
        self.assertIn("20 kg × 10, 30 kg × 5", self.config()["warmUp"].replace("\u00a0", " "))
        empty = self.client.get(reverse("workouts:workout"), {"feel": "tired"}).context["config"]
        self.assertFalse(empty["light"])
        self.assertEqual(empty["warmUp"], "")

    def test_a_trainer_logging_for_a_member_gets_no_coaching(self):
        self.log(40)
        self.client.force_login(self.tara)
        page = self.client.get(
            reverse("workouts:client_workout", args=[self.priya.pk]), {"day": self.day_a.pk, "feel": "strong"}
        )
        config = page.context["config"]
        self.assertIsNone(config["exercises"][0]["suggest"])
        self.assertEqual((config["light"], config["warmUp"]), (False, ""))


class WarmUpTests(SimpleTestCase):
    def test_steps_climb_to_the_working_weight(self):
        squat = Exercise(name="Back squat", muscle_group="quads", equipment="barbell")
        for kg, steps in ((22.5, "20 kg × 10"), (40, "20 kg × 10, 30 kg × 5"), (100, "20 kg × 10, 50 kg × 5, 75 kg × 3")):
            with self.subTest(kg=kg):
                self.assertEqual(
                    coaching.warm_up(squat, kg).replace("\u00a0", " "), f"5 minutes easy, then Back squat: {steps}"
                )

    def test_other_exercises(self):
        fly = Exercise(name="Cable fly", muscle_group="chest", equipment="cable")
        self.assertIn("one light set of Cable fly", coaching.warm_up(fly, 15))
        self.assertIn("a few slow reps", coaching.warm_up(fly, None))
        bike = Exercise(name="Bike", muscle_group="cardio", equipment="machine")
        self.assertEqual(coaching.warm_up(bike, None), "Take the first 5 minutes easy.")


# --- M15: the greeting ------------------------------------------------------------------------------------


class GreetingTests(CoachingTestCase):
    def at(self, hour, days=0):
        day = timezone.localdate() + datetime.timedelta(days=days)
        return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour)))

    def greet(self, now=None, day="next"):
        return moments.greeting(self.priya, self.day_b if day == "next" else day, now)

    def test_someone_new(self):
        greeting = moments.greeting(self.priya, self.day_a)
        self.assertEqual(greeting.title, "Welcome, Priya")
        self.assertIn("Your trainer has set up your first workout", greeting.line)
        self.assertIn("Make a plan", moments.greeting(self.rahul, None).line)

    def test_a_usual_day_by_the_clock(self):
        self.log(days_ago=2)
        for hour, title in ((7, "Morning"), (13, "Afternoon"), (20, "Evening"), (1, "Evening")):
            greeting = self.greet(self.at(hour, days=1))
            self.assertEqual((greeting.title, greeting.line), (f"{title}, Priya", "Day B · Push is up next."))

    def test_already_trained_today(self):
        session = self.log(days_ago=0)
        greeting = self.greet(session.started_at + datetime.timedelta(minutes=1))
        self.assertEqual(greeting.title, "Nice work today, Priya")
        self.assertEqual(greeting.line, "Day A · Legs is done. Next time: Day B · Push.")

    def test_a_new_best_is_news_for_a_week(self):
        self.log(40, days_ago=5)
        session = self.log(45, days_ago=2)
        self.assertIn("Back squat, 5 × 45 kg on ", self.greet().line)
        self.assertNotIn("best", self.greet(session.started_at + datetime.timedelta(days=8)).line)

    def test_back_after_a_break_with_no_guilt(self):
        self.log(days_ago=20)
        greeting = self.greet()
        self.assertEqual(greeting.title, "Good to see you, Priya")
        self.assertEqual(greeting.line, "Let's start easy. Day B · Push is ready when you are.")

    def test_it_moves_once_a_day(self):
        self.client.force_login(self.priya)
        self.assertContains(self.client.get(reverse("core:home")), "greeting--fresh")
        self.assertNotContains(self.client.get(reverse("core:home")), "greeting--fresh")

    def test_a_trainer_keeps_the_plain_one(self):
        self.client.force_login(self.tara)
        self.assertContains(self.client.get(reverse("core:home")), "Hi, Tara")


# --- M18: after Finish -------------------------------------------------------------------------------------


class EndingTests(CoachingTestCase):
    def test_went_heavier_than_the_last_normal_day(self):
        self.log(40, days_ago=4)
        self.log(35, days_ago=3, light=True)
        ending = moments.ending(self.log(42.5, days_ago=1))
        self.assertEqual((ending.title, ending.kind, ending.bar_kg), ("You went heavier", "heavier", 42.5))
        self.assertEqual(ending.line, "Back squat at 42.5 kg, up from 40 kg. 3 sets done.")

    def test_back_to_normal_after_a_light_day_is_not_heavier(self):
        self.log(40, days_ago=4)
        self.log(35, days_ago=3, light=True)
        ending = moments.ending(self.log(40, days_ago=1))
        self.assertEqual((ending.title, ending.line), ("Nice work, Priya", "3 sets done. Day B · Push is next."))

    def test_a_light_day_ends_gently(self):
        ending = moments.ending(self.log(35, sets=1, light=True))
        self.assertEqual((ending.title, ending.kind), ("You showed up", "light"))
        self.assertIn("still did 1 set.", ending.line)

    def test_nothing_to_celebrate(self):
        self.assertIsNone(moments.ending(self.log(sets=0)))
        self.assertIsNone(moments.ending(self.log(autoClosed=True)))

    def test_shown_only_right_after_finishing(self):
        session = self.log(35, light=True)
        self.client.force_login(self.priya)
        url = reverse("workouts:session", args=[session.pk])
        self.assertContains(self.client.get(url + "?done=1"), "You showed up")
        self.assertNotContains(self.client.get(url), "You showed up")

    def test_no_bar_without_a_barbell_lift(self):
        plank = Exercise.objects.filter(equipment="bodyweight", gym__isnull=True).first()
        ending = moments.ending(self.log(None, exercise=plank))
        self.assertIsNone(ending.bar_kg)


class BestTests(CoachingTestCase):
    def best(self, session):
        return moments.best(services.summary(session))

    def test_more_weight_climbs_from_the_old_best(self):
        self.log(40, days_ago=3)
        best = self.best(self.log(42.5, reps=3, days_ago=1))
        self.assertEqual((best.value, best.was, best.unit, best.up), (42.5, 40, "kg × 3", "2.5 kg more"))

    def test_more_reps_climbs_in_whole_reps(self):
        self.log(40, days_ago=3)
        best = self.best(self.log(40, reps=6, days_ago=1))
        self.assertEqual((best.value, best.was, best.step, best.unit, best.up), (6, 5, 1, "reps at 40 kg", "1 more rep"))

    def test_bodyweight_and_the_first_time_with_a_weight(self):
        self.log(None, reps=8, days_ago=4)
        more = self.best(self.log(None, reps=10, days_ago=3))
        self.assertEqual((more.value, more.unit, more.up), (10, "reps", "2 more reps"))
        weighted = self.best(self.log(5, days_ago=1))
        self.assertEqual((weighted.value, weighted.was, weighted.up), (5, 5, ""))

    def test_more_weight_gets_the_moment_and_the_rest_are_listed(self):
        def both(squat, bench, days_ago):
            data = self.payload(self.day_a, started=timezone.now() - datetime.timedelta(days=days_ago))
            data["exercises"] = [
                {"exerciseId": e.pk, "sets": [{"reps": reps, "weight": kg, "done": True}]}
                for e, (reps, kg) in ((self.squat, squat), (self.bench, bench))
            ]
            return services.record_session(self.priya, data).session

        both((5, 40), (5, 30), 3)
        best = self.best(both((6, 40), (5, 32.5), 1))
        self.assertEqual((best.name, [b.name for b in best.others]), (self.bench.name, [self.squat.name]))

    def test_none_without_a_new_best(self):
        self.assertIsNone(self.best(self.log(40, days_ago=3)))
        self.assertIsNone(self.best(self.log(40, days_ago=1)))

    def test_it_moves_only_right_after_finishing(self):
        self.log(40, days_ago=3)
        session = self.log(42.5, days_ago=1)
        self.client.force_login(self.priya)
        url = reverse("workouts:session", args=[session.pk])
        self.assertContains(self.client.get(url + "?done=1"), "pb--fresh")
        page = self.client.get(url)
        self.assertContains(page, "New best")
        self.assertNotContains(page, "pb--fresh")
