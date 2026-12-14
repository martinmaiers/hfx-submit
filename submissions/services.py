"""Submission services. All state changes go through `transition`."""

from django.db import transaction
from django.utils import timezone

from .audit import AuditEvent
from .models import Submission
from .states import (
    EDIT_VOIDS_AUTHORIZATION,
    EDITABLE,
    TRANSITIONS,
    Actor,
    ActorType,
    State,
)

# shortcut: placeholder until the HFX metadata schema is wired in (open question), upgrade then.
REQUIRED_METADATA = ("title", "description")
# Transition detail keys recorded in the audit log (no free-form passthrough, so no secrets).
AUDIT_DETAIL_KEYS = frozenset(
    {
        "issues",
        "validation_passed",
        "individual_level_data_detected",
        "hashes_verified",
        "zenodo_published",
        "phycus_pr",
    }
)
EDITABLE_FIELDS = frozenset({"metadata", "data_reference", "data_hashes", "license"})


class TransitionError(Exception):
    """Base class. Messages never include secrets."""


class InvalidTransition(TransitionError):
    pass


class NotPermitted(TransitionError):
    pass


class GuardFailed(TransitionError):
    pass


def _audit(submission, actor, action, from_state, *, details=None, request_id=""):
    """Write the audit event. Callers run inside the same transaction as the change."""
    AuditEvent.objects.create(
        submission=submission,
        actor_type=actor.type,
        actor_id=actor.id,
        action=action,
        from_state=from_state,
        to_state=submission.state,
        fingerprint=submission.fingerprint(),
        details=details or {},
        request_id=request_id,
    )


def _check_actor(submission: Submission, actor: Actor, allowed: frozenset[ActorType]):
    if actor.type not in allowed:
        raise NotPermitted(f"{actor.type} may not perform this transition")
    owner = str(submission.owner_id)
    if actor.type == ActorType.RESEARCHER and actor.id != owner:
        raise NotPermitted("researcher is not the submission owner")
    if actor.type == ActorType.AGENT and actor.on_behalf_of != owner:
        raise NotPermitted("agent is not acting for the submission owner")


def _check_guard(submission: Submission, to: State, details: dict):
    current = State(submission.state)
    if (current, to) == (State.DRAFT, State.VALIDATING):
        missing = [k for k in REQUIRED_METADATA if not submission.metadata.get(k)]
        if missing:
            raise GuardFailed(f"required metadata missing: {', '.join(missing)}")
        if not submission.data_reference:
            raise GuardFailed("data reference is not set")
    elif (current, to) == (State.VALIDATING, State.READY_FOR_REVIEW):
        if details.get("validation_passed") is not True:
            raise GuardFailed("validation has not passed")
        if details.get("individual_level_data_detected") is not False:
            raise GuardFailed("individual-level data check missing or positive")
    elif (current, to) == (State.VALIDATING, State.NEEDS_FIXES):
        if not details.get("issues"):
            raise GuardFailed("validation issues are required")
    elif (current, to) in {
        (State.AUTHORIZED, State.ARCHIVING),
        (State.ARCHIVED, State.PUBLISHING),
    }:
        _require_valid_authorization(submission)
    elif (current, to) == (State.ARCHIVING, State.ARCHIVED):
        if details.get("hashes_verified") is not True:
            raise GuardFailed("upload not verified against hashes")
    elif (current, to) == (State.PUBLISHING, State.PUBLISHED):
        if details.get("zenodo_published") is not True or not details.get("phycus_pr"):
            raise GuardFailed("Zenodo publication and PHYCUS PR are required")
    elif (current, to) == (State.READY_FOR_REVIEW, State.AUTHORIZED):
        _require_valid_authorization(submission, require_approval=True)


def _require_valid_authorization(submission: Submission, require_approval: bool = False):
    fp = submission.fingerprint()
    if not submission.authorized_by_id or submission.authorized_fingerprint != fp:
        raise GuardFailed("authorization missing or fingerprint changed")
    if not submission.authorized_license or submission.authorized_license != submission.license:
        raise GuardFailed("authorized license does not match")
    if require_approval and (
        not submission.approved_by_id or submission.approved_fingerprint != fp
    ):
        raise GuardFailed("curator approval missing or fingerprint changed")


def _safe(details: dict) -> dict:
    """Audit only what a reviewer needs from transition details."""
    return {k: v for k, v in details.items() if k in AUDIT_DETAIL_KEYS}


