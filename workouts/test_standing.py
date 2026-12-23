"""
Tests for M13: the FitScore on a member's home page. The formula has its own
tests (test_fitscore.py); these cover reading the logs, the settings, the two
views, the drawings, and who can see it.

Run with: python manage.py test workouts.test_standing
"""

import datetime
import random
from decimal import Decimal

from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from gyms.models import GymRole
from gyms.services import end_member_role
from training.models import Exercise

from . import fitscore as fs
from . import services, standing
from .models import BodyWeight, ScoreProfile, WorkoutSession
from .tests import Role, Status, WorkoutTestCase

HOME = "core:home"


class StandingTestCase(WorkoutTestCase):
    def setUp(self):
        super().setUp()
        self.row = Exercise.objects.get(name="Barbell row", gym__isnull=True)
        self.client.force_login(self.priya)

    def turn_on(self, user=None, kg="61.3", days=3, view="ascent"):
        return standing.save_settings(user or self.priya, kg=Decimal(kg), days_per_week=days, view=view)

    def train(self, user=None, weeks=10, per_week=3, exercises=None, kg=40, stop_ago=0):
        """Regular workouts up to `stop_ago` days ago: three sets of 8 on each exercise."""
        for ago in range(stop_ago, weeks * 7):
            if ago % 7 in range(0, per_week * 2, 2):
                data = self.payload(started=timezone.now() - datetime.timedelta(days=ago, hours=1))
                data["exercises"] = [
                    {"exerciseId": e.pk, "sets": [{"reps": 8, "weight": kg, "done": True}] * 3}
                    for e in exercises or (self.squat, self.bench, self.row)
                ]
                services.record_session(user or self.priya, data)


class ScoreTests(StandingTestCase):
    def test_nothing_until_it_is_turned_on(self):
        self.train(weeks=2)
        self.assertIsNone(standing.standing(self.priya))
        self.assertContains(self.client.get(reverse(HOME)), "Get my FitScore")

    def test_the_logged_workouts_reach_the_formula(self):
        self.priya.gender = "female"
        self.priya.save()
        self.turn_on()
        self.train()
        got = standing.standing(self.priya).score
        day = timezone.localdate()
        entries = tuple(fs.Entry(e.name, ((8, 40.0),) * 3) for e in (self.squat, self.bench, self.row))
        workouts = [fs.Workout(day - datetime.timedelta(days=a), entries) for a in range(70) if a % 7 in (0, 2, 4)]
        age = standing.age_on(self.priya.date_of_birth)
        self.assertEqual(got.total, fs.fitscore(workouts, fs.Body(age, 61.3, "female"), 3, day).total)

    def test_first_two_weeks_say_when_the_score_comes(self):
        self.turn_on()
        self.train(weeks=1)
        page = self.client.get(reverse(HOME))
        self.assertContains(page, "Base camp")
        self.assertContains(page, "third week")

    def test_losing_weight_with_the_same_lifts_raises_the_score(self):
        self.turn_on()
        self.train()
        before = standing.standing(self.priya).score.total
        BodyWeight.objects.create(user=self.priya, date=timezone.localdate() - datetime.timedelta(days=60), kg=70)
        self.assertGreater(standing.standing(self.priya).score.total, before)

    def test_a_gyms_own_exercise_is_never_compared_with_a_benchmark(self):
        # Same name as a benchmarked lift, but it could be any machine.
        own = Exercise.objects.create(name="Leg press", muscle_group="quads", equipment="machine", gym=self.gym)
        self.turn_on()
        self.train(exercises=(own, self.bench, self.row), kg=300)
        self.assertIsNone(standing.standing(self.priya).score.areas["legs"])

    def test_no_birth_date_still_works(self):
        self.priya.date_of_birth = None
        self.priya.save()
        self.turn_on()
        self.train()
        self.assertIsNotNone(standing.standing(self.priya).score.total)


