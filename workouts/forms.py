"""Forms for editing a logged session (M5), the trainer's comment (T7), the FitScore settings (M13) and the leaderboard name (M14)."""

from django import forms

from .models import BodyWeight, LeaderboardEntry, ScoreProfile, SessionComment, SetLog


class SetEditForm(forms.ModelForm):
    """One set's reps and kg. The model's validators keep them in range."""

    class Meta:
        model = SetLog
        fields = ["reps", "weight_kg"]
        labels = {"reps": "Reps", "weight_kg": "Kg"}
        widgets = {
            "reps": forms.NumberInput(attrs={"class": "num", "inputmode": "numeric", "min": 0, "max": 1000}),
            "weight_kg": forms.NumberInput(
                attrs={"class": "num", "inputmode": "decimal", "step": "0.25", "min": 0, "max": 1000, "placeholder": "—"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Show 40 and 42.5, not 40.00 and 42.50, which don't fit the narrow field.
        weight = self.initial.get("weight_kg")
        if weight is not None:
            self.initial["weight_kg"] = f"{weight.normalize():f}"


class CommentForm(forms.Form):
    """Empty text removes the comment."""

    text = forms.CharField(
        label="Your comment",
        required=False,
        max_length=SessionComment.MAX_LENGTH,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": SessionComment.MAX_LENGTH}),
        help_text=f"Up to {SessionComment.MAX_LENGTH} characters. They see it on this session.",
    )


class ScoreForm(forms.Form):
    """What the FitScore needs besides the workouts."""

    kg = forms.DecimalField(
        label="Your weight today (kg)",
        required=False,
        max_digits=4,
        decimal_places=1,
        validators=BodyWeight._meta.get_field("kg").validators,
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
        help_text="Lifts are compared with people of your size, so this makes your score exact. Only you see it.",
    )
    days_per_week = forms.TypedChoiceField(
        label="Days a week you plan to train",
        coerce=int,
        choices=[(n, str(n)) for n in range(ScoreProfile.MIN_DAYS, ScoreProfile.MAX_DAYS + 1)],
        widget=forms.RadioSelect,
        help_text="Pick what you can keep up. Doing 2 of 2 scores the same as 4 of 4.",
    )
    view = forms.ChoiceField(label="Show it as", choices=ScoreProfile.View.choices, widget=forms.RadioSelect)


class LeaderboardForm(forms.Form):
    """The name to show. It doesn't have to be the person's real one."""

    name = forms.CharField(
        label="Name on the leaderboard",
        max_length=LeaderboardEntry._meta.get_field("name").max_length,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
        help_text="Your first name or a nickname.",
    )

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())
