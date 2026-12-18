from django import forms

from .models import Exercise, Template

weight_input = forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"})
count_input = forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"})


class TemplateForm(forms.ModelForm):
    class Meta:
        model = Template
        fields = ("name",)
        help_texts = {"name": "For example “Beginner 3-day split”."}


class DayForm(forms.Form):
    name = forms.CharField(max_length=60, help_text="For example “Day A · Push”.")


class TargetForm(forms.Form):
    """Target sets × reps × weight for one exercise (T2, T4). Weight is optional."""

    target_sets = forms.IntegerField(label="Sets", min_value=1, max_value=20, initial=3, widget=count_input)
    target_reps = forms.IntegerField(label="Reps", min_value=1, max_value=100, initial=10, widget=count_input)
    target_weight_kg = forms.DecimalField(
        label="Kg",
        required=False,
        min_value=0,
        max_digits=6,
        decimal_places=2,
        widget=weight_input,
    )


class ExerciseForm(forms.ModelForm):
    """A custom exercise only this gym sees (T1)."""

    # Shown only after a clash with a seeded name: ticking it means "add anyway".
    confirm_duplicate = forms.BooleanField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Exercise
        fields = ("name", "muscle_group", "equipment", "video_url")
        labels = {"muscle_group": "Muscle group", "video_url": "YouTube link (optional)"}

    def __init__(self, *args, gym, **kwargs):
        super().__init__(*args, **kwargs)
        self.gym = gym
        self.fields["muscle_group"].choices = Exercise.Muscle.choices
        self.fields["equipment"].choices = Exercise.Equipment.choices

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Exercise.objects.filter(gym=self.gym, name__iexact=name).exists():
            raise forms.ValidationError("Your gym already has an exercise with this name.")
        return name


class AssignForm(forms.Form):
    template = forms.ModelChoiceField(queryset=Template.objects.none(), empty_label=None, label="Template")

    def __init__(self, *args, templates, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["template"].queryset = templates


class TrainerPickForm(forms.Form):
    """O5 / O7: pick a member's trainer, or none."""

    trainer = forms.ModelChoiceField(
        queryset=None, required=False, empty_label="No trainer", label="Trainer (optional)"
    )

    def __init__(self, *args, trainers, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trainer"].queryset = trainers
        # Names only: the default label adds the email, which is cut off on a phone.
        self.fields["trainer"].label_from_instance = lambda user: user.name
