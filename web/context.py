"""Template context for the shared layout: who is signed in and what the nav may show."""

from django.conf import settings

from accounts.models import Profile, Role


def layout(request):
    user = getattr(request, "user", None)
    profile = None
    if user is not None and user.is_authenticated:
        profile = Profile.objects.filter(user=user).first()
    return {
        "nav_profile": profile,
        "nav_is_staff": bool(profile and profile.role in {Role.CURATOR, Role.ADMINISTRATOR}),
        # Same rule as submissions.services.create: only researchers may start a submission.
        "nav_can_submit": bool(profile and profile.role == Role.RESEARCHER),
        "orcid_sandbox": "sandbox" in settings.ORCID_BASE_URL,
    }
