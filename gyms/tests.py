"""
Tests for joining through the invite link, consent, approvals, the invite
link controls and the trainer link (PRD section 3 and O5), plus who may open
the owner pages (PRD section 7: access follows an active relationship).

Run with: python manage.py test gyms
"""

import datetime

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from accounts import consent
from accounts.models import Consent
from accounts.services import age_on

from memberships.models import Membership, MembershipPlan

from . import services
from .models import Gym, GymRole, new_invite_code

User = get_user_model()
PASSWORD = "squat-rack-42"
Role, Status = GymRole.Role, GymRole.Status


def make_user(email, name="Test Person", dob=datetime.date(1995, 4, 12), **extra):
    return User.objects.create_user(
        email=email, password=PASSWORD, name=name, date_of_birth=dob, **extra
    )


def years_ago(years, days=0):
    today = timezone.localdate()
    try:
        then = today.replace(year=today.year - years)
    except ValueError:  # today is 29 Feb and that year had none
        then = today.replace(year=today.year - years, day=28) + datetime.timedelta(days=1)
    return then - datetime.timedelta(days=days)


class GymTestCase(TestCase):
    """A gym with an active owner, and a second gym with its own owner."""

    def setUp(self):
        self.gym = Gym.objects.create(name="Iron Temple")
        self.owner = make_user("owner@example.com", name="Vikram Owner")
        GymRole.objects.create(user=self.owner, gym=self.gym, role=Role.OWNER, status=Status.ACTIVE)

        self.other_gym = Gym.objects.create(name="Other Gym")
        self.other_owner = make_user("other-owner@example.com", name="Other Owner")
        GymRole.objects.create(
            user=self.other_owner, gym=self.other_gym, role=Role.OWNER, status=Status.ACTIVE
        )

    def join_url(self, gym=None):
        return reverse("gyms:join", kwargs={"code": (gym or self.gym).invite_code})

    def consent_url(self, gym=None):
        return reverse("gyms:join_consent", kwargs={"code": (gym or self.gym).invite_code})

    def pending(self, user, gym=None):
        return GymRole.objects.create(
            user=user, gym=gym or self.gym, role=Role.MEMBER, status=Status.PENDING
        )


# --- Joining ----------------------------------------------------------------------------


class JoinTests(GymTestCase):
    signup = {
        "name": "Priya Sharma",
        "email": "priya@example.com",
        "phone": "9876543210",
        "date_of_birth": "1995-04-12",
        "gender": "female",
        "password1": PASSWORD,
        "password2": PASSWORD,
    }

    def test_full_join_flow_ends_on_waiting_screen(self):
        # Step 1: sign up from the link.
        page = self.client.get(self.join_url())
        self.assertContains(page, "Join Iron Temple")
        response = self.client.post(self.join_url(), self.signup)
        self.assertRedirects(response, self.consent_url())
        priya = User.objects.get(email="priya@example.com")
        # Signed up, but not on the pending list until they agree.
        self.assertFalse(GymRole.objects.filter(user=priya).exists())

        # Step 2: the consent screen says who sees what; "I agree" joins.
        page = self.client.get(self.consent_url())
        self.assertContains(page, "Who sees what")
        self.assertContains(page, "I agree")
        response = self.client.post(self.consent_url())
        self.assertRedirects(response, reverse("core:home"))

        role = GymRole.objects.get(user=priya)
        self.assertEqual((role.gym, role.role, role.status), (self.gym, Role.MEMBER, Status.PENDING))
        stored = Consent.objects.get(user=priya)
        self.assertEqual(stored.version, consent.CURRENT_VERSION)
        self.assertIsNotNone(stored.accepted_at)

        # PRD section 3: a pending member sees only the waiting screen.
        home = self.client.get(reverse("core:home"))
        self.assertTemplateUsed(home, "core/waiting.html")
        self.assertContains(home, "Waiting for approval")

    def test_agreeing_twice_does_not_add_a_second_request(self):
        priya = make_user("priya@example.com")
        self.client.force_login(priya)
        self.client.post(self.consent_url())
        self.client.post(self.consent_url())
        self.assertEqual(GymRole.objects.filter(user=priya).count(), 1)

    def test_pending_person_reopening_the_link_goes_home(self):
        priya = make_user("priya@example.com")
        self.pending(priya)
        self.client.force_login(priya)
        self.assertRedirects(self.client.get(self.join_url()), reverse("core:home"))
        self.assertRedirects(self.client.get(self.consent_url()), reverse("core:home"))

    def test_existing_account_joins_without_signing_up_again(self):
        # Someone who already has an account logs in from the link and is
        # taken to the consent step, not a second signup.
        make_user("priya@example.com")
        response = self.client.post(
            f"{reverse('accounts:login')}?next={self.join_url()}",
            {"username": "priya@example.com", "password": PASSWORD, "next": self.join_url()},
            follow=True,
        )
        self.assertEqual(response.redirect_chain[-1][0], self.consent_url())

    def test_consent_needs_login(self):
        response = self.client.get(self.consent_url())
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.consent_url()}")

    def test_wrong_code_shows_link_not_active(self):
        response = self.client.get(reverse("gyms:join", kwargs={"code": "not-a-real-code"}))
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "isn't active", status_code=404)

    def test_member_who_left_can_ask_again(self):
        priya = make_user("priya@example.com")
        GymRole.objects.create(user=priya, gym=self.gym, role=Role.MEMBER, status=Status.ENDED)
        self.client.force_login(priya)
        self.client.post(self.consent_url())
        self.assertTrue(
            GymRole.objects.filter(user=priya, gym=self.gym, status=Status.PENDING).exists()
        )


