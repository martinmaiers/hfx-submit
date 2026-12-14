"""Account business logic. Views call these; they never touch ORCID tokens."""

from django.contrib.auth import get_user_model
from django.db import transaction

from integrations.orcid import OrcidIdentity

from .models import Profile


@transaction.atomic
def get_or_create_user(identity: OrcidIdentity):
    """Return (user, created) keyed on the ORCID iD only."""
    try:
        return Profile.objects.select_related("user").get(orcid=identity.orcid).user, False
    except Profile.DoesNotExist:
        pass
    user = get_user_model().objects.create_user(username=f"orcid:{identity.orcid}")
    user.set_unusable_password()
    user.save(update_fields=["password"])
    Profile.objects.create(user=user, orcid=identity.orcid, display_name=identity.name)
    return user, True


def complete_onboarding(profile: Profile, display_name: str, email: str) -> Profile:
    profile.display_name = display_name.strip()
    profile.email = email.strip()
    profile.onboarded = True
    profile.save(update_fields=["display_name", "email", "onboarded"])
    return profile
