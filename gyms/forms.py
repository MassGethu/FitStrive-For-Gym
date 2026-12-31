from django import forms

from accounts.forms import SignupForm
from accounts.services import MINIMUM_AGE, age_on


class JoinSignupForm(SignupForm):
    """Signup through one of a gym's invite links: the normal signup plus the age rule."""

    def clean_date_of_birth(self):
        dob = super().clean_date_of_birth()
        if dob and age_on(dob) < MINIMUM_AGE:
            # See accounts/services.py for why under-18s sit out the pilot.
            raise forms.ValidationError(
                "People under 18 can't join during the pilot. Please talk to the front desk."
            )
        return dob