class UnderEighteenTests(GymTestCase):
    """PRD section 2: under-18s sit out the pilot (see accounts/services.py)."""

    def test_signup_under_18_is_refused(self):
        data = dict(JoinTests.signup, date_of_birth=years_ago(18, days=-1).isoformat())  # 18 tomorrow
        response = self.client.post(self.join_url(), data)
        self.assertEqual(response.status_code, 200)
        self.assertIn("date_of_birth", response.context["form"].errors)
        self.assertFalse(User.objects.filter(email="priya@example.com").exists())

    def test_signup_on_18th_birthday_is_allowed(self):
        data = dict(JoinTests.signup, date_of_birth=years_ago(18).isoformat())
        self.assertRedirects(self.client.post(self.join_url(), data), self.consent_url())

    def test_existing_under_18_account_cannot_join(self):
        teen = make_user("teen@example.com", dob=years_ago(16))
        self.client.force_login(teen)
        response = self.client.post(self.consent_url())
        self.assertContains(response, "under 18")
        self.assertFalse(GymRole.objects.filter(user=teen).exists())
        self.assertFalse(Consent.objects.filter(user=teen).exists())

    def test_age_on(self):
        self.assertEqual(age_on(datetime.date(2000, 6, 15), datetime.date(2018, 6, 14)), 17)
        self.assertEqual(age_on(datetime.date(2000, 6, 15), datetime.date(2018, 6, 15)), 18)


# --- Approvals (O5) -----------------------------------------------------------------------


