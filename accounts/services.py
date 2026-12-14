"""Account business logic. Views call these; they never touch ORCID tokens."""

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction

from integrations.orcid import OrcidIdentity
from submissions.states import Actor, ActorType

from .audit import AccountAuditEvent
from .models import Profile, Role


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


ELEVATED_ROLES = frozenset({Role.CURATOR, Role.ADMINISTRATOR})


@transaction.atomic
def set_role(by: Actor, target: Profile, role: str, *, request_id: str = "") -> Profile:
    """Only an administrator assigns roles. An administrator cannot demote the last one.

    Every change is written to AccountAuditEvent in the same transaction: `role_grant` when
    the new role is curator or administrator, otherwise `role_revoke`. Setting the current
    role again changes nothing and writes nothing.
    """
    if by.type != ActorType.ADMINISTRATOR:
        raise PermissionDenied("only an administrator may assign roles")
    if role not in Role.values:
        raise ValueError(f"unknown role: {role}")
    target = Profile.objects.select_for_update().get(pk=target.pk)
    old = target.role
    if old == role:
        return target
    if old == Role.ADMINISTRATOR:
        others = Profile.objects.filter(role=Role.ADMINISTRATOR).exclude(pk=target.pk)
        if not others.exists():
            raise PermissionDenied("cannot remove the last administrator")
    target.role = role
    target.save(update_fields=["role"])
    AccountAuditEvent.objects.create(
        target_id=target.user_id,
        actor_type=by.type,
        actor_id=by.id,
        action="role_grant" if role in ELEVATED_ROLES else "role_revoke",
        details={"from_role": old, "to_role": role},
        request_id=request_id,
    )
    return target
