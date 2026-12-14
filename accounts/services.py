"""Account business logic. Views call these; they never touch ORCID tokens."""

import logging

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction

from integrations.orcid import OrcidIdentity
from submissions.states import Actor, ActorType

from .models import Profile, Role

logger = logging.getLogger(__name__)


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


def actor_for_user(user, *, human_session: bool) -> Actor:
    """Map a signed-in account to an Actor from its stored role.

    `human_session` must be True only for an interactive browser session. Researchers are the
    only role that can authorize, and only with a human session.
    """
    role = Profile.objects.get(user=user).role
    actor_type = {
        Role.RESEARCHER: ActorType.RESEARCHER,
        Role.CURATOR: ActorType.CURATOR,
        Role.ADMINISTRATOR: ActorType.ADMINISTRATOR,
    }[role]
    return Actor(actor_type, str(user.pk), human_session=human_session)


def actor_for_agent(owner, agent_id: str) -> Actor:
    """An agent token acts for exactly one researcher account and is never a human session."""
    if Profile.objects.get(user=owner).role != Role.RESEARCHER:
        raise PermissionDenied("agents may only act for researcher accounts")
    return Actor(ActorType.AGENT, agent_id, on_behalf_of=str(owner.pk))


@transaction.atomic
def set_role(by: Actor, target: Profile, role: str) -> Profile:
    """Only an administrator assigns roles. An administrator cannot demote the last one."""
    if by.type != ActorType.ADMINISTRATOR:
        raise PermissionDenied("only an administrator may assign roles")
    if role not in Role.values:
        raise ValueError(f"unknown role: {role}")
    target = Profile.objects.select_for_update().get(pk=target.pk)
    if target.role == Role.ADMINISTRATOR and role != Role.ADMINISTRATOR:
        others = Profile.objects.filter(role=Role.ADMINISTRATOR).exclude(pk=target.pk)
        if not others.exists():
            raise PermissionDenied("cannot remove the last administrator")
    target.role = role
    target.save(update_fields=["role"])
    # shortcut: role changes are logged, not audited in AuditEvent (it is per-submission).
    logger.info("role changed: profile=%s role=%s by=%s", target.pk, role, by.id)
    return target
