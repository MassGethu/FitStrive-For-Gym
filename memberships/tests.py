"""
Tests for plans, memberships, renewals, payments, the expiring list with its
WhatsApp link, owner home counts and the member list (PRD O1-O6, O8, O9),
plus who may open these pages (PRD section 7).

Run with: python manage.py test memberships
"""

import datetime
from decimal import Decimal
from urllib.parse import unquote

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from gyms.models import Gym, GymRole
from gyms.tests import make_user

from . import services
from .models import Membership, MembershipPlan, NudgeTap, Payment, Status, status_for

Role, RoleStatus = GymRole.Role, GymRole.Status


def days(n):
    """A date n days from today (negative for the past)."""
    return timezone.localdate() + datetime.timedelta(days=n)


class OwnerTestCase(TestCase):
    """A gym with an owner and a monthly plan, and a second gym with its own owner."""

    def setUp(self):
        self.gym = Gym.objects.create(name="Iron Temple")
        self.owner = make_user("owner@example.com", name="Vikram Owner")
        GymRole.objects.create(user=self.owner, gym=self.gym, role=Role.OWNER, status=RoleStatus.ACTIVE)
        self.monthly = MembershipPlan.objects.create(
            gym=self.gym, name="Monthly", duration_days=30, price=Decimal("1500")
        )

        self.other_gym = Gym.objects.create(name="Other Gym")
        self.other_owner = make_user("other-owner@example.com", name="Other Owner")
        GymRole.objects.create(
            user=self.other_owner, gym=self.other_gym, role=Role.OWNER, status=RoleStatus.ACTIVE
        )
        self.client.force_login(self.owner)

    def member(self, email, name="Test Member", gym=None, phone="9876543210", status=RoleStatus.ACTIVE):
        user = make_user(email, name=name, phone=phone)
        GymRole.objects.create(user=user, gym=gym or self.gym, role=Role.MEMBER, status=status)
        return user

    def membership(self, user, start, end, gym=None, plan=None):
        plan = plan or self.monthly
        return Membership.objects.create(
            user=user, gym=gym or self.gym, plan=plan, start_date=start, end_date=end, price=plan.price
        )


# --- Status is calculated from dates (O2, AGENTS.md rule 3) ---------------------------------


class StatusTests(TestCase):
    today = datetime.date(2026, 12, 20)

    def test_boundaries(self):
        cases = [
            (8, Status.ACTIVE),
            (7, Status.EXPIRING),  # "7 days or fewer left"
            (0, Status.EXPIRING),  # the last day still counts as a membership day
            (-1, Status.EXPIRED),
        ]
        for left, expected in cases:
            with self.subTest(days_left=left):
                end = self.today + datetime.timedelta(days=left)
                self.assertEqual(status_for(end, self.today), expected)

    def test_end_date_from_plan_length(self):
        plan = MembershipPlan(duration_days=30)
        # 30 days starting 20 Dec covers 20 Dec to 18 Jan.
        self.assertEqual(plan.end_date_from(datetime.date(2026, 12, 20)), datetime.date(2027, 1, 18))


# --- Plans (O1) -----------------------------------------------------------------------------


