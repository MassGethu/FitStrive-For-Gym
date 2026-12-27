"""
The trainer's reaction (PRD T10). Who may react, by role, is in core/tests.py.
The rest ring and the last set (M21, M22) are only JavaScript: they're checked
by hand (docs/WALKTHROUGH.md, section 4).
"""

import datetime

from django.urls import reverse
from django.utils import timezone

from . import services
from .models import SessionReaction
from .tests import HistoryTestCase


class ReactionTests(HistoryTestCase):
    def setUp(self):
        super().setUp()
        self.session = self.log(days_ago=1)
        self.url = reverse("workouts:client_react", args=[self.priya.pk, self.session.pk])

    def react(self, kind, **headers):
        self.client.force_login(self.tara)
        return self.client.post(self.url, {"kind": kind}, headers=headers)

    def home(self):
        self.client.force_login(self.priya)
        return self.client.get(reverse("core:home"))

    def test_set_change_and_remove(self):
        self.react("clap")
        self.react("fire")
        reaction = SessionReaction.objects.get()  # changed, not added
        self.assertEqual((reaction.kind, reaction.author, reaction.author_name), ("fire", self.tara, self.tara.name))
        self.react("")
        self.assertFalse(SessionReaction.objects.exists())

    def test_with_and_without_javascript(self):
        self.assertRedirects(
            self.react("clap"),
            reverse("workouts:client_session", args=[self.priya.pk, self.session.pk]) + "#react",
        )
        self.assertEqual(self.react("fire", accept="application/json").json(), {"kind": "fire"})

    def test_unknown_reaction_is_refused(self):
        self.assertEqual(self.react("nope").status_code, 400)
        self.assertFalse(SessionReaction.objects.exists())

    def test_get_is_refused(self):
        self.client.force_login(self.tara)
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_trainers_page_shows_which_one_is_chosen(self):
        self.react("clap")
        page = self.client.get(reverse("workouts:client_session", args=[self.priya.pk, self.session.pk]))
        # The chosen button sends "", which takes the reaction back.
        self.assertContains(page, 'value="" data-kind="clap" aria-label="Well done" aria-pressed="true"')
        self.assertContains(page, 'value="fire" data-kind="fire" aria-label="On fire" aria-pressed="false"')

    def test_service_refuses_anyone_but_the_current_trainer(self):
        with self.assertRaises(PermissionError):
            services.save_reaction(self.session, self.tom, "clap")

    def test_member_sees_it_on_home_until_the_next_workout(self):
        self.assertNotContains(self.home(), "saw your workout")
        self.react("strong")
        self.assertContains(self.home(), "Tara saw your workout")
        self.log()
        self.assertNotContains(self.home(), "saw your workout")
        # It stays on the workout itself, and in History.
        self.assertContains(self.client.get(reverse("workouts:session", args=[self.session.pk])), "💪")
        self.assertContains(self.client.get(reverse("workouts:history")), "💪")

    def test_adding_a_missed_day_counts_as_the_next_workout(self):
        self.react("strong")
        self.log(days_ago=3)
        self.assertNotContains(self.home(), "saw your workout")

    def test_it_lands_once_and_again_if_changed(self):
        self.react("strong")
        self.assertContains(self.home(), "from-trainer--fresh")
        self.assertNotContains(self.home(), "from-trainer--fresh")
        self.react("fire")
        self.assertContains(self.home(), "from-trainer--fresh")

    def test_reaction_to_an_older_workout_still_reaches_them(self):
        self.log()
        self.react("clap")
        self.assertContains(self.home(), "Tara saw your workout")

    def test_someone_elses_reaction_is_not_shown(self):
        SessionReaction.objects.create(
            session=self.session, author=self.tara, author_name="Tara", kind="fire",
            created_at=timezone.now() + datetime.timedelta(minutes=1),
        )
        self.assertIsNone(services.fresh_reaction(self.tom))
        self.assertIsNotNone(services.fresh_reaction(self.priya))

    def test_name_stays_if_the_trainers_account_goes(self):
        self.react("clap")
        SessionReaction.objects.update(author=None)
        self.assertContains(self.home(), "Tara")
