import datetime

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from engine.ftp import METHODS as FTP_METHODS
from engine.load import MODELS as LOAD_MODELS

from .models import FTPHistory, User


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=False)

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class ProfileForm(forms.ModelForm):
    weight_kg = forms.DecimalField(
        max_digits=5,
        decimal_places=1,
        required=False,
        widget=forms.NumberInput(attrs={"class": "form-control", "placeholder": "e.g. 70.5"}),
        help_text="Body weight in kg — used to compute W/kg. "
        "Changes are recorded in your weight history automatically.",
    )

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "max_hr", "resting_hr")
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "max_hr": forms.NumberInput(attrs={"class": "form-control", "placeholder": "e.g. 185"}),
            "resting_hr": forms.NumberInput(
                attrs={"class": "form-control", "placeholder": "e.g. 55"}
            ),
        }
        help_texts = {
            "max_hr": "Maximum heart rate in bpm.",
            "resting_hr": "Resting heart rate in bpm — used for HR-based training load.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Pre-fill weight from history
        if self.instance and self.instance.pk:
            self.initial["weight_kg"] = self.instance.weight_kg


class ModelSettingsForm(forms.ModelForm):
    """Which engine models and parameters this rider's numbers use."""

    load_model = forms.ChoiceField(
        required=False,
        label="Training load",
        widget=forms.Select(attrs={"class": "form-select"}),
        help_text="How each ride's load (TSS) is scored. Changing this re-scores all your rides. "
        "With one model chosen, rides it cannot score get no load.",
    )
    ftp_method = forms.ChoiceField(
        required=False,
        label="FTP estimate",
        widget=forms.Select(attrs={"class": "form-select"}),
        help_text="How the suggested FTP on activity pages and the power profile is worked out.",
    )

    class Meta:
        model = User
        fields = ("load_model", "ftp_method", "ctl_days", "atl_days")
        labels = {
            "ctl_days": "Fitness time constant (days)",
            "atl_days": "Fatigue time constant (days)",
        }
        widgets = {
            "ctl_days": forms.NumberInput(attrs={"class": "form-control", "min": 21, "max": 60}),
            "atl_days": forms.NumberInput(attrs={"class": "form-control", "min": 3, "max": 14}),
        }
        help_texts = {
            "ctl_days": "21 to 60. Standard is 42. Longer makes fitness slower to rise and fall.",
            "atl_days": "3 to 14. Standard is 7. Shorter makes fatigue clear faster.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Choices come from the engine, so a new model or method appears here by itself.
        self.fields["load_model"].choices = [
            ("", "Power if the ride has it, else heart rate (default)")
        ] + [(m.name, f"{m.description} only") for m in LOAD_MODELS]
        self.fields["ftp_method"].choices = [("", "Lowest of all methods (default)")] + [
            (m.name, m.description) for m in FTP_METHODS
        ]


class FTPEntryForm(forms.ModelForm):
    """Form for adding / editing a single FTP history entry."""

    class Meta:
        model = FTPHistory
        fields = ("ftp", "effective_date", "source", "notes")
        widgets = {
            "ftp": forms.NumberInput(attrs={"class": "form-control", "placeholder": "e.g. 250"}),
            "effective_date": forms.DateInput(
                attrs={"class": "form-control", "type": "date"},
            ),
            "source": forms.Select(attrs={"class": "form-control"}),
            "notes": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Optional notes"},
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.initial.get("effective_date") and not self.instance.pk:
            self.initial["effective_date"] = datetime.date.today()


class ProgressionScoresForm(forms.Form):
    """
    Lets the user manually set their per-zone progression scores (1.0–10.0).
    """

    ZONE_LABELS = [
        ("recovery", "Recovery"),
        ("endurance", "Endurance"),
        ("tempo", "Tempo"),
        ("sweet_spot", "Sweet Spot"),
        ("threshold", "Threshold"),
        ("vo2max", "VO2 Max"),
        ("anaerobic", "Anaerobic"),
    ]

    def __init__(self, *args, scores_instance=None, **kwargs):
        super().__init__(*args, **kwargs)
        for key, label in self.ZONE_LABELS:
            current = getattr(scores_instance, f"{key}_score", 5.0) if scores_instance else 5.0
            self.fields[f"{key}_score"] = forms.FloatField(
                label=label,
                min_value=1.0,
                max_value=10.0,
                initial=current,
                widget=forms.NumberInput(
                    attrs={
                        "class": "form-control form-control-sm",
                        "step": "0.1",
                        "min": "1.0",
                        "max": "10.0",
                    }
                ),
                help_text="1.0 = beginner, 5.0 = intermediate, 10.0 = world-class",
            )
