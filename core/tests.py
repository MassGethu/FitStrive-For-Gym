"""
PRD section 7, checked over HTTP: who can see and change what.

These tests are the permission table written as code, row by row, for
every kind of person who could ask:

    priya   the member herself            rahul   another member, same gym
    tara    Priya's assigned trainer      tom     a trainer at the gym, not hers
    olga    the gym's owner               otto    the owner of another gym
    tina    a trainer at the other gym    (anon)  not logged in

Then the two "when relationships end" cases: Priya is reassigned to Tom, and
Priya leaves the gym. The feature tests in each app check the same rules
through services; these check the pages people actually open.

Status codes: 403 means "you're not allowed this kind of page" (wrong role),
404 means "no such thing for you" (right role, someone else's data), so a
page never confirms that another person's record exists.

Run with: python manage.py test core
"""

import datetime
import os
import json
import uuid
from decimal import Decimal

from django.test import TestCase
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from django.utils import timezone

from gyms.models import Gym, GymRole
from gyms.tests import make_user
from memberships.models import MembershipPlan
from memberships.services import create_membership, record_payment, renewals_ahead
from training import services as training_services
from training.models import Exercise, Template
from workouts import services as workout_services
from workouts.models import WorkoutSession

Role, Status = GymRole.Role, GymRole.Status


class SectionSevenTestCase(TestCase):
    def setUp(self):
        self.gym = Gym.objects.create(name="Iron Temple")
        self.olga = self.person("olga@example.com", "Olga Owner", Role.OWNER)
        self.tara = self.person("tara@example.com", "Tara Trainer", Role.TRAINER)
        self.tom = self.person("tom@example.com", "Tom Trainer", Role.TRAINER)
        self.priya = self.person("priya@example.com", "Priya Sharma", Role.MEMBER, phone="9876543210")
        self.rahul = self.person("rahul@example.com", "Rahul Mehta", Role.MEMBER)
        training_services.assign_trainer(self.priya, self.gym, self.tara)

        self.other_gym = Gym.objects.create(name="Other Gym")
        self.otto = self.person("otto@example.com", "Otto Owner", Role.OWNER, gym=self.other_gym)
        self.tina = self.person("tina@example.com", "Tina Trainer", Role.TRAINER, gym=self.other_gym)

        # Priya's membership and payment (the gym's records).
        plan = MembershipPlan.objects.create(gym=self.gym, name="Quarterly", duration_days=90, price=Decimal("4500"))
        self.membership = create_membership(self.priya, self.gym, plan, timezone.localdate())
        record_payment(self.membership, Decimal("4321"), timezone.localdate(), "upi")

        # Tara's template, assigned to Priya as her own program.
        self.squat = Exercise.objects.get(name="Back squat", gym__isnull=True)
        self.template = Template.objects.create(trainer=self.tara, gym=self.gym, name="Strength base")
        day = training_services.add_day(self.template, "Day A · Legs")
        training_services.add_item(day, self.squat, 3, 5, Decimal("40"))
        self.program = training_services.assign_template(self.template, self.priya, self.tara)

        # One logged session, 5 × 63.5 kg (a weight to look for on pages), with Tara's comment.
        self.session = self.log(self.priya, Decimal("63.5"))
        workout_services.save_comment(self.session, self.tara, "Lovely depth")
        workout_services.save_reaction(self.session, self.tara, "strong")
        self.rahuls_session = self.log(self.rahul, Decimal("20"))

    def person(self, email, name, role, gym=None, **extra):
        user = make_user(email, name=name, **extra)
        GymRole.objects.create(user=user, gym=gym or self.gym, role=role, status=Status.ACTIVE)
        return user

    def log(self, user, weight):
        started = timezone.now() - datetime.timedelta(hours=2)
        data = {
            "clientId": str(uuid.uuid4()),
            "startedAt": started.isoformat(),
            "endedAt": (started + datetime.timedelta(minutes=40)).isoformat(),
            "exercises": [{"exerciseId": self.squat.pk, "sets": [{"reps": 5, "weight": str(weight), "done": True}]}],
        }
        return workout_services.record_session(user, data).session

    # -- helpers ----------------------------------------------------------------------------------

    def as_(self, user):
        self.client.force_login(user)
        return self.client

    def status(self, user, url, method="get", data=None):
        if user is None:
            self.client.logout()
        else:
            self.client.force_login(user)
        return getattr(self.client, method)(url, data or {}).status_code

    def assert_codes(self, url, expected: dict, method="get"):
        """expected: {user: status code}. Checks each in turn, as a subtest."""
        for user, code in expected.items():
            with self.subTest(url=url, user=getattr(user, "name", "anon"), method=method):
                self.assertEqual(self.status(user, url, method), code)

    # URLs about Priya, used across the tests
    @property
    def urls(self):
        p, s = self.priya.pk, self.session.pk
        return {
            "owner_member": reverse("memberships:member", args=[p]),
            "owner_membership": reverse("memberships:membership", args=[self.membership.pk]),
            "trainer_client": reverse("training:client", args=[p]),
            "trainer_session": reverse("workouts:client_session", args=[p, s]),
            "trainer_progress": reverse("workouts:client_progress", args=[p]),
            "trainer_log": reverse("workouts:client_workout", args=[p]),
            "program_edit": reverse("training:program", args=[self.program.pk]),
            "template_edit": reverse("training:template", args=[self.template.pk]),
            "own_session": reverse("workouts:session", args=[s]),
            "own_session_edit": reverse("workouts:session_edit", args=[s]),
        }


