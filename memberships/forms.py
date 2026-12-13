from django import forms
from django.utils import timezone

from core.templatetags.money import inr

from .models import Membership, MembershipPlan, Payment

date_input = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
# inputmode opens the number pad on phones; type="number" would also allow "e".
money_input = forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"})


class PlanForm(forms.ModelForm):
    """O1: name, duration in days, price in ₹."""

    class Meta:
        model = MembershipPlan
        fields = ("name", "duration_days", "price")
        labels = {"duration_days": "Length in days", "price": "Price (₹)"}
        help_texts = {
            "name": "For example “Monthly” or “3 months”.",
            "duration_days": "30 for a month, 90 for three months.",
        }
        widgets = {
            "duration_days": forms.TextInput(attrs={"inputmode": "numeric"}),
            "price": money_input,
        }


class MembershipForm(forms.Form):
    """
    A new membership: used when approving a member (O5), adding a first
    membership, and renewing (O3). The gym's open plans are passed in, so an
    archived plan or another gym's plan can't be picked.
    """

    plan = forms.ModelChoiceField(queryset=MembershipPlan.objects.none(), empty_label=None)
    start_date = forms.DateField(label="Starts on", widget=date_input)
    end_date = forms.DateField(
        label="Ends on",
        widget=date_input,
        required=False,
        help_text="Leave empty to use the plan's length. The member can train until the end of this day.",
    )

    def __init__(self, *args, plans, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["plan"].queryset = plans
        # Shown in the dropdown: "Monthly · 30 days · ₹1,500"
        self.fields["plan"].label_from_instance = (
            lambda p: f"{p.name} · {p.duration_days} days · {inr(p.price)}"
        )
        self.fields["start_date"].initial = timezone.localdate()

    def clean(self):
        data = super().clean()
        start, end = data.get("start_date"), data.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "The end date can't be before the start date.")
        return data


class MembershipDatesForm(forms.ModelForm):
    """O2: the end date can be edited (and the start, for a typo)."""

    class Meta:
        model = Membership
        fields = ("start_date", "end_date")
        labels = {"start_date": "Starts on", "end_date": "Ends on"}
        widgets = {"start_date": date_input, "end_date": date_input}

    def clean(self):
        data = super().clean()
        start, end = data.get("start_date"), data.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "The end date can't be before the start date.")
        return data


class PaymentForm(forms.ModelForm):
    """O4: amount, date, mode and an optional note."""

    class Meta:
        model = Payment
        fields = ("amount", "paid_on", "mode", "note")
        labels = {"amount": "Amount (₹)", "paid_on": "Paid on", "note": "Note (optional)"}
        widgets = {
            "amount": money_input,
            "paid_on": date_input,
            # Four big tap targets are quicker at the desk than a dropdown.
            "mode": forms.RadioSelect,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["mode"].choices = Payment.Mode.choices  # no "-------" choice
        self.fields["paid_on"].initial = timezone.localdate()