class PlanTests(OwnerTestCase):
    def test_owner_adds_a_plan(self):
        response = self.client.post(
            reverse("memberships:plans"), {"name": "Quarterly", "duration_days": "90", "price": "4000"}
        )
        self.assertRedirects(response, reverse("memberships:plans"))
        plan = MembershipPlan.objects.get(name="Quarterly")
        self.assertEqual(plan.gym, self.gym)
        self.assertEqual(plan.price, Decimal("4000"))

    def test_plan_needs_a_positive_length(self):
        response = self.client.post(
            reverse("memberships:plans"), {"name": "Broken", "duration_days": "0", "price": "100"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MembershipPlan.objects.filter(name="Broken").exists())

    def test_editing_a_plan_leaves_existing_memberships_alone(self):
        priya = self.member("priya@example.com")
        existing = services.create_membership(priya, self.gym, self.monthly, days(0))
        self.client.post(
            reverse("memberships:plan_edit", args=[self.monthly.pk]),
            {"name": "Monthly", "duration_days": "31", "price": "1800"},
        )
        existing.refresh_from_db()
        self.assertEqual(existing.price, Decimal("1500"))
        self.assertEqual(existing.end_date, days(29))

    def test_archived_plan_cannot_be_picked_but_existing_memberships_keep_it(self):
        priya = self.member("priya@example.com")
        existing = services.create_membership(priya, self.gym, self.monthly, days(0))
        self.client.post(reverse("memberships:plan_archive", args=[self.monthly.pk]), {"archived": "1"})
        self.monthly.refresh_from_db()
        self.assertTrue(self.monthly.archived)

        response = self.client.post(
            reverse("memberships:membership_new", args=[priya.pk]),
            {"plan": self.monthly.pk, "start_date": days(30).isoformat()},
        )
        self.assertEqual(response.status_code, 200)  # refused, form shown again
        self.assertEqual(Membership.objects.filter(user=priya).count(), 1)
        existing.refresh_from_db()
        self.assertEqual(existing.plan, self.monthly)

        # And it can be restored.
        self.client.post(reverse("memberships:plan_archive", args=[self.monthly.pk]), {"archived": "0"})
        self.monthly.refresh_from_db()
        self.assertFalse(self.monthly.archived)

    def test_owner_cannot_touch_another_gyms_plan(self):
        theirs = MembershipPlan.objects.create(gym=self.other_gym, name="Theirs", duration_days=30, price=1)
        self.assertEqual(self.client.get(reverse("memberships:plan_edit", args=[theirs.pk])).status_code, 404)
        response = self.client.post(reverse("memberships:plan_archive", args=[theirs.pk]), {"archived": "1"})
        self.assertEqual(response.status_code, 404)
        theirs.refresh_from_db()
        self.assertFalse(theirs.archived)

    def test_plans_page_lists_only_this_gyms_plans(self):
        MembershipPlan.objects.create(gym=self.other_gym, name="Theirs", duration_days=30, price=1)
        response = self.client.get(reverse("memberships:plans"))
        self.assertContains(response, "Monthly")
        self.assertNotContains(response, "Theirs")


# --- Memberships and renewal (O2, O3) ---------------------------------------------------------


class MembershipTests(OwnerTestCase):
    def setUp(self):
        super().setUp()
        self.priya = self.member("priya@example.com", name="Priya Sharma")

    def test_first_membership_end_date_fills_in_from_the_plan(self):
        response = self.client.post(
            reverse("memberships:membership_new", args=[self.priya.pk]),
            {"plan": self.monthly.pk, "start_date": "2026-12-20", "end_date": ""},
        )
        membership = Membership.objects.get(user=self.priya)
        self.assertRedirects(response, reverse("memberships:membership", args=[membership.pk]))
        self.assertEqual(membership.end_date, datetime.date(2027, 1, 18))
        self.assertEqual(membership.price, Decimal("1500"))

    def test_owner_can_set_the_end_date(self):
        self.client.post(
            reverse("memberships:membership_new", args=[self.priya.pk]),
            {"plan": self.monthly.pk, "start_date": "2026-12-20", "end_date": "2027-01-31"},
        )
        self.assertEqual(Membership.objects.get(user=self.priya).end_date, datetime.date(2027, 1, 31))

    def test_end_date_can_be_edited_later(self):
        m = self.membership(self.priya, days(0), days(29))
        self.client.post(
            reverse("memberships:membership", args=[m.pk]),
            {"form": "dates", "dates-start_date": days(0).isoformat(), "dates-end_date": days(40).isoformat()},
        )
        m.refresh_from_db()
        self.assertEqual(m.end_date, days(40))

    def test_end_before_start_is_refused(self):
        m = self.membership(self.priya, days(0), days(29))
        response = self.client.post(
            reverse("memberships:membership", args=[m.pk]),
            {"form": "dates", "dates-start_date": days(0).isoformat(), "dates-end_date": days(-1).isoformat()},
        )
        self.assertContains(response, "can&#x27;t be before the start date")
        m.refresh_from_db()
        self.assertEqual(m.end_date, days(29))

    def test_renewal_starts_the_day_after_the_current_one_ends(self):
        current = self.membership(self.priya, days(-25), days(4))
        self.assertEqual(services.renewal_start(self.priya, self.gym), days(5))
        page = self.client.get(reverse("memberships:membership_new", args=[self.priya.pk]))
        self.assertContains(page, f'value="{days(5).isoformat()}"')

        self.client.post(
            reverse("memberships:membership_new", args=[self.priya.pk]),
            {"plan": self.monthly.pk, "start_date": days(5).isoformat()},
        )
        # O3: the old membership stays in their history.
        self.assertEqual(Membership.objects.filter(user=self.priya).count(), 2)
        self.assertTrue(Membership.objects.filter(pk=current.pk).exists())
        self.assertEqual(services.current_membership(self.priya, self.gym).start_date, days(5))

    def test_renewal_after_expiry_starts_today(self):
        self.membership(self.priya, days(-40), days(-10))
        self.assertEqual(services.renewal_start(self.priya, self.gym), days(0))

    def test_renewing_makes_the_member_active_again(self):
        self.membership(self.priya, days(-25), days(4))
        self.membership(self.priya, days(5), days(34))
        row = services.member_rows(self.gym)[0]
        self.assertEqual(row.status, Status.ACTIVE)

    def test_owner_cannot_open_another_gyms_member_or_membership(self):
        ravi = self.member("ravi@example.com", gym=self.other_gym)
        plan = MembershipPlan.objects.create(gym=self.other_gym, name="Theirs", duration_days=30, price=1)
        theirs = self.membership(ravi, days(0), days(29), gym=self.other_gym, plan=plan)
        for url in (
            reverse("memberships:member", args=[ravi.pk]),
            reverse("memberships:membership_new", args=[ravi.pk]),
            reverse("memberships:membership", args=[theirs.pk]),
        ):
            with self.subTest(url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_pending_or_former_member_has_no_member_page(self):
        pending = self.member("pending@example.com", status=RoleStatus.PENDING)
        former = self.member("former@example.com", status=RoleStatus.ENDED)
        for person in (pending, former):
            with self.subTest(person.email):
                url = reverse("memberships:member", args=[person.pk])
                self.assertEqual(self.client.get(url).status_code, 404)


# --- Payments (O4) ------------------------------------------------------------------------------


class PaymentTests(OwnerTestCase):
    def setUp(self):
        super().setUp()
        self.priya = self.member("priya@example.com", name="Priya Sharma")
        self.m = self.membership(self.priya, days(0), days(29))
        self.url = reverse("memberships:membership", args=[self.m.pk])

    def pay(self, amount, mode="upi", note=""):
        return self.client.post(
            self.url,
            {
                "form": "payment",
                "payment-amount": amount,
                "payment-paid_on": days(0).isoformat(),
                "payment-mode": mode,
                "payment-note": note,
            },
        )

    def test_record_payment_and_see_paid_against_price(self):
        response = self.pay("1000", note="first half")
        self.assertRedirects(response, self.url)
        payment = Payment.objects.get(membership=self.m)
        self.assertEqual((payment.amount, payment.mode, payment.note), (Decimal("1000"), "upi", "first half"))

        page = self.client.get(self.url)
        self.assertContains(page, "₹1,000")  # paid
        self.assertContains(page, "₹500")  # still due
        self.assertEqual(services.balance(self.m), Decimal("500"))

    def test_payment_form_suggests_what_is_due(self):
        self.pay("1000")
        page = self.client.get(self.url)
        self.assertContains(page, 'value="500.00"')

    def test_member_page_shows_paid_of_price(self):
        self.pay("1500", mode="cash")
        page = self.client.get(reverse("memberships:member", args=[self.priya.pk]))
        self.assertContains(page, "₹1,500 <span class=\"muted\">of ₹1,500</span>", html=False)

    def test_amount_must_be_positive(self):
        response = self.pay("0")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Payment.objects.exists())

    def test_mode_must_be_one_of_the_four(self):
        response = self.pay("100", mode="bitcoin")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Payment.objects.exists())