class ProfileRowTests(SectionSevenTestCase):
    """Profile (name, email, phone, DOB, gender): member view+edit, trainer name only, owner view."""

    def test_member_views_and_edits_own_profile(self):
        client = self.as_(self.priya)
        page = client.get(reverse("accounts:profile"))
        self.assertContains(page, "9876543210")
        self.assertContains(page, "priya@example.com")
        response = client.post(
            reverse("accounts:profile"),
            {"name": "Priya S. Sharma", "phone": "9876500000", "date_of_birth": "1995-04-12", "gender": ""},
        )
        self.assertRedirects(response, reverse("accounts:profile"))
        self.priya.refresh_from_db()
        self.assertEqual((self.priya.name, self.priya.phone), ("Priya S. Sharma", "9876500000"))

    def test_profile_form_cannot_change_email_or_staff_flags(self):
        self.as_(self.priya).post(
            reverse("accounts:profile"),
            {"name": "Priya", "phone": "", "date_of_birth": "1995-04-12", "gender": "",
             "email": "evil@example.com", "is_staff": "on"},
        )
        self.priya.refresh_from_db()
        self.assertEqual(self.priya.email, "priya@example.com")
        self.assertFalse(self.priya.is_staff)

    def test_assigned_trainer_sees_name_only(self):
        page = self.as_(self.tara).get(self.urls["trainer_client"])
        self.assertContains(page, "Priya Sharma")
        for private in ("9876543210", "priya@example.com", "1995"):
            self.assertNotContains(page, private)

    def test_owner_sees_profile(self):
        page = self.as_(self.olga).get(self.urls["owner_member"])
        self.assertContains(page, "9876543210")
        self.assertContains(page, "priya@example.com")

    def test_nobody_else_sees_the_profile(self):
        self.assert_codes(self.urls["owner_member"], {self.tara: 403, self.rahul: 403, self.otto: 404, None: 302})
        self.assert_codes(self.urls["trainer_client"], {self.tom: 404, self.tina: 404, self.olga: 403, self.rahul: 403})


class MembershipRowTests(SectionSevenTestCase):
    """Memberships and payments: member views own, trainer no, owner full."""

    def test_member_sees_own_membership_and_payments(self):
        page = self.as_(self.priya).get(reverse("workouts:my_gym"))
        self.assertContains(page, "Quarterly")
        self.assertContains(page, "4,321")

    def test_member_doesnt_see_another_members_payments(self):
        page = self.as_(self.rahul).get(reverse("workouts:my_gym"))
        self.assertNotContains(page, "4,321")

    def test_owner_has_full_access_and_trainers_none(self):
        self.assert_codes(
            self.urls["owner_membership"],
            {self.olga: 200, self.tara: 403, self.tom: 403, self.priya: 403, self.otto: 404},
        )

    def test_trainer_pages_show_no_money(self):
        page = self.as_(self.tara).get(self.urls["trainer_client"])
        self.assertNotContains(page, "4,321")
        self.assertNotContains(page, "Quarterly")


