"""Muscles trained (PRD M23) and the client weeks (T5). Who may open these pages is in core/tests.py."""

import datetime

from django.urls import reverse
from django.utils import timezone

from core.permissions import own_sessions
from gyms.models import GymRole
from training import services as training_services
from training.models import Exercise

from . import body, services
from .tests import HistoryTestCase


class MusclesTests(HistoryTestCase):
    def picture(self, day=None):
        return body.picture(own_sessions(self.priya), day)

    def sets(self, picture):
        return {m["key"]: m["sets"] for m in picture["muscles"] if m["sets"]}

    def page(self, viewer=None):
        self.client.force_login(viewer or self.priya)
        name, args = ("workouts:client_progress", [self.priya.pk]) if viewer else ("workouts:progress", [])
        return self.client.get(reverse(name, args=args))

    def test_counts_sets_per_main_muscle_in_the_last_7_days(self):
        self.log(days_ago=0)  # 2 squat sets
        self.log(days_ago=6)  # the first day that still counts
        self.log(days_ago=7)  # too old
        self.log(days_ago=1, exercise=self.bench)
        picture = self.picture()
        self.assertEqual(self.sets(picture), {"quads": 4, "chest": 2})
        self.assertEqual(picture["workouts"], 3)
        quads = next(m for m in picture["muscles"] if m["key"] == "quads")
        self.assertEqual((quads["level"], quads["detail"]), (1, "Back squat 4"))

    def test_brightness_steps(self):
        self.assertEqual([body.level(n) for n in (0, 1, 4, 5, 9, 10)], [0, 1, 1, 2, 2, 3])

    def test_full_body_and_cardio_are_listed_in_words(self):
        cardio = Exercise.objects.filter(gym__isnull=True, muscle_group="cardio").first()
        self.log(exercise=cardio)
        picture = self.picture()
        self.assertEqual(self.sets(picture), {})
        self.assertEqual(picture["also"], [("Cardio", 2)])
        self.assertContains(self.page(), "Also: cardio 2 sets")

    def test_every_muscle_can_be_drawn(self):
        drawn = {key for side in (body.FRONT, body.BACK) for key, _ in side if key}
        self.assertEqual(drawn, set(body.MUSCLES))

    def test_before_the_first_workout_the_coming_one_is_outlined(self):
        page = self.page()
        self.assertContains(page, "Your first workout, Day A · Legs, lights up the outlined ones.")
        self.assertContains(page, 'class="m m--next" data-muscle="quads"')
        self.assertNotContains(page, 'class="m m--next" data-muscle="chest"')

    def test_after_a_break_it_says_whats_next_and_not_what_was_missed(self):
        self.log(day=self.day_a, days_ago=20)
        page = self.page()
        self.assertContains(page, "Your next workout, Day B · Push, lights up the outlined ones.")
        self.assertNotContains(page, "missed")

    def test_no_program_and_no_workouts(self):
        self.client.force_login(self.rahul)
        self.assertContains(self.client.get(reverse("workouts:progress")), "Lights up after the first workout.")

    def test_trainer_sees_it_named_and_without_the_members_button(self):
        page = self.page(self.tara)
        self.assertContains(page, "Priya's first workout")
        self.assertNotContains(page, "Go to Day A")
        self.assertContains(self.page(), "Go to Day A")

    def test_someone_who_left_keeps_the_picture_but_has_no_next_workout(self):
        self.log(day=self.day_a)
        GymRole.objects.filter(user=self.priya).update(status=GymRole.Status.ENDED)
        page = self.page()
        self.assertContains(page, "Back squat 2")
        self.assertNotContains(page, "Next: ")


class ClientWeeksTests(HistoryTestCase):
    def joined(self, days_ago):
        GymRole.objects.filter(user=self.priya).update(started_at=timezone.now() - datetime.timedelta(days=days_ago))

    def row(self):
        return services.client_rows(self.tara, self.gym)[0]

    def group(self):
        return services.client_groups([self.row()])[0][0]

    def test_seven_day_blocks_ending_today(self):
        self.joined(100)
        for days_ago in (0, 6, 7, 27, 28, 34, 35):
            self.log(days_ago=days_ago)
        self.assertEqual(self.row().weeks, [2, 1, 0, 1, 2])
        self.assertEqual(self.row().last_7_days, 2)

    def test_weeks_before_they_joined_are_blank(self):
        self.joined(8)
        self.log(days_ago=1)
        self.assertEqual(self.row().weeks, [None, None, None, 0, 1])
        self.assertEqual(self.group(), "Just started")

    def test_workouts_from_before_joining_still_show(self):
        self.joined(3)
        self.log(days_ago=15)
        self.assertEqual(self.row().weeks, [None, None, 1, 0, 0])

    def test_slowing_down(self):
        self.joined(100)
        for days_ago in (30, 29, 28, 23, 22, 21, 16, 15, 14, 8, 1):  # 3, 3, 3, 1, 1
            self.log(days_ago=days_ago)
        self.assertEqual(self.group(), "Check in with")
        self.client.force_login(self.tara)
        self.assertContains(self.client.get(reverse("training:clients")), "Was about 3 a week")

    def test_half_as_much_is_still_on_track(self):
        self.joined(100)
        for days_ago in (29, 28, 22, 21, 15, 14, 8, 1):  # 2, 2, 2, 1, 1
            self.log(days_ago=days_ago)
        self.assertEqual(self.group(), "On track")

    def test_two_weeks_of_nothing_always_means_check_in(self):
        self.joined(100)
        self.assertEqual(self.group(), "Check in with")
        self.assertEqual(self.row().was, 0)  # never had a habit to compare with

    def test_never_logged_and_new_is_not_a_worry_yet(self):
        self.joined(13)
        self.assertEqual(self.group(), "Just started")
        self.joined(14)
        self.assertEqual(self.group(), "Check in with")

    def test_groups_in_order_and_only_own_clients(self):
        self.joined(100)
        training_services.assign_trainer(self.rahul, self.gym, self.tara)  # joined today
        self.client.force_login(self.tara)
        page = self.client.get(reverse("training:clients"))
        self.assertEqual([title for title, _ in page.context["groups"]], ["Check in with", "Just started"])
        self.client.force_login(self.tom)
        self.assertContains(self.client.get(reverse("training:clients")), "No clients yet")