class NextStepTests(StandingTestCase):
    def step(self):
        return standing.standing(self.priya).step

    def test_showing_up_comes_first(self):
        self.turn_on(days=6)
        self.train(per_week=2)
        self.assertEqual(self.step().kind, "rhythm")

    def test_then_an_area_never_trained(self):
        self.turn_on()
        self.train(exercises=(self.bench, self.row))
        self.assertEqual((self.step().kind, self.step().area), ("area", "legs"))
        self.assertContains(self.client.get(reverse(HOME)), "a leg exercise in 12 weeks")

    def test_then_a_small_jump_that_is_worth_what_it_says(self):
        self.turn_on()
        self.train()
        step, before = self.step(), standing.standing(self.priya).score.strength
        self.assertEqual((step.kind, step.area, step.now, step.then), ("lift", "legs", "40 kg", "42.5 kg"))
        # Two sessions at the new weight, because the score uses the second-best one.
        for ago in (0, 1):
            data = self.payload(started=timezone.now() - datetime.timedelta(days=ago, minutes=50), minutes=10)
            data["exercises"] = [{"exerciseId": self.squat.pk, "sets": [{"reps": 8, "weight": 42.5, "done": True}] * 6}]
            services.record_session(self.priya, data)
        gained = 4 * (standing.standing(self.priya).score.strength - before)
        self.assertAlmostEqual(gained, step.points, delta=1)

    def test_a_beginner_below_the_scale_is_not_promised_points(self):
        self.turn_on()
        self.train(kg=5)
        self.assertEqual(self.step().kind, "hold")


class SettingsPageTests(StandingTestCase):
    def test_turning_it_on(self):
        url = reverse("workouts:score")
        self.assertContains(self.client.get(url), "Show my score")
        self.assertRedirects(
            self.client.post(url, {"kg": "61.3", "days_per_week": "4", "view": "bar"}), reverse(HOME)
        )
        profile = ScoreProfile.objects.get(user=self.priya)
        self.assertEqual((profile.days_per_week, profile.view), (4, "bar"))
        self.assertEqual(BodyWeight.objects.get(user=self.priya).kg, Decimal("61.3"))

    def test_a_second_weight_on_one_day_replaces_the_first_and_later_ones_add_up(self):
        self.turn_on(kg="61.3")
        self.turn_on(kg="60")
        self.assertEqual([w.kg for w in BodyWeight.objects.all()], [60])
        BodyWeight.objects.update(date=timezone.localdate() - datetime.timedelta(days=40))
        self.assertContains(self.client.get(reverse(HOME)), "Update it")  # an old weight is asked about
        self.turn_on(kg="59")
        self.assertEqual([w.kg for w in BodyWeight.objects.all()], [60, 59])

    def test_impossible_values_are_refused(self):
        for bad in ({"kg": "5"}, {"kg": "900"}, {"kg": "x"}, {"days_per_week": "1"}, {"days_per_week": "7"}, {"view": "x"}):
            data = {"kg": "61", "days_per_week": "3", "view": "ascent", **bad}
            self.assertEqual(self.client.post(reverse("workouts:score"), data).status_code, 200, bad)
        self.assertFalse(ScoreProfile.objects.exists())

    def test_turning_it_off_deletes_the_weights_and_keeps_the_workouts(self):
        self.turn_on()
        self.turn_on(self.rahul)
        self.train(weeks=1)
        self.client.post(reverse("workouts:score_off"))
        self.assertEqual([p.user for p in ScoreProfile.objects.all()], [self.rahul])
        self.assertEqual([w.user for w in BodyWeight.objects.all()], [self.rahul])
        self.assertEqual(WorkoutSession.objects.filter(user=self.priya).count(), 3)


class ViewSwitchTests(StandingTestCase):
    def switch(self, view):
        return self.client.post(reverse("workouts:score_view"), {"view": view})

    def test_ascent_first_then_whichever_they_pick(self):
        self.turn_on()
        self.turn_on(self.rahul)
        self.train()
        self.assertContains(self.client.get(reverse(HOME)), "score--ascent")
        self.assertRedirects(self.switch("bar"), reverse(HOME))
        page = self.client.get(reverse(HOME))
        self.assertContains(page, "score--bar")
        self.assertContains(page, "plate--rhythm")
        self.switch("nonsense")
        self.assertEqual(ScoreProfile.objects.get(user=self.priya).view, "bar")
        self.assertEqual(ScoreProfile.objects.get(user=self.rahul).view, "ascent")

    def test_both_views_show_the_same_score_and_rank(self):
        self.turn_on()
        self.train()
        s = standing.standing(self.priya)
        for view in ScoreProfile.View.values:
            self.switch(view)
            page = self.client.get(reverse(HOME))
            self.assertContains(page, f"Your FitScore is </span>{s.score.total}")
            self.assertContains(page, s.rank)

    def test_it_moves_once_for_a_new_score_and_then_keeps_still(self):
        self.turn_on()
        self.train()
        self.assertContains(self.client.get(reverse(HOME)), "score--fresh")
        self.assertNotContains(self.client.get(reverse(HOME)), "score--fresh")
        self.switch("bar")
        self.assertContains(self.client.get(reverse(HOME)), "score--fresh")

    def test_start_goes_to_the_next_day_of_the_program(self):
        page = self.client.get(reverse(HOME))
        self.assertContains(page, f"{reverse('workouts:workout')}?day={self.day_a.pk}")
        self.assertContains(page, "Start Day A · Legs")

    def test_someone_with_another_role_keeps_the_navy_page(self):
        self.assertContains(self.client.get(reverse(HOME)), "page--ascent")
        GymRole.objects.create(user=self.priya, gym=self.gym, role=Role.TRAINER, status=Status.ACTIVE)
        page = self.client.get(reverse(HOME))
        self.assertNotContains(page, "page--ascent")
        self.assertContains(page, "score--ascent")