# --- Expiring list and the WhatsApp link (O6) ------------------------------------------------


class ExpiringTests(OwnerTestCase):
    def test_list_has_expiring_then_recently_expired(self):
        soon = self.member("soon@example.com", name="Soon Member")
        self.membership(soon, days(-25), days(3))
        today = self.member("today@example.com", name="Today Member")
        self.membership(today, days(-29), days(0))
        lapsed = self.member("lapsed@example.com", name="Lapsed Member")
        self.membership(lapsed, days(-60), days(-30))
        fine = self.member("fine@example.com", name="Fine Member")
        self.membership(fine, days(0), days(8))
        long_gone = self.member("gone@example.com", name="Long Gone")
        self.membership(long_gone, days(-90), days(-31))

        names = [row.user.name for row in services.expiring_list(self.gym)]
        self.assertEqual(names, ["Today Member", "Soon Member", "Lapsed Member"])

        page = self.client.get(reverse("memberships:expiring"))
        self.assertContains(page, "Soon Member")
        self.assertNotContains(page, "Fine Member")
        self.assertNotContains(page, "Long Gone")

    def test_member_who_already_renewed_is_not_on_the_list(self):
        renewed = self.member("renewed@example.com", name="Renewed Member")
        self.membership(renewed, days(-25), days(3))
        self.membership(renewed, days(4), days(33))
        self.assertEqual(services.expiring_list(self.gym), [])

    def test_member_who_left_or_another_gyms_member_is_not_on_the_list(self):
        former = self.member("former@example.com", status=RoleStatus.ENDED)
        self.membership(former, days(-25), days(3))
        plan = MembershipPlan.objects.create(gym=self.other_gym, name="Theirs", duration_days=30, price=1)
        theirs = self.member("theirs@example.com", gym=self.other_gym)
        self.membership(theirs, days(-25), days(3), gym=self.other_gym, plan=plan)
        self.assertEqual(services.expiring_list(self.gym), [])

    def test_whatsapp_button_counts_the_tap_and_opens_wa_me(self):
        priya = self.member("priya@example.com", name="Priya Sharma", phone="98765 43210")
        m = self.membership(priya, days(-25), days(3))
        response = self.client.post(reverse("memberships:nudge", args=[m.pk]))
        self.assertEqual(response.status_code, 302)
        location = unquote(response["Location"])
        # A plain 10-digit number gets India's 91 code; wa.me wants digits only.
        self.assertTrue(location.startswith("https://wa.me/919876543210?text="))
        self.assertIn("Hi Priya, your Iron Temple membership ends on", location)
        tap = NudgeTap.objects.get()
        self.assertEqual((tap.membership, tap.tapped_by), (m, self.owner))

    def test_message_for_an_expired_membership_says_ended(self):
        priya = self.member("priya@example.com", name="Priya Sharma", phone="+447700900123")
        m = self.membership(priya, days(-40), days(-5))
        url = unquote(services.whatsapp_url(m))
        self.assertTrue(url.startswith("https://wa.me/447700900123?"))
        self.assertIn("membership ended on", url)

    def test_whatsapp_needs_post(self):
        priya = self.member("priya@example.com")
        m = self.membership(priya, days(-25), days(3))
        self.assertEqual(self.client.get(reverse("memberships:nudge", args=[m.pk])).status_code, 405)
        self.assertFalse(NudgeTap.objects.exists())

    def test_cannot_nudge_another_gyms_member_or_a_former_member(self):
        plan = MembershipPlan.objects.create(gym=self.other_gym, name="Theirs", duration_days=30, price=1)
        theirs = self.member("theirs@example.com", gym=self.other_gym)
        their_m = self.membership(theirs, days(-25), days(3), gym=self.other_gym, plan=plan)
        former = self.member("former@example.com", status=RoleStatus.ENDED)
        former_m = self.membership(former, days(-25), days(3))
        for m in (their_m, former_m):
            with self.subTest(m.user.email):
                response = self.client.post(reverse("memberships:nudge", args=[m.pk]))
                self.assertEqual(response.status_code, 404)
        self.assertFalse(NudgeTap.objects.exists())

    def test_whatsapp_number_formats(self):
        self.assertEqual(services.whatsapp_number("9876543210"), "919876543210")
        self.assertEqual(services.whatsapp_number("+91 98765-43210"), "919876543210")
        self.assertEqual(services.whatsapp_number(""), "")