class ApprovalTests(GymTestCase):
    def setUp(self):
        super().setUp()
        self.priya = make_user("priya@example.com", name="Priya Sharma")
        self.request = self.pending(self.priya)
        self.client.force_login(self.owner)

    def test_owner_sees_pending_requests_with_details(self):
        response = self.client.get(reverse("gyms:approvals"))
        self.assertContains(response, "Priya Sharma")
        self.assertContains(response, "priya@example.com")

    def test_owner_does_not_see_another_gyms_requests(self):
        make_user("ravi@example.com", name="Ravi Elsewhere")
        self.pending(User.objects.get(email="ravi@example.com"), gym=self.other_gym)
        response = self.client.get(reverse("gyms:approvals"))
        self.assertNotContains(response, "Ravi Elsewhere")

    def test_approve_makes_them_an_active_member_with_a_membership(self):
        # O5: approve attaches a plan and dates. The end date fills in from
        # the plan when left empty (O2).
        plan = MembershipPlan.objects.create(gym=self.gym, name="Monthly", duration_days=30, price=1500)
        response = self.client.post(
            reverse("gyms:approve", args=[self.request.pk]),
            {"plan": plan.pk, "start_date": "2026-12-20", "end_date": ""},
        )
        membership = Membership.objects.get(user=self.priya, gym=self.gym)
        self.assertRedirects(response, reverse("memberships:membership", args=[membership.pk]))
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, Status.ACTIVE)
        self.assertIsNotNone(self.request.started_at)
        self.assertEqual(membership.end_date, datetime.date(2027, 1, 18))
        self.assertEqual(membership.price, 1500)

        # Their home now shows the member screen, not the waiting screen.
        self.client.force_login(self.priya)
        home = self.client.get(reverse("core:home"))
        self.assertTemplateUsed(home, "core/home.html")
        self.assertContains(home, "Member at Iron Temple")

    def test_approve_without_a_plan_changes_nothing(self):
        MembershipPlan.objects.create(gym=self.gym, name="Monthly", duration_days=30, price=1500)
        response = self.client.post(
            reverse("gyms:approve", args=[self.request.pk]), {"start_date": "2026-12-20"}
        )
        self.assertEqual(response.status_code, 200)  # the form again, with an error
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, Status.PENDING)
        self.assertFalse(Membership.objects.exists())

    def test_approve_page_points_to_plans_when_there_are_none(self):
        response = self.client.get(reverse("gyms:approve", args=[self.request.pk]))
        self.assertContains(response, reverse("memberships:plans"))

    def test_approve_refuses_archived_and_other_gyms_plans(self):
        archived = MembershipPlan.objects.create(
            gym=self.gym, name="Old", duration_days=30, price=1000, archived=True
        )
        theirs = MembershipPlan.objects.create(gym=self.other_gym, name="Theirs", duration_days=30, price=1)
        for plan in (archived, theirs):
            with self.subTest(plan.name):
                response = self.client.post(
                    reverse("gyms:approve", args=[self.request.pk]),
                    {"plan": plan.pk, "start_date": "2026-12-20"},
                )
                self.assertEqual(response.status_code, 200)
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, Status.PENDING)

    def test_reject_removes_only_the_link_to_the_gym(self):
        Consent.objects.create(user=self.priya, version=1)
        self.client.post(reverse("gyms:reject", args=[self.request.pk]))
        self.assertFalse(GymRole.objects.filter(pk=self.request.pk).exists())
        # PRD section 3: "The person's account stays."
        self.assertTrue(User.objects.filter(pk=self.priya.pk).exists())
        self.assertTrue(Consent.objects.filter(user=self.priya).exists())

    def test_owner_cannot_approve_another_gyms_request(self):
        ravi = make_user("ravi@example.com")
        elsewhere = self.pending(ravi, gym=self.other_gym)
        for name in ("gyms:approve", "gyms:reject"):
            with self.subTest(name):
                response = self.client.post(reverse(name, args=[elsewhere.pk]))
                self.assertEqual(response.status_code, 404)
        elsewhere.refresh_from_db()
        self.assertEqual(elsewhere.status, Status.PENDING)


