import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied

from accounts import services as accounts
from accounts.models import Profile, Role
from submissions import permissions, services
from submissions.models import Submission
from submissions.services import NotPermitted
from submissions.states import ActorType, State

pytestmark = pytest.mark.django_db


def user(name, role=Role.RESEARCHER):
    u = get_user_model().objects.create_user(name)
    Profile.objects.create(user=u, orcid=f"0000-0000-0000-{abs(hash(name)) % 10000:04d}", role=role)
    return u


def sub(owner, state=State.READY_FOR_REVIEW):
    return Submission.objects.create(
        owner=owner,
        state=state,
        metadata={"title": "T", "description": "D"},
        data_reference="https://example.org/d.tsv",
        license="CC0-1.0",
    )


def test_default_role_is_researcher():
    assert user("a").profile.role == Role.RESEARCHER


@pytest.mark.parametrize(
    "role,expected",
    [
        (Role.RESEARCHER, ActorType.RESEARCHER),
        (Role.CURATOR, ActorType.CURATOR),
        (Role.ADMINISTRATOR, ActorType.ADMINISTRATOR),
    ],
)
def test_actor_for_user_maps_role(role, expected):
    u = user("u", role)
    actor = accounts.actor_for_user(u, human_session=True)
    assert (actor.type, actor.id, actor.human_session) == (expected, str(u.pk), True)


def test_actor_for_agent_is_never_human_and_needs_researcher():
    owner = user("owner")
    a = accounts.actor_for_agent(owner, "agent-1")
    assert a.type == ActorType.AGENT and a.on_behalf_of == str(owner.pk) and not a.human_session
    with pytest.raises(PermissionDenied):
        accounts.actor_for_agent(user("cur", Role.CURATOR), "agent-2")


def test_agent_cannot_authorize_but_researcher_session_can():
    owner = user("owner")
    s = sub(owner)
    with pytest.raises(NotPermitted):
        services.authorize(s, accounts.actor_for_agent(owner, "ag"), license="CC0-1.0")
    with pytest.raises(NotPermitted):
        services.authorize(
            s, accounts.actor_for_user(owner, human_session=False), license="CC0-1.0"
        )
    services.authorize(s, accounts.actor_for_user(owner, human_session=True), license="CC0-1.0")


def test_administrator_cannot_authorize_or_approve():
    admin = accounts.actor_for_user(user("adm", Role.ADMINISTRATOR), human_session=True)
    s = sub(user("owner"))
    with pytest.raises(NotPermitted):
        services.authorize(s, admin, license="CC0-1.0")
    with pytest.raises(NotPermitted):
        services.approve(s, admin)


def test_curator_approves_via_real_account():
    cur = accounts.actor_for_user(user("cur", Role.CURATOR), human_session=True)
    services.approve(sub(user("owner")), cur)


def test_visibility():
    o1, o2 = user("o1"), user("o2")
    s1, s2 = sub(o1), sub(o2)
    r1 = accounts.actor_for_user(o1, human_session=True)
    cur = accounts.actor_for_user(user("c", Role.CURATOR), human_session=True)
    ag = accounts.actor_for_agent(o1, "ag")
    assert permissions.can_view(r1, s1) and not permissions.can_view(r1, s2)
    assert permissions.can_view(ag, s1) and not permissions.can_view(ag, s2)
    assert permissions.can_view(cur, s2)
    assert set(permissions.visible_submissions(r1)) == {s1}
    assert set(permissions.visible_submissions(cur)) == {s1, s2}


def test_only_administrator_sets_roles():
    adm_u, target = user("adm", Role.ADMINISTRATOR), user("t")
    adm = accounts.actor_for_user(adm_u, human_session=True)
    accounts.set_role(adm, target.profile, Role.CURATOR)
    target.profile.refresh_from_db()
    assert target.profile.role == Role.CURATOR
    cur = accounts.actor_for_user(target, human_session=True)
    with pytest.raises(PermissionDenied):
        accounts.set_role(cur, target.profile, Role.ADMINISTRATOR)
    with pytest.raises(ValueError):
        accounts.set_role(adm, target.profile, "root")


