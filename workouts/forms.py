"""Forms for editing a logged session (M5) and the trainer's comment (T7)."""

from django import forms

from .models import SessionComment, SetLog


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