# --- Owner home counts and the member list (O8, O9) -------------------------------------------


class CountsAndMemberListTests(OwnerTestCase):
    def setUp(self):
        super().setUp()
        self.asha = self.member("asha@example.com", name="Asha Rao", phone="9000000001")
        self.membership(self.asha, days(0), days(29))
        self.bina = self.member("bina@example.com", name="Bina Das", phone="9000000002")
        self.membership(self.bina, days(-25), days(2))
        self.chetan = self.member("chetan@example.com", name="Chetan Iyer", phone="9111111111")
        self.membership(self.chetan, days(-60), days(-30))
        self.dev = self.member("dev@example.com", name="Dev New")  # approved before plans existed
        self.member("pending@example.com", name="Pending Person", status=RoleStatus.PENDING)
        # Another gym's member never counts here.
        self.member("theirs@example.com", name="Their Member", gym=self.other_gym)

    def test_counts(self):
        self.assertEqual(
            services.counts(self.gym),
            {"active": 1, "expiring": 1, "expired": 1, "no_membership": 1, "pending": 1},
        )

    def test_owner_home_shows_counts_that_open_their_lists(self):
        page = self.client.get(reverse("core:home"))
        # The count is the big number on the "Waiting for approval" tile.
        self.assertContains(page, '<span class="tile__num">1</span>', html=True)
        self.assertContains(page, "Waiting for approval")
        self.assertContains(page, f'{reverse("memberships:members")}?status=active')
        self.assertContains(page, reverse("memberships:expiring"))

    def test_status_filter(self):
        page = self.client.get(reverse("memberships:members"), {"status": "expired"})
        self.assertContains(page, "Chetan Iyer")
        self.assertNotContains(page, "Asha Rao")

    def test_list_shows_only_this_gyms_active_members(self):
        page = self.client.get(reverse("memberships:members"))
        for name in ("Asha Rao", "Bina Das", "Chetan Iyer", "Dev New"):
            self.assertContains(page, name)
        self.assertNotContains(page, "Pending Person")
        self.assertNotContains(page, "Their Member")

    def test_search_by_name_or_phone(self):
        by_name = self.client.get(reverse("memberships:members"), {"q": "asha"})
        self.assertContains(by_name, "Asha Rao")
        self.assertNotContains(by_name, "Bina Das")

        by_phone = self.client.get(reverse("memberships:members"), {"q": "91111"})
        self.assertContains(by_phone, "Chetan Iyer")
        self.assertNotContains(by_phone, "Asha Rao")