class ProgramRowTests(SectionSevenTestCase):
    """Program (member's copy): member views, assigned trainer full, owner no."""

    def test_member_views_own_program(self):
        page = self.as_(self.priya).get(reverse("workouts:program"))
        self.assertContains(page, "Strength base")
        self.assertContains(page, "Back squat")

    def test_only_the_assigned_trainer_edits_it(self):
        self.assert_codes(
            self.urls["program_edit"],
            {self.tara: 200, self.tom: 404, self.tina: 404, self.olga: 403, self.priya: 403, None: 302},
        )

    def test_owner_pages_never_show_program_contents(self):
        page = self.as_(self.olga).get(self.urls["owner_member"])
        self.assertNotContains(page, "Strength base")
        self.assertNotContains(page, "Back squat")


class SessionRowTests(SectionSevenTestCase):
    """Sessions and sets: member full; trainer view + comment + log on behalf; owner date and count only."""

    def test_member_has_full_access(self):
        self.assert_codes(self.urls["own_session"], {self.priya: 200})
        self.assert_codes(self.urls["own_session_edit"], {self.priya: 200})
        self.assert_codes(reverse("workouts:session_delete", args=[self.session.pk]), {self.priya: 200})

    def test_nobody_else_opens_the_members_own_pages(self):
        for name in ("own_session", "own_session_edit"):
            self.assert_codes(
                self.urls[name],
                {self.rahul: 404, self.tara: 404, self.tom: 404, self.olga: 404, self.otto: 404, None: 302},
            )
        self.assert_codes(
            reverse("workouts:session_delete", args=[self.session.pk]), {self.tara: 404, self.olga: 404}, method="post"
        )
        self.assertTrue(WorkoutSession.objects.filter(pk=self.session.pk).exists())

    def test_assigned_trainer_views_comments_and_logs(self):
        self.assert_codes(self.urls["trainer_session"], {self.tara: 200})
        self.assert_codes(self.urls["trainer_log"], {self.tara: 200})
        self.as_(self.tara).post(self.urls["trainer_session"], {"text": "Next time 65"})
        self.assertTrue(self.session.comments.filter(author=self.tara, text="Next time 65").exists())

    def test_other_trainers_owner_and_members_cant_use_trainer_pages(self):
        for name in ("trainer_session", "trainer_log"):
            self.assert_codes(
                self.urls[name],
                {self.tom: 404, self.tina: 404, self.olga: 403, self.otto: 403, self.priya: 403, self.rahul: 403},
            )

    def test_trainer_cannot_read_another_members_session_through_a_client_url(self):
        url = reverse("workouts:client_session", args=[self.priya.pk, self.rahuls_session.pk])
        self.assert_codes(url, {self.tara: 404})

    def test_owner_sees_last_date_and_count_but_no_sets(self):
        for url in (self.urls["owner_member"], reverse("memberships:members")):
            page = self.as_(self.olga).get(url)
            self.assertContains(page, "Last workout")
            self.assertNotContains(page, "63.5")
            self.assertNotContains(page, "Lovely depth")
            self.assertNotContains(page, "💪")

    def test_only_the_assigned_trainer_reacts(self):
        url = reverse("workouts:client_react", args=[self.priya.pk, self.session.pk])
        for user, code in ((self.tom, 404), (self.tina, 404), (self.olga, 403), (self.otto, 403), (self.priya, 403),
                           (self.rahul, 403), (None, 302), (self.tara, 302)):
            with self.subTest(user=user and user.name):
                self.client.logout()
                if user:
                    self.client.force_login(user)
                self.assertEqual(self.client.post(url, {"kind": "fire"}).status_code, code)
        self.assertEqual([(r.author, r.kind) for r in self.session.reactions.all()], [(self.tara, "fire")])
        # Nor another member's session through a client's address.
        other = reverse("workouts:client_react", args=[self.priya.pk, self.rahuls_session.pk])
        self.assertEqual(self.as_(self.tara).post(other, {"kind": "fire"}).status_code, 404)

    def test_log_on_behalf_only_for_own_clients(self):
        url = reverse("workouts:client_sync", args=[self.priya.pk])
        payload = json.dumps({"clientId": str(uuid.uuid4()), "startedAt": timezone.now().isoformat(),
                              "endedAt": timezone.now().isoformat(), "exercises": []})
        for user, code in ((self.tom, 403), (self.olga, 403), (self.tina, 403), (self.rahul, 403), (self.tara, 201)):
            with self.subTest(user=user.name):
                self.client.force_login(user)
                response = self.client.post(url, payload, content_type="application/json")
                self.assertEqual(response.status_code, code)


