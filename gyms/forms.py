from django import forms

from accounts.forms import SignupForm
from accounts.services import MINIMUM_AGE, age_on


class JoinSignupForm(SignupForm):
    """Signup through a gym's invite link: the normal signup plus the age rule."""

    def clean_date_of_birth(self):
        dob = super().clean_date_of_birth()
        if dob and age_on(dob) < MINIMUM_AGE:
            # See accounts/services.py for why under-18s sit out the pilot.
            raise forms.ValidationError(
                "Members under 18 can't join during the pilot. Please talk to the front desk."
            )
        return dob


class TrainerInviteForm(forms.Form):
    name = forms.CharField(label="Trainer's name", max_length=150)
    email = forms.EmailField(label="Trainer's email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].widget.attrs.update(autocomplete="off")
        self.fields["email"].widget.attrs.update(autocomplete="off", inputmode="email")

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()
