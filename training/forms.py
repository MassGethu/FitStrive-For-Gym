from django import forms

from . import services
from .models import Exercise, Program, Template

weight_input = forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"})
count_input = forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"})


class TemplateForm(forms.ModelForm):
    class Meta:
        model = Template
        fields = ("name",)
        help_texts = {"name": "For example “Beginner 3-day split”."}


class PlanNameForm(forms.ModelForm):
    """Rename a plan the member made (M10)."""

    class Meta:
        model = Program
        fields = ("name",)


class NewPlanForm(forms.Form):
    """
    M10: tap the days you want; each becomes a day of the new plan. "Other"
    is a day the member names. After clean(), `days` holds every day's name.
    """

    days = forms.MultipleChoiceField(
        choices=[(name, name) for name in services.DAY_TYPES], required=False
    )
    other = forms.BooleanField(required=False)
    other_name = forms.CharField(
        max_length=60,
        required=False,
        label="Name your day",
        widget=forms.TextInput(attrs={"placeholder": "For example Yoga or Boxing", "autocomplete": "off"}),
    )

    def clean(self):
        data = super().clean()
        # In the order they're shown, whatever order the browser sends.
        days = [name for name in services.DAY_TYPES if name in data.get("days", [])]
        if data.get("other") and "other_name" not in self.errors:
            name = " ".join(data["other_name"].split())
            if not name:
                self.add_error("other_name", "Type a name for this day.")
            elif name.lower() not in (d.lower() for d in days):  # "push" typed with Push ticked is one day
                days.append(name)
        if not days and not self.errors:
            self.add_error("days", "Tap at least one day.")
        data["days"] = days
        return data


class MissingExerciseForm(forms.Form):
    """
    M11: "Can't find it? Add it". Part of the picker's form, so exercises
    already ticked are added in the same tap. An empty name means "not used".
    """

    name = forms.CharField(max_length=80, required=False, label="Exercise name")
    muscle_group = forms.ChoiceField(choices=Exercise.Muscle.choices, required=False, label="Muscle group")
    equipment = forms.ChoiceField(choices=Exercise.Equipment.choices, required=False)
    # Offered only after a clash with an exercise that's already in the list.
    add_anyway = forms.BooleanField(required=False, label="Mine is different, add it anyway")

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean(self):
        data = super().clean()
        if data.get("name"):
            for field in ("muscle_group", "equipment"):
                if not data.get(field) and field not in self.errors:
                    self.add_error(field, "Pick one.")
        return data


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