class ProgressRowTests(SectionSevenTestCase):
    """Personal bests and progress: member views, assigned trainer views, owner no."""

    def test_codes(self):
        self.assert_codes(reverse("workouts:progress"), {self.priya: 200, None: 302})
        self.assert_codes(
            self.urls["trainer_progress"],
            {self.tara: 200, self.tom: 404, self.tina: 404, self.olga: 403, self.rahul: 403},
        )

    def test_own_progress_page_shows_only_own_data(self):
        page = self.as_(self.rahul).get(reverse("workouts:progress"))
        self.assertNotContains(page, "63.5")


class TemplateRowTests(SectionSevenTestCase):
    """Trainer templates: member no, trainer own only, owner no."""

    def test_codes(self):
        self.assert_codes(
            self.urls["template_edit"],
            {self.tara: 200, self.tom: 404, self.tina: 404, self.olga: 403, self.priya: 403, None: 302},
        )

    def test_template_list_shows_own_only(self):
        page = self.as_(self.tom).get(reverse("training:templates"))
        self.assertNotContains(page, "Strength base")


# --- When relationships end ------------------------------------------------------------------------


class ReassignmentTests(SectionSevenTestCase):
    """Trainer reassigned: the old trainer loses access at once; the member keeps everything."""

    def setUp(self):
        super().setUp()
        training_services.assign_trainer(self.priya, self.gym, self.tom)

    def test_old_trainer_loses_every_page(self):
        for name in ("trainer_client", "trainer_session", "trainer_progress", "trainer_log", "program_edit"):
            self.assert_codes(self.urls[name], {self.tara: 404})

    def test_new_trainer_gains_them(self):
        for name in ("trainer_client", "trainer_session", "trainer_progress", "trainer_log", "program_edit"):
            self.assert_codes(self.urls[name], {self.tom: 200})

    def test_member_keeps_program_and_comments(self):
        client = self.as_(self.priya)
        self.assertContains(client.get(reverse("workouts:program")), "Strength base")
        self.assertContains(client.get(self.urls["own_session"]), "Lovely depth")
        self.assertContains(client.get(self.urls["own_session"]), "💪")

    def test_old_trainer_cant_react_and_new_one_starts_fresh(self):
        url = reverse("workouts:client_react", args=[self.priya.pk, self.session.pk])
        self.assertEqual(self.as_(self.tara).post(url, {"kind": ""}).status_code, 404)
        self.assertNotContains(self.as_(self.tom).get(self.urls["trainer_session"]), 'aria-pressed="true"')
        self.as_(self.tom).post(url, {"kind": "clap"})
        self.assertEqual({r.kind for r in self.session.reactions.all()}, {"strong", "clap"})