def test_last_administrator_cannot_be_demoted():
    adm_u = user("adm", Role.ADMINISTRATOR)
    adm = accounts.actor_for_user(adm_u, human_session=True)
    with pytest.raises(PermissionDenied):
        accounts.set_role(adm, adm_u.profile, Role.RESEARCHER)


def test_role_changes_are_audited():
    from accounts.audit import AccountAuditEvent

    adm_u, target = user("adm", Role.ADMINISTRATOR), user("t")
    adm = accounts.actor_for_user(adm_u, human_session=True)
    accounts.set_role(adm, target.profile, Role.CURATOR, request_id="r1")
    accounts.set_role(adm, target.profile, Role.CURATOR)  # no change, no event
    accounts.set_role(adm, target.profile, Role.RESEARCHER)
    events = list(AccountAuditEvent.objects.filter(target=target))
    assert [e.action for e in events] == ["role_grant", "role_revoke"]
    assert events[0].details == {"from_role": "researcher", "to_role": "curator"}
    assert (events[0].actor_type, events[0].actor_id, events[0].request_id) == (
        ActorType.ADMINISTRATOR,
        str(adm_u.pk),
        "r1",
    )


def test_denied_or_failed_role_change_writes_no_event():
    from accounts.audit import AccountAuditEvent

    adm_u = user("adm", Role.ADMINISTRATOR)
    adm = accounts.actor_for_user(adm_u, human_session=True)
    with pytest.raises(PermissionDenied):
        accounts.set_role(adm, adm_u.profile, Role.RESEARCHER)
    assert not AccountAuditEvent.objects.exists()


def test_account_audit_is_append_only_and_secret_free():
    from accounts.audit import AccountAuditEvent
    from submissions.audit import AuditLogImmutable, SecretInAuditDetails

    t = user("t")
    e = AccountAuditEvent.objects.create(
        target=t, actor_type=ActorType.ADMINISTRATOR, actor_id="1", action="role_grant"
    )
    e.action = "x"
    with pytest.raises(AuditLogImmutable):
        e.save()
    with pytest.raises(AuditLogImmutable):
        e.delete()
    with pytest.raises(AuditLogImmutable):
        AccountAuditEvent.objects.all().update(action="x")
    with pytest.raises(AuditLogImmutable):
        AccountAuditEvent.objects.all().delete()
    with pytest.raises(SecretInAuditDetails):
        AccountAuditEvent.objects.create(
            target=t,
            actor_type=ActorType.ADMINISTRATOR,
            actor_id="1",
            action="x",
            details={"api_key": "v"},
        )


def test_create_writes_draft_and_audit_event():
    owner = user("owner")
    actor = accounts.actor_for_user(owner, human_session=True)
    s = services.create(owner, actor, metadata={"title": "T"}, request_id="r9")
    assert s.state == State.DRAFT and s.owner == owner and s.metadata == {"title": "T"}
    (ev,) = s.audit_events.all()
    assert (ev.action, ev.from_state, ev.to_state, ev.actor_id, ev.request_id) == (
        "create",
        State.DRAFT,
        State.DRAFT,
        str(owner.pk),
        "r9",
    )
    assert ev.fingerprint == s.fingerprint()


def test_create_by_agent_for_owner_and_rejections():
    owner, other = user("owner"), user("other")
    assert services.create(owner, accounts.actor_for_agent(owner, "ag")).owner == owner
    before = Submission.objects.count()
    for bad in (
        accounts.actor_for_user(other, human_session=True),
        accounts.actor_for_agent(other, "ag"),
        accounts.actor_for_user(user("cur", Role.CURATOR), human_session=True),
    ):
        with pytest.raises(NotPermitted):
            services.create(owner, bad)
    assert Submission.objects.count() == before


def test_create_rolls_back_when_audit_fails():
    owner = user("owner")
    actor = accounts.actor_for_user(owner, human_session=True)
    with pytest.raises(Exception, match="boom"):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(services, "_audit", lambda *a, **k: (_ for _ in ()).throw(Exception("boom")))
            services.create(owner, actor)
    assert not Submission.objects.exists()
