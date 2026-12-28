"""
Tests for M14: the opt-in leaderboard. Most of them are about who does NOT
appear, and who can't look.

Run with: python manage.py test workouts.test_leaderboard
"""

from unittest import mock

from django.urls import reverse
from django.utils import timezone

from accounts import consent
from gyms.models import Gym, GymRole
from gyms.services import end_member_role

from . import leaderboard, standing
from .models import LeaderboardEntry, ScoreProfile, WorkoutSession
from .test_standing import StandingTestCase
from .tests import Role, Status

URL = "workouts:leaderboard"


class LeaderboardTestCase(StandingTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse(URL)

    def scored(self, user, kg=40, **train):
        """Give them a FitScore with a revealed rank, without joining anything."""
        self.turn_on(user, days=train.pop("days", 3))
        self.train(user, weeks=1, kg=kg, **train)
        return user

    def player(self, n, kg=40, name=None, gym=None):
        user = self.person(f"p{n}@example.com", f"Player{n} Surname{n}", Role.MEMBER, gym=gym)
        self.scored(user, kg=kg)
        leaderboard.join(user, gym or self.gym, name or f"Nick{n}")
        return user

    def players(self, count, start=1):
        return [self.player(n, kg=20 + 5 * n) for n in range(start, start + count)]

    def open_as(self, user):
        self.client.force_login(user)
        return self.client.get(self.url)


class JoiningTests(LeaderboardTestCase):
    def test_a_score_alone_never_puts_anyone_on_it(self):
        self.scored(self.priya)
        self.assertFalse(LeaderboardEntry.objects.exists())

    def test_the_join_screen_says_what_others_will_see_then_joining_works(self):
        self.scored(self.priya)
        page = self.client.get(self.url)
        self.assertContains(page, "how many days a week you plan to train")
        self.assertContains(page, standing.standing(self.priya).score.total)
        self.assertFalse(LeaderboardEntry.objects.exists())  # looking isn't joining
        self.assertRedirects(self.client.post(self.url, {"name": "  Iron   P "}), self.url)
        entry = LeaderboardEntry.objects.get()
        self.assertEqual((entry.user, entry.gym, entry.name), (self.priya, self.gym, "Iron P"))
        self.assertEqual(entry.terms, LeaderboardEntry.CURRENT_TERMS)

    def test_not_without_a_score_or_before_the_rank_is_revealed(self):
        self.assertContains(self.client.get(self.url), "once your rank is revealed")
        self.client.post(self.url, {"name": "P"})
        self.turn_on()
        self.train(weeks=1, per_week=2)
        self.assertContains(self.client.get(self.url), "once your rank is revealed")
        self.client.post(self.url, {"name": "P"})
        self.assertFalse(LeaderboardEntry.objects.exists())

    def test_not_on_a_guessed_weight(self):
        self.train(weeks=1)
        self.assertContains(self.client.get(self.url), "Add your weight first")
        self.client.post(self.url, {"name": "P"})
        self.assertFalse(LeaderboardEntry.objects.exists())

    def test_two_people_cant_use_one_name(self):
        self.player(1, name="Tiger")
        self.scored(self.priya)
        self.assertContains(self.client.post(self.url, {"name": "tiger"}), "already uses this name")
        self.assertFalse(LeaderboardEntry.objects.filter(user=self.priya).exists())

    def test_changing_the_name_keeps_one_entry(self):
        self.scored(self.priya)
        self.client.post(self.url, {"name": "One"})
        self.client.post(self.url, {"name": "Two"})
        self.assertEqual(LeaderboardEntry.objects.get().name, "Two")

    def test_new_members_are_told_about_it_at_signup(self):
        self.assertEqual(consent.CURRENT_VERSION, 2)
        self.client.force_login(self.person("new@example.com", "New", Role.TRAINER))
        page = self.client.get(reverse("gyms:join_consent", args=[self.gym.invite_code]), follow=True)
        self.assertContains(page, "unless you choose to join your gym's leaderboard")


class RankingTests(LeaderboardTestCase):
    def test_closed_below_five_and_no_names_shown(self):
        people = self.players(4)
        page = self.open_as(people[0])
        self.assertContains(page, "4 of 5 people so far")
        self.assertNotContains(page, "Nick2")

    def test_highest_score_first(self):
        people = self.players(5)
        board = leaderboard.board(people[0], self.gym)
        scores = [r.score for r in board.rows]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(board.rows[0].name, "Nick5")
        self.assertEqual([r.name for r in board.rows if r.is_me], ["Nick1"])
        self.assertEqual(board.rows[0].score, standing.standing(people[4]).score.total)
        self.assertContains(self.open_as(people[0]), "Nick5")

    def test_equal_scores_share_a_place(self):
        people = [self.player(n, kg=kg) for n, kg in enumerate((60, 50, 50, 40, 30), 1)]
        self.assertEqual([r.place for r in leaderboard.board(people[0], self.gym).rows], [1, 2, 2, 4, 5])

    def test_below_the_top_only_they_see_their_place(self):
        people = self.players(5)
        with mock.patch.object(leaderboard, "ROWS_SHOWN", 4):
            self.assertContains(self.open_as(people[0]), "in place <strong>5</strong>")
            other = self.open_as(people[1])
        self.assertNotContains(other, "Nick1")
        self.assertNotContains(other, "Only you see this")

    def test_someone_whose_score_is_gone_drops_out(self):
        people = self.players(6)
        WorkoutSession.objects.filter(user=people[5]).delete()
        self.assertNotContains(self.open_as(people[0]), "Nick6")
        self.assertContains(self.open_as(people[5]), "You have no score to show right now")


class WhoSeesWhatTests(LeaderboardTestCase):
    def test_someone_who_hasnt_joined_appears_nowhere_on_it(self):
        self.scored(self.priya, days=6)
        people = self.players(5)
        content = self.open_as(people[0]).content.decode()
        for trace in ("Priya", "6 days a week", "are hidden", "nonymous"):
            self.assertNotIn(trace, content)
        self.assertEqual(leaderboard.board(people[0], self.gym).ready, 5)

    def test_only_people_on_it_can_look(self):
        self.players(5)
        self.scored(self.priya)
        page = self.open_as(self.priya)
        self.assertTemplateUsed(page, "workouts/leaderboard_join.html")
        self.assertNotContains(page, "Nick")
        self.assertIsNone(leaderboard.board(self.priya, self.gym))
        olga = self.person("olga@example.com", "Olga Owner", Role.OWNER)
        for staff in (self.tara, olga):
            self.assertEqual(self.open_as(staff).status_code, 403)
            self.assertIsNone(leaderboard.board(staff, self.gym))

    def test_only_the_promised_facts_are_shown(self):
        people = self.players(5)
        content = self.open_as(people[0]).content.decode()
        for private in ("Surname2", "Player2", "p2@example.com", "61.3", "Back squat"):
            self.assertNotIn(private, content)
        self.assertEqual(
            set(leaderboard.Row.__dataclass_fields__), {"place", "name", "score", "rank", "days", "is_me"}
        )

    def test_trainer_and_owner_pages_still_show_no_score_after_joining(self):
        self.scored(self.priya)
        leaderboard.join(self.priya, self.gym, "Zorro")
        olga = self.person("olga@example.com", "Olga Owner", Role.OWNER)
        for viewer, url in (
            (self.tara, reverse("training:client", args=[self.priya.pk])),
            (olga, reverse("memberships:member", args=[self.priya.pk])),
        ):
            self.client.force_login(viewer)
            content = self.client.get(url).content.decode().split("<main", 1)[1]
            for private in ("Zorro", "FitScore", standing.standing(self.priya).rank):
                self.assertNotIn(private, content)

    def test_other_gyms_are_separate(self):
        other = Gym.objects.create(name="Other Gym")
        self.player(9, name="Stranger", gym=other)
        people = self.players(5)
        self.assertNotContains(self.open_as(people[0]), "Stranger")

    def test_a_new_wording_hides_everyone_until_they_agree_again(self):
        people = self.players(5)
        with mock.patch.object(LeaderboardEntry, "CURRENT_TERMS", 2):
            self.assertIsNone(leaderboard.board(people[0], self.gym))


class LeavingTests(LeaderboardTestCase):
    def setUp(self):
        super().setUp()
        self.people = self.players(6)
        self.last = self.people[5]

    def assert_gone(self):
        self.assertNotContains(self.open_as(self.people[0]), "Nick6")

    def test_leaving_is_immediate_and_keeps_the_score(self):
        self.client.force_login(self.last)
        self.client.post(reverse("workouts:leaderboard_leave"))
        self.assertFalse(LeaderboardEntry.objects.filter(user=self.last).exists())
        self.assertTrue(ScoreProfile.objects.filter(user=self.last).exists())
        self.assert_gone()

    def test_leaving_needs_a_post_and_only_removes_yourself(self):
        self.client.force_login(self.last)
        self.assertEqual(self.client.get(reverse("workouts:leaderboard_leave")).status_code, 405)
        self.client.post(reverse("workouts:leaderboard_leave"), {"user": self.people[0].pk})
        self.assertEqual(LeaderboardEntry.objects.count(), 5)
        self.assertTrue(LeaderboardEntry.objects.filter(user=self.people[0]).exists())

    def test_deleting_the_weight_leaves_and_entering_one_doesnt_rejoin(self):
        standing.forget_weight(self.last)
        self.turn_on(self.last)
        self.assertIsNone(leaderboard.board(self.last, self.gym))
        self.assert_gone()

    def test_leaving_the_gym_removes_them_and_coming_back_doesnt_rejoin(self):
        end_member_role(GymRole.objects.get(user=self.last, role=Role.MEMBER))
        self.assertEqual(self.open_as(self.last).status_code, 403)
        self.assert_gone()
        GymRole.objects.create(
            user=self.last, gym=self.gym, role=Role.MEMBER, status=Status.ACTIVE, started_at=timezone.now()
        )
        self.assertTemplateUsed(self.open_as(self.last), "workouts/leaderboard_join.html")
        self.assert_gone()
        # Their old entry must not block joining again, for them or for the name.
        leaderboard.join(self.last, self.gym, "Nick6")
        self.assertIsNotNone(leaderboard.board(self.last, self.gym))