class MemberLeavesTests(SectionSevenTestCase):
    """
    Member leaves the gym (owner ends their member role): the member keeps
    their sessions and a read-only copy of past programs; the gym keeps
    membership and payment records; trainer and owner lose workout data.
    """

    def setUp(self):
        super().setUp()
        role = GymRole.objects.get(user=self.priya, gym=self.gym, role=Role.MEMBER)
        role.status = Status.ENDED
        role.ended_at = timezone.now()
        role.save()

    def test_trainer_loses_access(self):
        for name in ("trainer_client", "trainer_session", "trainer_progress", "trainer_log", "program_edit"):
            self.assert_codes(self.urls[name], {self.tara: 404})
        url = reverse("workouts:client_react", args=[self.priya.pk, self.session.pk])
        self.assert_codes(url, {self.tara: 404}, method="post")

    def test_owner_loses_workout_data_but_keeps_payment_records(self):
        self.assert_codes(self.urls["owner_member"], {self.olga: 404})
        self.assertNotContains(self.as_(self.olga).get(reverse("memberships:members")), "Priya")
        # The gym's own records stay: the membership page still opens.
        self.assert_codes(self.urls["owner_membership"], {self.olga: 200})

    def test_member_keeps_sessions_progress_and_programs_read_only(self):
        client = self.as_(self.priya)
        self.assertEqual(client.get(self.urls["own_session"]).status_code, 200)
        self.assertEqual(client.get(reverse("workouts:history")).status_code, 200)
        self.assertEqual(client.get(reverse("workouts:progress")).status_code, 200)
        page = client.get(reverse("workouts:program"))
        self.assertContains(page, "Strength base")
        self.assertNotContains(page, reverse("training:program", args=[self.program.pk]))  # no edit link
        # ...but no new logging at a gym they left.
        self.assertEqual(client.get(reverse("workouts:today")).status_code, 403)


# --- Every page refuses visitors who aren't logged in ---------------------------------------------------


PUBLIC = {
    "core:home",  # logged out it is the landing page: core/test_landing.py
    "accounts:login", "accounts:logout", "accounts:password_reset", "accounts:password_reset_done",
    "accounts:password_reset_confirm", "accounts:password_reset_complete",
    "gyms:join", "gyms:join_consent", "gyms:trainer_join", "gyms:trainer_join_consent",
}


def all_named_urls(resolver=None, namespace=""):
    """Every named URL in the project as (name, pattern), walking included URL lists."""
    for entry in (resolver or get_resolver()).url_patterns:
        if isinstance(entry, URLResolver):
            if entry.namespace == "admin":
                continue  # Django's admin has its own login
            yield from all_named_urls(entry, f"{entry.namespace}:" if entry.namespace else namespace)
        elif isinstance(entry, URLPattern) and entry.name:
            yield f"{namespace}{entry.name}", entry.pattern


class LoggedOutTests(TestCase):
    """
    A guard against a future page that forgets its decorator: every URL that
    isn't on the PUBLIC list must send a logged-out visitor to the login page
    (or answer 401/405), for GET and POST alike.
    """

    def test_every_private_url_refuses_anonymous(self):
        checked = 0
        for name, pattern in all_named_urls():
            if name in PUBLIC:
                continue
            kwargs = {key: 1 for key in pattern.converters}
            url = reverse(name, kwargs=kwargs)
            for method in ("get", "post"):
                with self.subTest(url=url, method=method):
                    response = getattr(self.client, method)(url)
                    self.assertIn(response.status_code, (302, 401, 405))
                    if response.status_code == 302:
                        self.assertTrue(response["Location"].startswith(reverse("accounts:login")))
            checked += 1
        self.assertGreater(checked, 50)  # the walk really found the app's pages


class OwnerRemovesMemberTests(SectionSevenTestCase):
    """The same 'member leaves' rules, reached the way the owner really does it: the Remove button."""

    def test_only_the_owner_of_this_gym_can_remove(self):
        url = reverse("memberships:member_remove", args=[self.priya.pk])
        self.assert_codes(url, {self.tara: 403, self.priya: 403, self.otto: 404}, method="post")
        self.assertTrue(GymRole.objects.filter(user=self.priya, status=Status.ACTIVE, role=Role.MEMBER).exists())

    def test_get_only_asks(self):
        self.assertContains(self.as_(self.olga).get(reverse("memberships:member_remove", args=[self.priya.pk])), "Remove from gym")
        self.assertTrue(GymRole.objects.filter(user=self.priya, status=Status.ACTIVE, role=Role.MEMBER).exists())

    def test_removing_ends_access_and_keeps_records(self):
        response = self.as_(self.olga).post(reverse("memberships:member_remove", args=[self.priya.pk]))
        self.assertRedirects(response, reverse("memberships:members"))
        self.assert_codes(self.urls["trainer_session"], {self.tara: 404})
        self.assert_codes(self.urls["owner_member"], {self.olga: 404})
        self.assert_codes(self.urls["owner_membership"], {self.olga: 200})
        self.assert_codes(self.urls["own_session"], {self.priya: 200})
        # The trainer assignment ended too, so rejoining doesn't hand Tara the history back.
        self.assertIsNone(training_services.current_trainer(self.priya, self.gym))

    def test_former_member_home_links_to_their_records(self):
        self.as_(self.olga).post(reverse("memberships:member_remove", args=[self.priya.pk]))
        page = self.as_(self.priya).get(reverse("core:home"))
        self.assertContains(page, reverse("workouts:history"))
        self.assertContains(page, reverse("workouts:program"))


