"""
The person. PRD section 3: "An account belongs to a person. A gym only holds
roles and memberships linked to that person." So User has no gym field: gym
links (owner / trainer / member roles) live in gyms.GymRole, added later.
"""

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    """Creates users with email as the login instead of a username."""

    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email):
        # Django's version only lowercases the domain part. We lowercase the
        # whole address so "Ravi@Gmail.com" and "ravi@gmail.com" are one
        # account: members will type their email in different ways on phones.
        return (email or "").strip().lower()

    def get_by_natural_key(self, email):
        # Used by login (ModelBackend) and the admin. Case-insensitive, so a
        # capitalised email at login still finds the account.
        return self.get(email__iexact=self.normalize_email(email))

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)  # stores a hash, never the raw password
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        # Superusers are for you (the developer) to use Django admin, e.g. to
        # create the pilot gym and its owner. Gym owners are normal users.
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"]:
            raise ValueError("A superuser needs is_staff=True and is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """
    PRD section 8: User = email, password, name, phone, dob, gender.

    AbstractBaseUser gives password hashing and last_login; PermissionsMixin
    gives is_superuser, groups and permissions (used only by Django admin).
    We build on AbstractBaseUser rather than AbstractUser because AbstractUser
    has a username, first_name and last_name that we don't want.
    """

    class Gender(models.TextChoices):
        FEMALE = "female", "Female"
        MALE = "male", "Male"
        OTHER = "other", "Other"
        UNSPECIFIED = "unspecified", "Prefer not to say"

    email = models.EmailField("email", unique=True)
    name = models.CharField("full name", max_length=150)
    # phone, date_of_birth and gender may be blank in the database because
    # accounts made another way (superusers, and trainers invited by email
    # later) may not have them yet. The member signup form requires all three.
    phone = models.CharField("phone", max_length=20, blank=True)
    date_of_birth = models.DateField("date of birth", null=True, blank=True)
    gender = models.CharField("gender", max_length=20, choices=Gender.choices, blank=True)

    is_active = models.BooleanField(
        "active",
        default=True,
        help_text="Untick instead of deleting, so the person's workout history is kept.",
    )
    is_staff = models.BooleanField(
        "staff", default=False, help_text="Can log in to Django admin."
    )
    date_joined = models.DateTimeField("date joined", default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    # Asked for by `createsuperuser`, besides email and password.
    REQUIRED_FIELDS = ["name"]

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} <{self.email}>"

    def clean(self):
        # Runs during form validation (signup form, admin), *before* the unique
        # check, so a differently-capitalised duplicate is caught as a form
        # error rather than crashing on the database's unique constraint.
        super().clean()
        self.email = self.__class__.objects.normalize_email(self.email)

    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name.split(" ")[0] if self.name else self.email


class Consent(models.Model):
    """
    PRD section 6: the member taps "I agree" on the consent screen, "which is
    stored with a timestamp and a version number". A new row is added each
    time someone agrees, so there is a record of exactly which wording each
    person accepted and when. The wording for each version is in
    accounts/consent.py.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="consents")
    version = models.PositiveSmallIntegerField()
    accepted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-accepted_at"]

    def __str__(self):
        return f"{self.user.email} agreed to v{self.version} on {self.accepted_at:%Y-%m-%d}"