class RenewalsAheadTests(OwnerTestCase):
    def ending(self, *days_from_now):
        """One member per number, whose membership ends that many days from now."""
        for n in days_from_now:
            self.count = getattr(self, "count", 0) + 1
            user = self.member(f"m{self.count}@example.com", name=f"Member {self.count}")
            self.membership(user, days(-5), days(n))
        return user

    def sizes(self):
        return [len(w["rows"]) for w in services.renewals_ahead(self.gym)["weeks"]]

    def test_each_week_and_its_edges(self):
        self.ending(-1, 0, 7, 8, 14, 15, 21, 22, 50, 56, 57)
        self.assertEqual(self.sizes(), [2, 2, 2, 1, 0, 0, 0, 2])  # -1 is over, 57 is too far ahead

    def test_first_bar_matches_the_expiring_tile(self):
        self.ending(0, 3, 7, 8, 20, 30, 40, 50)
        self.assertEqual(self.sizes()[0], services.counts(self.gym)["expiring"])

    def test_someone_who_renewed_counts_at_their_new_end_date(self):
        person = self.ending(10, 11, 12, 20, 30, 40, 50, 2)
        self.membership(person, days(3), days(33))
        self.assertEqual(self.sizes(), [0, 3, 1, 0, 2, 1, 0, 1])

    def test_opens_on_the_busiest_week(self):
        self.ending(1, 16, 17, 18, 30, 31, 40, 50)
        chosen = [w["chosen"] for w in services.renewals_ahead(self.gym)["weeks"]]
        self.assertEqual(chosen.index(True), 2)
        self.assertEqual(sum(chosen), 1)

    def test_dates_in_words(self):
        today = datetime.date(2026, 12, 28)
        for n in range(8):
            user = self.member(f"d{n}@example.com")
            self.membership(user, today, today + datetime.timedelta(days=n))
        weeks = services.renewals_ahead(self.gym, today=today)["weeks"]
        self.assertEqual(weeks[0]["when"], "in the next 7 days")
        self.assertEqual(weeks[1]["when"], "5 to 11 Jan")
        self.assertEqual(weeks[4]["when"], "26 Jan to 1 Feb")

    def test_a_new_gym_gets_names_instead_of_bars(self):
        self.ending(26, 28, 84)
        page = self.client.get(reverse("core:home"))
        self.assertContains(page, "Next to renew")
        self.assertContains(page, "Member 3")
        self.assertNotContains(page, "Renewals ahead")

    def test_nothing_shown_with_nothing_to_renew(self):
        self.ending(-3)
        page = self.client.get(reverse("core:home"))
        self.assertNotContains(page, "Next to renew")
        self.assertNotContains(page, "Renewals ahead")

    def test_whatsapp_only_for_the_next_7_days(self):
        self.ending(2, 10, 11, 12, 13, 14, 20, 30)
        page = self.client.get(reverse("core:home"))
        self.assertContains(page, "8 memberships end in the next 8 weeks")
        self.assertContains(page, "WhatsApp Member 1")
        self.assertNotContains(page, "WhatsApp Member 2")
        self.assertContains(page, "1 more")  # five end in the second week: four, and one behind a tap

    def test_only_this_gyms_current_members(self):
        self.ending(1, 2, 3, 4, 5, 6, 7)
        gone = self.member("gone@example.com", status=RoleStatus.ENDED)
        self.membership(gone, days(-5), days(9))
        theirs = self.member("theirs@example.com", gym=self.other_gym)
        self.membership(theirs, days(-5), days(9), gym=self.other_gym)
        self.assertEqual(services.renewals_ahead(self.gym)["total"], 7)