class OwnerRemovesTrainerTests(SectionSevenTestCase):
    """The Remove button on the Trainers page cuts a trainer's access; the member keeps everything."""

    def setUp(self):
        super().setUp()
        self.role = GymRole.objects.get(user=self.tara, gym=self.gym, role=Role.TRAINER)
        self.url = reverse("gyms:trainer_remove", args=[self.role.pk])

    def test_only_the_owner_of_this_gym_can_remove_and_get_only_asks(self):
        self.assert_codes(self.url, {self.tara: 403, self.priya: 403, self.otto: 404}, method="post")
        self.assertContains(self.as_(self.olga).get(self.url), "Remove trainer")
        self.role.refresh_from_db()
        self.assertEqual(self.role.status, Status.ACTIVE)

    def test_removing_ends_access_and_member_keeps_program(self):
        self.assert_codes(self.urls["trainer_session"], {self.tara: 200})
        self.assertRedirects(self.as_(self.olga).post(self.url), reverse("gyms:trainers"))
        self.assert_codes(self.urls["trainer_session"], {self.tara: 403})  # no longer a trainer at all
        self.assert_codes(self.urls["own_session"], {self.priya: 200})
        self.assertContains(self.as_(self.priya).get(reverse("workouts:program")), "Strength base")
        self.assertIsNone(training_services.current_trainer(self.priya, self.gym))

    def test_coming_back_does_not_bring_old_clients_back(self):
        self.as_(self.olga).post(self.url)
        again = GymRole.objects.create(user=self.tara, gym=self.gym, role=Role.TRAINER, status=Status.PENDING)
        self.as_(self.olga).post(reverse("gyms:approve_trainer", args=[again.pk]))
        self.assert_codes(reverse("training:clients"), {self.tara: 200})
        self.assert_codes(self.urls["trainer_session"], {self.tara: 404})


class DemoDataCommandTests(TestCase):
    """The walkthrough's demo data: refuses on a live setup, and builds every state it promises."""

    def test_refuses_with_debug_off(self):
        from django.core.management import CommandError, call_command

        with self.assertRaises(CommandError):
            call_command("demo_data", password="x" * 12, stdout=open(os.devnull, "w"))

    def test_builds_each_state(self):
        from django.core.management import call_command
        from django.test import override_settings

        with override_settings(DEBUG=True):
            call_command("demo_data", password="x" * 12, stdout=open(os.devnull, "w"))
        gym = Gym.objects.get(name="Demo Strength Club")
        status = dict(GymRole.objects.filter(gym=gym, role=Role.MEMBER).values_list("user__email", "status"))
        self.assertEqual(status["dev@demo.test"], Status.PENDING)
        self.assertEqual(status["esha@demo.test"], Status.ENDED)
        karan = gym.roles.get(user__email="karan@demo.test").user
        rows = workout_services.client_rows(karan, gym)
        self.assertEqual([r.user.email for r in rows], ["bina@demo.test", "meera@demo.test", "asha@demo.test"])  # never-logged first
        self.assertEqual([r.needs_check_in for r in rows], [False, True, False])  # Bina only just joined
        self.assertEqual(len(renewals_ahead(gym)["weeks"]), 8)
        asha = rows[2].user
        self.assertEqual(asha.workout_sessions.count(), 9)
        self.assertTrue(asha.workout_sessions.filter(comments__author=karan).exists())
        chirag_session = WorkoutSession.objects.get(user__email="chirag@demo.test")
        self.assertEqual(chirag_session.logged_by.email, "tanvi@demo.test")