class OwnerPageAccessTests(GymTestCase):
    """Only an active owner opens owner pages (PRD section 7)."""

    owner_pages = ("gyms:approvals", "gyms:invite", "gyms:trainers")

    def assert_refused(self, user):
        self.client.force_login(user)
        for name in self.owner_pages:
            with self.subTest(user=user.email, page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_logged_out_goes_to_login(self):
        for name in self.owner_pages:
            response = self.client.get(reverse(name))
            self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse(name)}")

    def test_pending_member_is_refused(self):
        priya = make_user("priya@example.com")
        self.pending(priya)
        self.assert_refused(priya)

    def test_active_member_and_trainer_are_refused(self):
        member = make_user("member@example.com")
        GymRole.objects.create(user=member, gym=self.gym, role=Role.MEMBER, status=Status.ACTIVE)
        trainer = make_user("trainer@example.com")
        GymRole.objects.create(user=trainer, gym=self.gym, role=Role.TRAINER, status=Status.ACTIVE)
        self.assert_refused(member)
        self.assert_refused(trainer)

    def test_owner_whose_role_ended_is_refused(self):
        role = GymRole.objects.get(user=self.owner, role=Role.OWNER)
        role.status = Status.ENDED
        role.save()
        role.refresh_from_db()
        self.assertIsNotNone(role.ended_at)
        self.assert_refused(self.owner)

    def test_owner_pages_act_on_the_owners_own_gym(self):
        self.client.force_login(self.other_owner)
        response = self.client.get(reverse("gyms:invite"))
        self.assertContains(response, self.other_gym.invite_code)
        self.assertNotContains(response, self.gym.invite_code)


# --- Invite link -----------------------------------------------------------------------------


class InviteLinkTests(GymTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.owner)

    def test_page_shows_link_and_whatsapp_share(self):
        response = self.client.get(reverse("gyms:invite"))
        self.assertContains(response, self.join_url())
        self.assertContains(response, "https://wa.me/?text=")

    def test_link_is_https_behind_a_tunnel_or_host_proxy(self):
        # Cloudflare tunnel / Render send X-Forwarded-Proto: https.
        response = self.client.get(reverse("gyms:invite"), headers={"x-forwarded-proto": "https"})
        # (The test client adds ":80" to its fake host; real proxies don't.)
        self.assertRegex(response.content.decode(), rf'value="https://testserver(:80)?{self.join_url()}"')

    def test_switch_off_and_on(self):
        self.client.post(reverse("gyms:invite_toggle"), {"enabled": "0"})
        self.gym.refresh_from_db()
        self.assertFalse(self.gym.invite_enabled)
        self.client.logout()
        self.assertEqual(self.client.get(self.join_url()).status_code, 404)

        self.client.force_login(self.owner)
        self.client.post(reverse("gyms:invite_toggle"), {"enabled": "1"})
        self.client.logout()
        self.assertEqual(self.client.get(self.join_url()).status_code, 200)

    def test_regenerate_kills_old_link_and_keeps_pending(self):
        old_url = self.join_url()
        waiting = self.pending(make_user("priya@example.com"))

        self.client.post(reverse("gyms:invite_regenerate"))
        self.gym.refresh_from_db()
        self.client.logout()
        self.assertEqual(self.client.get(old_url).status_code, 404)
        self.assertEqual(self.client.get(self.join_url()).status_code, 200)
        self.assertTrue(GymRole.objects.filter(pk=waiting.pk, status=Status.PENDING).exists())

    def test_controls_need_post(self):
        self.assertEqual(self.client.get(reverse("gyms:invite_toggle")).status_code, 405)
        self.assertEqual(self.client.get(reverse("gyms:invite_regenerate")).status_code, 405)


# --- The trainer link ------------------------------------------------------------------------


class TrainerLinkTestCase(GymTestCase):
    def trainer_url(self, name="gyms:trainer_join", gym=None):
        return reverse(name, kwargs={"code": (gym or self.gym).trainer_invite_code})

    def ask(self, user, gym=None):
        return GymRole.objects.create(user=user, gym=gym or self.gym, role=Role.TRAINER, status=Status.PENDING)


