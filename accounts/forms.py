import re

from django import forms
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm
from django.utils import timezone

from .models import User

# Digits with an optional leading +, 10 to 15 digits long (an Indian mobile is
# 10 digits; with +91 it is 12). Spaces and dashes are stripped first.
PHONE_RE = re.compile(r"^\+?\d{10,15}$")


def clean_phone_number(value: str) -> str:
    """Strip spaces, dashes and brackets, then check the shape. Shared by signup and profile."""
    phone = re.sub(r"[\s\-()]", "", value)
    if not PHONE_RE.match(phone):
        raise forms.ValidationError("Enter a valid phone number (10 digits, or with +91).")
    return phone


class SignupForm(BaseUserCreationForm):
    """
    PRD section 3, onboarding step 4: name, email, phone, date of birth,
    gender, password.

    BaseUserCreationForm supplies password1/password2, checks they match, runs
    the password validators from settings, and hashes the password on save.
    (We use the Base version because UserCreationForm adds a username check.)
    """

    class Meta:
        model = User
        fields = ("name", "email", "phone", "date_of_birth", "gender")
        widgets = {
            # type="date" gives phones their native date picker.
            "date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            # type="tel" opens the number pad on phones.
            "phone": forms.TextInput(attrs={"type": "tel"}),
            # Four big tap targets are quicker on a phone than a dropdown.
            "gender": forms.RadioSelect,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Blank is allowed in the model (see User), but not at member signup.
        for name in ("phone", "date_of_birth", "gender"):
            self.fields[name].required = True
        # Drop the "---------" empty choice; required radio/select needs a pick.
        self.fields["gender"].choices = User.Gender.choices

        # Mobile keyboard and autofill hints.
        self.fields["name"].widget.attrs.update(autocomplete="name", autofocus=True)
        self.fields["email"].widget.attrs.update(autocomplete="email", inputmode="email")
        self.fields["phone"].widget.attrs.update(autocomplete="tel", inputmode="tel")
        self.fields["date_of_birth"].widget.attrs.update(autocomplete="bday")
        self.fields["phone"].help_text = "Your WhatsApp number, e.g. 98765 43210."

        # The template reads this to show "Log in instead" links.
        self.email_taken = False

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data["email"])
        # PRD section 3 acceptance: "Registering a second time with the same
        # email shows a log-in option, not a duplicate account."
        if User.objects.filter(email__iexact=email).exists():
            self.email_taken = True
            raise forms.ValidationError(
                "An account with this email already exists.", code="email_taken"
            )
        return email

    def clean_phone(self):
        return clean_phone_number(self.cleaned_data["phone"])

    def clean_date_of_birth(self):
        dob = self.cleaned_data["date_of_birth"]
        if dob and dob >= timezone.localdate():
            raise forms.ValidationError("Date of birth must be in the past.")
        return dob


class EmailLoginForm(AuthenticationForm):
    """
    Django's login form, labelled and typed for email. Its `username` field
    already maps to User.USERNAME_FIELD (email); this only changes how it looks
    on a phone. The case-insensitive lookup is in UserManager.get_by_natural_key.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email"
        self.fields["username"].widget = forms.EmailInput(
            attrs={"autocomplete": "email", "inputmode": "email", "autofocus": True}
        )


class ProfileForm(forms.ModelForm):
    """
    PRD section 7: the member views and edits their own profile. Email is
    not here: it's the login, and changing it safely needs a confirmation
    email, which the pilot doesn't have. Listing fields explicitly means a
    posted is_staff or email is simply ignored.
    """

    class Meta:
        model = User
        fields = ("name", "phone", "date_of_birth", "gender")
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "phone": forms.TextInput(attrs={"type": "tel", "inputmode": "tel", "autocomplete": "tel"}),
            "gender": forms.RadioSelect,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Drop Django's "---------" radio; the choices already include "Prefer not to say".
        self.fields["gender"].choices = User.Gender.choices

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        return clean_phone_number(phone) if phone else ""

    def clean_date_of_birth(self):
        from .services import MINIMUM_AGE, age_on

        dob = self.cleaned_data["date_of_birth"]
        if dob and dob >= timezone.localdate():
            raise forms.ValidationError("Date of birth must be in the past.")
        # Same rule as signup (accounts/services.py): no under-18s in the pilot.
        # Without this, someone could fix a typo into an under-18 birth date.
        if dob and age_on(dob) < MINIMUM_AGE:
            raise forms.ValidationError(
                f"FitStrive is for people aged {MINIMUM_AGE} and over during the pilot. "
                "If this date is right, please speak to the gym."
            )
        return dob