# --- The internal pilot numbers page (PRD sections 1 and 9) ------------------------------------------


class PilotNumbersTests(SectionSevenTestCase):
    """
    The staff-only page with the S1-S4 measures. setUp from the section 7
    tests gives one gym with Priya and Rahul (members), Tara and Tom (trainers).
    The pilot here starts 13 days ago, so today is the last day of week 2.
    """

    def setUp(self):
        super().setUp()
        WorkoutSession.objects.all().delete()  # start from a clean count
        self.start = timezone.localdate() - datetime.timedelta(days=13)
        self.staff = make_user("dev@example.com", name="Developer", is_staff=True)

    def at(self, user, days_after_start, hour=7):
        """A session for `user`, at `hour` India time on a given pilot day."""
        when = timezone.make_aware(
            datetime.datetime.combine(self.start + datetime.timedelta(days=days_after_start), datetime.time(hour))
        )
        return WorkoutSession.objects.create(
            user=user, gym=self.gym, title="Workout", started_at=when, ended_at=when + datetime.timedelta(minutes=40)
        )

    def report(self):
        from core.services import pilot_report

        return pilot_report(self.gym, self.start, timezone.localdate())

    def test_only_staff_can_open_it(self):
        url = reverse("core:pilot")
        self.assert_codes(url, {None: 302, self.priya: 403, self.tara: 403, self.olga: 403, self.staff: 200})

    def test_weekly_counts_and_s1(self):
        for day in (8, 10):  # Priya: twice in week 2
            self.at(self.priya, day)
        self.at(self.rahul, 9)  # Rahul: once in week 2
        self.at(self.rahul, 2)  # and once in week 1
        report = self.report()
        lines = {m.user: m.per_week for m in report.members}
        self.assertEqual(lines[self.priya], [0, 2])
        self.assertEqual(lines[self.rahul], [1, 1])
        self.assertEqual((report.s1_count, report.s1_share, report.s1_met), (1, 0.5, True))
        self.assertEqual(report.still_logging, 2)
        self.assertTrue(report.s4_rethink)  # fewer than 3 still logging

    def test_early_morning_counts_on_the_india_day(self):
        # 5:30 a.m. in Kolkata is the previous evening in UTC. It must count
        # in week 2 (day 7), not week 1 (day 6).
        self.at(self.priya, 7, hour=5)
        self.assertEqual({m.user: m.per_week for m in self.report().members}[self.priya], [0, 1])

    def test_sessions_before_the_start_and_at_other_gyms_dont_count(self):
        self.at(self.priya, -1)
        other = WorkoutSession.objects.create(
            user=self.priya, gym=self.other_gym, title="Elsewhere",
            started_at=timezone.now() - datetime.timedelta(hours=3), ended_at=timezone.now() - datetime.timedelta(hours=2),
        )
        self.assertTrue(other.pk)
        self.assertEqual({m.user: m.total for m in self.report().members}[self.priya], 0)

    def test_member_who_left_during_the_pilot_still_counts(self):
        self.at(self.priya, 3)
        role = GymRole.objects.get(user=self.priya, gym=self.gym, role=Role.MEMBER)
        role.status, role.ended_at = Status.ENDED, timezone.now()
        role.save()
        self.assertIn(self.priya, [m.user for m in self.report().members])

    def test_pending_members_dont_count(self):
        pending = make_user("new@example.com", name="New Person")
        GymRole.objects.create(user=pending, gym=self.gym, role=Role.MEMBER, status=Status.PENDING)
        self.assertNotIn(pending, [m.user for m in self.report().members])

    def test_trainers_programs_and_on_behalf(self):
        session = self.at(self.priya, 5)
        session.logged_by = self.tara
        session.save()
        self.at(self.rahul, 5)  # logged by himself
        report = self.report()
        lines = {t.user: (t.programs, t.on_behalf) for t in report.trainers}
        self.assertEqual(lines[self.tara], (1, 1))  # Priya's program from setUp
        self.assertEqual(lines[self.tom], (0, 0))
        self.assertEqual(report.s2_count, 1)
        self.assertFalse(report.s2_met)

    def test_whatsapp_taps(self):
        from memberships.models import NudgeTap

        NudgeTap.objects.create(membership=self.membership, tapped_by=self.olga)
        self.assertEqual(self.report().taps, 1)

    def test_page_shows_counts_not_workout_contents(self):
        self.session = self.at(self.priya, 9)
        workout_services.save_comment(self.session, self.tara, "Secret note")
        page = self.as_(self.staff).get(reverse("core:pilot"), {"start": self.start.isoformat()})
        self.assertContains(page, "Priya Sharma")
        self.assertContains(page, "1 of 2")  # S2: Tara yes, Tom no
        for detail in ("Secret note", "Back squat", "63.5"):
            self.assertNotContains(page, detail)

    def test_a_bad_start_date_falls_back(self):
        page = self.as_(self.staff).get(reverse("core:pilot"), {"start": "not-a-date"})
        self.assertEqual(page.status_code, 200)