class TrainerJoinTests(TrainerLinkTestCase):
    def test_sign_up_waits_until_the_owner_approves(self):
        self.assertContains(self.client.get(self.trainer_url()), "Join Iron Temple as a trainer")
        response = self.client.post(self.trainer_url(), JoinTests.signup)
        consent_url = self.trainer_url("gyms:trainer_join_consent")
        self.assertRedirects(response, consent_url)
        self.assertTemplateUsed(self.client.get(consent_url), "accounts/consent/v3_trainer.html")
        self.assertRedirects(self.client.post(consent_url), reverse("core:home"))

        priya = User.objects.get(email="priya@example.com")
        role = GymRole.objects.get(user=priya)
        self.assertEqual((role.role, role.status), (Role.TRAINER, Status.PENDING))
        self.assertEqual(Consent.objects.get(user=priya).version, consent.TRAINER_VERSION)
        # Pending: the waiting screen, and no trainer page.
        self.assertContains(self.client.get(reverse("core:home")), "as a trainer")
        self.assertEqual(self.client.get(reverse("training:clients")).status_code, 403)

        self.client.force_login(self.owner)
        response = self.client.post(reverse("gyms:approve_trainer", args=[role.pk]))
        self.assertRedirects(response, reverse("gyms:approvals"))
        role.refresh_from_db()
        self.assertEqual(role.status, Status.ACTIVE)
        self.assertIsNotNone(role.started_at)
        self.client.force_login(priya)
        self.assertContains(self.client.get(reverse("core:home")), "Training at Iron Temple")
        self.assertEqual(self.client.get(reverse("training:clients")).status_code, 200)

    def test_each_code_only_opens_its_own_page(self):
        for name, code in (
            ("gyms:join", self.gym.trainer_invite_code),
            ("gyms:trainer_join", self.gym.invite_code),
        ):
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name, kwargs={"code": code})).status_code, 404)

    def test_existing_member_can_ask_and_stays_a_member(self):
        priya = make_user("priya@example.com")
        GymRole.objects.create(user=priya, gym=self.gym, role=Role.MEMBER, status=Status.ACTIVE)
        self.client.force_login(priya)
        self.assertRedirects(self.client.get(self.trainer_url()), self.trainer_url("gyms:trainer_join_consent"))
        # Their home isn't the waiting screen, so a message says what happened.
        response = self.client.post(self.trainer_url("gyms:trainer_join_consent"), follow=True)
        self.assertContains(response, "asked to be a trainer at Iron Temple")
        self.assertContains(response, "Member at Iron Temple")
        self.client.post(self.trainer_url("gyms:trainer_join_consent"))  # a double tap adds nothing
        self.assertEqual(GymRole.objects.filter(user=priya, role=Role.TRAINER, status=Status.PENDING).count(), 1)
        self.assertEqual(self.client.get(reverse("training:clients")).status_code, 403)

    def test_under_18_is_refused(self):
        teen = make_user("teen@example.com", dob=years_ago(16))
        self.client.force_login(teen)
        self.assertContains(self.client.post(self.trainer_url("gyms:trainer_join_consent")), "under 18")
        self.assertFalse(GymRole.objects.filter(user=teen).exists())


class TrainerApprovalTests(TrainerLinkTestCase):
    def setUp(self):
        super().setUp()
        self.karan = make_user("karan@example.com", name="Karan Trainer")
        self.request = self.ask(self.karan)
        self.client.force_login(self.owner)

    def test_requests_are_under_their_own_heading_and_counted(self):
        page = self.client.get(reverse("gyms:approvals"))
        self.assertContains(page, "Asking to be a trainer")
        self.assertNotContains(page, "Asking to be a member")
        self.pending(make_user("priya@example.com"))
        self.assertContains(self.client.get(reverse("gyms:approvals")), "Asking to be a member")
        self.assertContains(self.client.get(reverse("core:home")), '<span class="tile__num">2</span>', html=True)

    def test_a_request_cannot_be_approved_as_the_other_role(self):
        member = self.pending(make_user("priya@example.com"))
        for name, role in (("gyms:approve_trainer", member), ("gyms:approve", self.request)):
            with self.subTest(name):
                self.assertEqual(self.client.post(reverse(name, args=[role.pk])).status_code, 404)
                role.refresh_from_db()
                self.assertEqual(role.status, Status.PENDING)

    def test_reject_keeps_the_account(self):
        self.client.post(reverse("gyms:reject", args=[self.request.pk]))
        self.assertFalse(GymRole.objects.filter(user=self.karan).exists())
        self.assertTrue(User.objects.filter(pk=self.karan.pk).exists())

    def test_only_this_gyms_owner_can_approve(self):
        url = reverse("gyms:approve_trainer", args=[self.request.pk])
        for user, code in ((self.other_owner, 404), (self.karan, 403)):
            self.client.force_login(user)
            self.assertEqual(self.client.post(url).status_code, code)
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, Status.PENDING)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url).status_code, 405)