class WhoSeesItTests(StandingTestCase):
    def test_no_trainer_or_owner_page_shows_the_score_or_the_weight(self):
        olga = self.person("olga@example.com", "Olga Owner", Role.OWNER)
        self.turn_on()
        self.train()
        session = WorkoutSession.objects.filter(user=self.priya).first()
        for viewer, urls in {
            self.tara: [
                reverse("training:client", args=[self.priya.pk]),
                reverse("workouts:client_progress", args=[self.priya.pk]),
                reverse("workouts:client_session", args=[self.priya.pk, session.pk]),
                reverse("training:clients"),
            ],
            olga: [reverse("memberships:member", args=[self.priya.pk]), reverse("memberships:members")],
        }.items():
            self.client.force_login(viewer)
            for url in urls:
                page = self.client.get(url)
                self.assertEqual(page.status_code, 200, url)
                content = page.content.decode().split("<main", 1)[1]
                for private in ("61.3", "FitScore", standing.standing(self.priya).rank, " camp"):
                    self.assertNotIn(private, content, url)

    def test_each_person_sees_only_their_own(self):
        self.turn_on()
        self.train()
        self.client.force_login(self.rahul)
        for url in (reverse(HOME), reverse("workouts:score")):
            self.assertNotContains(self.client.get(url), "61.3")

    def test_someone_who_left_can_still_see_and_delete_theirs(self):
        self.turn_on()
        self.train(weeks=4)
        end_member_role(GymRole.objects.get(user=self.priya, role=Role.MEMBER))
        self.assertContains(self.client.get(reverse("workouts:score")), "61.3")
        self.client.post(reverse("workouts:score_off"))
        self.assertFalse(BodyWeight.objects.exists())


class DrawingTests(SimpleTestCase):
    def test_every_path_stays_on_the_map(self):
        rng = random.Random(3)
        paths = [[0], [1000] * 10, [0] * 10, list(range(0, 1000, 100)), list(range(1000, 0, -100))]
        paths += [[rng.randrange(1001) for _ in range(rng.randrange(1, 11))] for _ in range(200)]
        for path in paths:
            rank = fs.held_rank(path)
            higher = [name for at, name in fs.RANKS if at > dict((n, a) for a, n in fs.RANKS)[rank]]
            d = standing._terrain(path, rank, higher[0] if higher else "")
            self.assertTrue(20 <= d["y"] <= 270 and d["x"] == standing.TODAY_X, (path, d["y"]))
            for camp in d["camps"]:
                self.assertTrue(0 < camp["label_y"] < standing.MAP_H, path)
            if higher:  # the next camp is always on the map
                self.assertTrue(any(c["is_next"] for c in d["camps"]), path)
            gaps = sorted(c["y"] for c in d["camps"])
            self.assertTrue(all(b - a >= 20 for a, b in zip(gaps, gaps[1:])), path)

    def test_a_better_week_is_drawn_higher(self):
        trail = standing._terrain([400, 500, 450])["trail"]
        first, second, third = (float(p.split(",")[1]) for p in trail[1:].split(" L"))
        self.assertTrue(second < third < first)  # smaller y is higher up

    def test_plates_grow_with_the_points_and_fit_their_text(self):
        parts = [{"name": n, "got": g, "percent": p} for n, g, p in (("Rhythm", 400, 100), ("Strength", 200, 50), ("Climb", 0, 0))]
        heights = [p["height"] for p in standing._bar(parts)["plates"]]
        self.assertEqual(heights, [250, 125, 64])
        self.assertEqual([p["height"] for p in standing._bar(None)["plates"]], [0, 0, 0])
