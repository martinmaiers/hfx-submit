from django import forms

from .models import Profile


class OnboardingForm(forms.ModelForm):
    display_name = forms.CharField(max_length=200)
    email = forms.EmailField()

    class Meta:
        model = Profile
        fields = ["display_name", "email"]