class TrainersPageTests(TrainerLinkTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.owner)

    def test_page_shows_the_trainer_link_and_only_this_gyms_trainers(self):
        for name, gym in (("Karan Trainer", self.gym), ("Elsewhere Trainer", self.other_gym)):
            user = make_user(f"{name[:5].lower()}@example.com", name=name)
            GymRole.objects.create(user=user, gym=gym, role=Role.TRAINER, status=Status.ACTIVE)
        page = self.client.get(reverse("gyms:trainers"))
        self.assertContains(page, self.trainer_url())
        self.assertNotContains(page, self.gym.invite_code)
        self.assertContains(page, "Karan Trainer")
        self.assertNotContains(page, "Elsewhere Trainer")

    def test_controls_change_only_the_trainer_link(self):
        old_url, member_code = self.trainer_url(), self.gym.invite_code
        response = self.client.post(reverse("gyms:trainer_invite_toggle"), {"enabled": "0"})
        self.assertRedirects(response, reverse("gyms:trainers"))
        self.gym.refresh_from_db()
        self.assertEqual((self.gym.trainer_invite_enabled, self.gym.invite_enabled), (False, True))
        self.client.logout()
        self.assertEqual(self.client.get(old_url).status_code, 404)

        self.client.force_login(self.owner)
        self.client.post(reverse("gyms:trainer_invite_toggle"), {"enabled": "1"})
        self.client.post(reverse("gyms:trainer_invite_regenerate"))
        self.gym.refresh_from_db()
        self.assertEqual(self.gym.invite_code, member_code)
        self.client.logout()
        self.assertEqual(self.client.get(old_url).status_code, 404)
        self.assertEqual(self.client.get(self.trainer_url()).status_code, 200)


class TrainerLinkMigrationTests(TransactionTestCase):
    """Gyms that exist before the update each get a working code of their own."""

    def test_existing_gyms_get_different_codes(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        executor.migrate([("gyms", "0001_initial")])
        OldGym = executor.loader.project_state([("gyms", "0001_initial")]).apps.get_model("gyms", "Gym")
        for n in range(3):
            OldGym.objects.create(name=f"Gym {n}", invite_code=new_invite_code())
        MigrationExecutor(connection).migrate(latest)
        gyms = list(Gym.objects.all())
        self.assertEqual(len({g.trainer_invite_code for g in gyms}), 3)
        for gym in gyms:
            self.assertEqual(services.find_open_invite(gym.trainer_invite_code, Role.TRAINER), gym)


# --- Home routing --------------------------------------------------------------------------


class HomeTests(GymTestCase):
    def test_person_with_no_gym_is_told_to_use_the_link(self):
        self.client.force_login(make_user("nobody@example.com"))
        self.assertTemplateUsed(self.client.get(reverse("core:home")), "core/no_gym.html")

    def test_owner_home_shows_pending_count(self):
        self.pending(make_user("priya@example.com"))
        self.client.force_login(self.owner)
        response = self.client.get(reverse("core:home"))
        # The count is the big number on the "Waiting for approval" tile.
        self.assertContains(response, '<span class="tile__num">1</span>', html=True)
        self.assertContains(response, "Waiting for approval")
        self.assertContains(response, reverse("gyms:approvals"))

    def test_owner_who_also_trains_sees_both_sections(self):
        GymRole.objects.create(user=self.owner, gym=self.gym, role=Role.MEMBER, status=Status.ACTIVE)
        self.client.force_login(self.owner)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, reverse("gyms:approvals"))
        self.assertContains(response, "Member at Iron Temple")