# --- Who may open these pages (PRD section 7) ---------------------------------------------------


class OwnerOnlyTests(OwnerTestCase):
    def test_members_and_trainers_are_refused_everywhere(self):
        priya = self.member("priya@example.com")
        m = self.membership(priya, days(-25), days(3))
        trainer = make_user("trainer@example.com")
        GymRole.objects.create(user=trainer, gym=self.gym, role=Role.TRAINER, status=RoleStatus.ACTIVE)
        urls = [
            reverse("memberships:plans"),
            reverse("memberships:plan_edit", args=[self.monthly.pk]),
            reverse("memberships:members"),
            reverse("memberships:member", args=[priya.pk]),
            reverse("memberships:membership_new", args=[priya.pk]),
            reverse("memberships:membership", args=[m.pk]),
            reverse("memberships:expiring"),
        ]
        for person in (priya, trainer):
            self.client.force_login(person)
            for url in urls:
                with self.subTest(person=person.email, url=url):
                    self.assertEqual(self.client.get(url).status_code, 403)
            response = self.client.post(reverse("memberships:nudge", args=[m.pk]))
            self.assertEqual(response.status_code, 403)
        self.assertFalse(NudgeTap.objects.exists())

    def test_logged_out_goes_to_login(self):
        self.client.logout()
        response = self.client.get(reverse("memberships:members"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('memberships:members')}")


class RupeeFormatTests(TestCase):
    def test_indian_grouping_and_whole_rupees(self):
        from core.templatetags.money import inr

        self.assertEqual(inr(Decimal("0")), "₹0")
        self.assertEqual(inr(Decimal("1500.00")), "₹1,500")
        self.assertEqual(inr(Decimal("150000")), "₹1,50,000")
        self.assertEqual(inr(Decimal("12345678.5")), "₹1,23,45,678.50")
        self.assertEqual(inr(None), "₹0")  # no payments yet