class SidebarNavTests(SectionSevenTestCase):
    """The laptop sidebar (core/context_processors.py): each role gets its own links."""

    def nav(self, user, url):
        self.client.force_login(user)
        response = self.client.get(url)
        return response.context["nav_sections"]

    def labels(self, sections):
        return {link["label"] for section in sections for link in section["links"]}

    def test_member_sees_only_their_own_links(self):
        labels = self.labels(self.nav(self.priya, reverse("core:home")))
        self.assertIn("History", labels)
        self.assertNotIn("Approvals", labels)
        self.assertNotIn("Clients", labels)

    def test_owner_sees_gym_links_with_pending_count(self):
        GymRole.objects.create(user=make_user("new@example.com"), gym=self.gym, role=Role.MEMBER, status=Status.PENDING)
        sections = self.nav(self.olga, reverse("core:home"))
        self.assertEqual(sections[0]["title"], "Iron Temple")
        approvals = next(l for l in sections[0]["links"] if l["label"] == "Approvals")
        self.assertEqual(approvals["badge"], 1)

    def test_workout_page_marks_history_as_current(self):
        sections = self.nav(self.priya, reverse("workouts:session", args=[self.session.pk]))
        current = [l["label"] for s in sections for l in s["links"] if l.get("current")]
        self.assertEqual(current, ["History"])

    def tabs(self, user):
        self.client.force_login(user)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, 'class="tabbar"')
        return [link["tab"] for link in response.context["nav_tabs"]]

    def test_phone_tabs_are_each_roles_most_used_pages(self):
        self.assertEqual(self.tabs(self.priya), ["Home", "Today", "Progress", "History"])
        self.assertEqual(self.tabs(self.tara), ["Home", "Clients", "Templates", "Exercises"])
        self.assertEqual(self.tabs(self.olga), ["Home", "Approvals", "Members", "Expiring"])

    def test_someone_with_two_roles_gets_tabs_from_both(self):
        GymRole.objects.create(user=self.olga, gym=self.gym, role=Role.MEMBER, status=Status.ACTIVE)
        self.assertEqual(self.tabs(self.olga), ["Home", "Approvals", "Today", "Members"])

    def test_menu_is_lit_on_pages_without_a_tab(self):
        self.client.force_login(self.priya)
        self.assertTrue(self.client.get(reverse("workouts:my_gym")).context["nav_in_menu"])
        self.assertFalse(self.client.get(reverse("workouts:progress")).context["nav_in_menu"])

    def test_the_motto_is_under_the_name(self):
        self.assertContains(self.client.get(reverse("accounts:login")), "Surpass Your Limits")
        self.client.force_login(self.priya)
        self.assertContains(self.client.get(reverse("core:home")), "Surpass Your Limits")

    def test_logged_out_pages_have_no_menu(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertNotContains(response, 'class="sidebar"')
        self.assertNotContains(response, 'class="tabbar"')

    def test_someone_with_no_gym_can_still_log_out(self):
        self.client.force_login(make_user("nobody@example.com"))
        response = self.client.get(reverse("core:home"))
        self.assertNotContains(response, 'class="tabbar"')
        self.assertContains(response, "Log out")