@transaction.atomic
def transition(
    submission: Submission,
    to: State,
    actor: Actor,
    *,
    reason: str = "",
    details: dict | None = None,
    request_id: str = "",
    _internal: bool = False,
) -> Submission:
    """Move `submission` to state `to`, enforcing actor rules and guards.

    The row is locked for the duration so concurrent transitions serialize.
    """
    details = details or {}
    submission = Submission.objects.select_for_update().get(pk=submission.pk)
    current = State(submission.state)
    rule = TRANSITIONS.get((current, to))
    if rule is None:
        raise InvalidTransition(f"{current} -> {to} is not allowed")
    if (current, to) == (State.READY_FOR_REVIEW, State.AUTHORIZED) and not _internal:
        raise NotPermitted("use authorize() and approve() to reach authorized")
    if not _internal:
        _check_actor(submission, actor, rule.actors)
    if rule.reason_required and not reason.strip():
        raise GuardFailed("a reason is required")
    _check_guard(submission, to, details)

    submission.state = to
    if to == State.NEEDS_FIXES and current == State.VALIDATING:
        submission.validation_issues = details["issues"]
    if to == State.DRAFT:
        submission.clear_authorization()
    submission.save()
    _audit(
        submission,
        actor,
        "transition",
        current,
        details={**_safe(details), **({"reason": reason} if reason else {})},
        request_id=request_id,
    )
    return submission


@transaction.atomic
def authorize(
    submission: Submission, actor: Actor, *, license: str, request_id: str = ""
) -> Submission:
    """Record the researcher's authorization. Human sessions only, never agents."""
    submission = Submission.objects.select_for_update().get(pk=submission.pk)
    if actor.type != ActorType.RESEARCHER or not actor.human_session:
        raise NotPermitted("authorization requires a human researcher session")
    if actor.id != str(submission.owner_id):
        raise NotPermitted("researcher is not the submission owner")
    if submission.state != State.READY_FOR_REVIEW:
        raise InvalidTransition("authorization is only possible in ready_for_review")
    if not license or license != submission.license:
        raise GuardFailed("chosen license must match the submission license")
    submission.authorized_by_id = int(actor.id)
    submission.authorized_at = timezone.now()
    submission.authorized_license = license
    submission.authorized_fingerprint = submission.fingerprint()
    submission.save()
    _audit(
        submission,
        actor,
        "authorize",
        submission.state,
        details={"license": license},
        request_id=request_id,
    )
    return _complete_if_both(submission, actor, request_id)


@transaction.atomic
def approve(submission: Submission, actor: Actor, *, request_id: str = "") -> Submission:
    """Record the curator's approval."""
    submission = Submission.objects.select_for_update().get(pk=submission.pk)
    if actor.type != ActorType.CURATOR:
        raise NotPermitted("only a curator may approve")
    if submission.state != State.READY_FOR_REVIEW:
        raise InvalidTransition("approval is only possible in ready_for_review")
    submission.approved_by_id = int(actor.id)
    submission.approved_at = timezone.now()
    submission.approved_fingerprint = submission.fingerprint()
    submission.save()
    _audit(submission, actor, "approve", submission.state, request_id=request_id)
    return _complete_if_both(submission, actor, request_id)


def _complete_if_both(submission: Submission, actor: Actor, request_id: str) -> Submission:
    fp = submission.fingerprint()
    if (
        submission.authorized_by_id
        and submission.approved_by_id
        and submission.authorized_fingerprint == fp
        and submission.approved_fingerprint == fp
    ):
        return transition(
            submission, State.AUTHORIZED, actor, request_id=request_id, _internal=True
        )
    return submission


@transaction.atomic
def edit(submission: Submission, actor: Actor, *, request_id: str = "", **fields) -> Submission:
    """Edit content. After ready_for_review this returns the submission to draft and voids
    authorization. Later states are not editable."""
    unknown = set(fields) - EDITABLE_FIELDS
    if unknown:
        raise ValueError(f"not editable: {', '.join(sorted(unknown))}")
    submission = Submission.objects.select_for_update().get(pk=submission.pk)
    _check_actor(submission, actor, frozenset({ActorType.RESEARCHER, ActorType.AGENT}))
    current = State(submission.state)
    if current not in EDITABLE and current not in EDIT_VOIDS_AUTHORIZATION:
        raise InvalidTransition(f"submission cannot be edited in {current}")
    for name, value in fields.items():
        setattr(submission, name, value)
    if current in EDIT_VOIDS_AUTHORIZATION:
        submission.state = State.DRAFT
        submission.clear_authorization()
    submission.save()
    # Field names only: values (metadata) can be large and are covered by the fingerprint.
    _audit(
        submission,
        actor,
        "edit",
        current,
        details={
            "fields": sorted(fields),
            "authorization_voided": current in EDIT_VOIDS_AUTHORIZATION,
        },
        request_id=request_id,
    )
    return submission
