"""
Tests for signup, login, logout and password reset (PRD section 3).

Signup only happens through a gym's invite link, so the signup tests open one.
The join steps after signup (consent, pending list) are tested in gyms/tests.py.

Run with: python manage.py test accounts
"""

import datetime
import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from gyms.models import Gym, GymRole

User = get_user_model()

PASSWORD = "squat-rack-42"


def signup_data(**overrides):
    """A complete, valid signup form. Override one field to test a failure."""
    data = {
        "name": "Priya Sharma",
        "email": "Priya@Example.com",
        "phone": "98765 43210",
        "date_of_birth": "1995-04-12",
        "gender": "female",
        "password1": PASSWORD,
        "password2": PASSWORD,
    }
    data.update(overrides)
    return data


class UserManagerTests(TestCase):
    def test_create_user_lowercases_email_and_hashes_password(self):
        user = User.objects.create_user(email=" Ravi@Gmail.COM ", password=PASSWORD, name="Ravi")
        self.assertEqual(user.email, "ravi@gmail.com")
        self.assertNotEqual(user.password, PASSWORD)  # stored as a hash
        self.assertTrue(user.check_password(PASSWORD))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_create_superuser(self):
        admin = User.objects.create_superuser(email="dev@example.com", password=PASSWORD, name="Dev")
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)

    def test_email_is_required(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(email="", password=PASSWORD, name="No Email")


class SignupTests(TestCase):
    def setUp(self):
        self.gym = Gym.objects.create(name="Iron Temple")
        self.url = reverse("gyms:join", kwargs={"code": self.gym.invite_code})
        self.consent_url = reverse("gyms:join_consent", kwargs={"code": self.gym.invite_code})

    def test_page_shows_all_prd_fields(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        for field in ("name", "email", "phone", "date_of_birth", "gender", "password1", "password2"):
            self.assertContains(response, f'name="{field}"')

    def test_valid_signup_creates_account_and_logs_in(self):
        response = self.client.post(self.url, signup_data())

        # Next step is the consent screen (gyms/tests.py covers it).
        self.assertRedirects(response, self.consent_url)
        user = User.objects.get()
        self.assertEqual(user.email, "priya@example.com")
        self.assertEqual(user.name, "Priya Sharma")
        self.assertEqual(user.phone, "9876543210")  # spaces stripped
        self.assertEqual(user.date_of_birth, datetime.date(1995, 4, 12))
        self.assertEqual(user.gender, User.Gender.FEMALE)
        self.assertTrue(user.check_password(PASSWORD))
        # The new person is logged in straight away.
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_same_email_again_offers_login_not_a_second_account(self):
        # PRD section 3 acceptance: "Registering a second time with the same
        # email shows a log-in option, not a duplicate account."
        User.objects.create_user(email="priya@example.com", password=PASSWORD, name="Priya")

        # Different capitalisation must still count as the same email.
        response = self.client.post(self.url, signup_data(email="PRIYA@example.com"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.count(), 1)
        self.assertContains(response, "already have an account")
        # "Log in instead" comes back to this invite link after login.
        self.assertContains(response, f'{reverse("accounts:login")}?next={self.url}')
        self.assertContains(response, reverse("accounts:password_reset"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_phone_dob_and_gender_are_required(self):
        for field in ("name", "phone", "date_of_birth", "gender"):
            with self.subTest(field=field):
                response = self.client.post(self.url, signup_data(**{field: ""}))
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["form"].errors)
        self.assertEqual(User.objects.count(), 0)

    def test_passwords_must_match(self):
        response = self.client.post(self.url, signup_data(password2="something-else-99"))
        self.assertIn("password2", response.context["form"].errors)
        self.assertEqual(User.objects.count(), 0)

    def test_weak_password_is_rejected(self):
        response = self.client.post(self.url, signup_data(password1="12345678", password2="12345678"))
        self.assertIn("password2", response.context["form"].errors)
        self.assertEqual(User.objects.count(), 0)

    def test_invalid_phone_is_rejected(self):
        response = self.client.post(self.url, signup_data(phone="12345"))
        self.assertIn("phone", response.context["form"].errors)

    def test_date_of_birth_in_the_future_is_rejected(self):
        response = self.client.post(self.url, signup_data(date_of_birth="2099-01-01"))
        self.assertIn("date_of_birth", response.context["form"].errors)

    def test_logged_in_person_skips_signup(self):
        user = User.objects.create_user(email="a@example.com", password=PASSWORD, name="A")
        self.client.force_login(user)
        self.assertRedirects(self.client.get(self.url), self.consent_url)

    def test_plain_signup_page_is_gone(self):
        # Accounts are only made through a gym's invite link.
        self.assertEqual(self.client.get("/accounts/signup/").status_code, 404)


class LoginTests(TestCase):
    url = reverse("accounts:login")

    def setUp(self):
        self.user = User.objects.create_user(
            email="arjun@example.com", password=PASSWORD, name="Arjun Mehta"
        )

    def login(self, email, password=PASSWORD, **extra):
        return self.client.post(self.url, {"username": email, "password": password, **extra})

    def test_page_asks_for_email(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'type="email"')
        self.assertContains(response, "Email")

    def test_correct_email_and_password_logs_in(self):
        response = self.login("arjun@example.com")
        self.assertRedirects(response, reverse("core:home"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_email_is_case_insensitive(self):
        response = self.login("  Arjun@EXAMPLE.com")
        self.assertRedirects(response, reverse("core:home"))

    def test_wrong_password_does_not_log_in(self):
        response = self.login("arjun@example.com", password="wrong-password")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(response.context["form"].non_field_errors())

    def test_unknown_email_does_not_log_in(self):
        response = self.login("nobody@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_deactivated_account_cannot_log_in(self):
        self.user.is_active = False
        self.user.save()
        self.login("arjun@example.com")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_returns_to_the_page_asked_for(self):
        page = reverse("accounts:profile")
        self.assertRedirects(self.client.get(page), f"{self.url}?next={page}")
        response = self.login("arjun@example.com", next=page)
        self.assertRedirects(response, page)

    def test_home_shows_the_logged_in_person(self):
        gym = Gym.objects.create(name="Iron Temple")
        GymRole.objects.create(user=self.user, gym=gym, role="member", status="active")
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("core:home")), "Welcome, Arjun")


class LogoutTests(TestCase):
    def test_logout_by_post_logs_out(self):
        user = User.objects.create_user(email="a@example.com", password=PASSWORD, name="A")
        self.client.force_login(user)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_by_get_is_refused(self):
        # A link (GET) must not log anyone out; only the button (POST) does.
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)


class PasswordResetTests(TestCase):
    def test_full_reset_flow(self):
        user = User.objects.create_user(email="meera@example.com", password=PASSWORD, name="Meera")

        response = self.client.post(reverse("accounts:password_reset"), {"email": "Meera@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["meera@example.com"])

        link = re.search(r"https?://[^/]+(/accounts/reset/\S+/)", mail.outbox[0].body).group(1)
        # Django swaps the token in the URL for one kept in the session, then redirects.
        response = self.client.get(link, follow=True)
        self.assertContains(response, "Set a new password")
        form_url = response.redirect_chain[-1][0]

        new_password = "deadlift-day-77"
        response = self.client.post(
            form_url, {"new_password1": new_password, "new_password2": new_password}
        )
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        user.refresh_from_db()
        self.assertTrue(user.check_password(new_password))

    def test_unknown_email_sends_nothing_but_looks_the_same(self):
        response = self.client.post(reverse("accounts:password_reset"), {"email": "nobody@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)
