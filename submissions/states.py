"""State and actor definitions and the transition table (docs/state-machine.md)."""

from dataclasses import dataclass

from django.db import models


class State(models.TextChoices):
    DRAFT = "draft"
    VALIDATING = "validating"
    NEEDS_FIXES = "needs_fixes"
    READY_FOR_REVIEW = "ready_for_review"
    AUTHORIZED = "authorized"
    ARCHIVING = "archiving"
    ARCHIVED = "archived"
    PUBLISHING = "publishing"
    PUBLISHED = "published"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class ActorType(models.TextChoices):
    RESEARCHER = "researcher"
    AGENT = "agent"
    CURATOR = "curator"
    ADMINISTRATOR = "administrator"
    SYSTEM = "system"


@dataclass(frozen=True)
class Actor:
    """Who performs an action. `id` is a user pk or a system task name.

    `on_behalf_of` is the researcher's user pk for an agent.
    `human_session` is True only for an interactive, authenticated browser session.
    """

    type: ActorType
    id: str
    on_behalf_of: str | None = None
    human_session: bool = False


@dataclass(frozen=True)
class Rule:
    actors: frozenset[ActorType]
    reason_required: bool = False


_R = ActorType.RESEARCHER
_A = ActorType.AGENT
_C = ActorType.CURATOR
_S = ActorType.SYSTEM
S = State

# (from, to) -> rule. ready_for_review -> authorized is listed with the actors that complete it,
# but it is only reachable through services.authorize / services.approve (two-party rule).
TRANSITIONS: dict[tuple[State, State], Rule] = {
    (S.DRAFT, S.VALIDATING): Rule(frozenset({_R, _A})),
    (S.VALIDATING, S.READY_FOR_REVIEW): Rule(frozenset({_S})),
    (S.VALIDATING, S.NEEDS_FIXES): Rule(frozenset({_S})),
    (S.NEEDS_FIXES, S.DRAFT): Rule(frozenset({_R, _A})),
    (S.READY_FOR_REVIEW, S.NEEDS_FIXES): Rule(frozenset({_C}), reason_required=True),
    (S.READY_FOR_REVIEW, S.AUTHORIZED): Rule(frozenset({_R, _C})),
    (S.READY_FOR_REVIEW, S.REJECTED): Rule(frozenset({_C}), reason_required=True),
    (S.AUTHORIZED, S.ARCHIVING): Rule(frozenset({_S})),
    (S.ARCHIVING, S.ARCHIVED): Rule(frozenset({_S})),
    (S.ARCHIVED, S.PUBLISHING): Rule(frozenset({_S})),
    (S.PUBLISHING, S.PUBLISHED): Rule(frozenset({_S})),
}
for _from in (
    S.DRAFT,
    S.NEEDS_FIXES,
    S.READY_FOR_REVIEW,
    S.AUTHORIZED,
    S.ARCHIVING,
    S.ARCHIVED,
):
    TRANSITIONS[(_from, S.WITHDRAWN)] = Rule(frozenset({_R, _A}))

# States in which an edit is allowed. Edits after ready_for_review return the submission to draft.
EDITABLE = frozenset({S.DRAFT, S.NEEDS_FIXES})
EDIT_VOIDS_AUTHORIZATION = frozenset({S.READY_FOR_REVIEW, S.AUTHORIZED})

TERMINAL = frozenset({S.PUBLISHED, S.REJECTED, S.WITHDRAWN})
# States where the system owns the next move. A crash here is recovered by retrying the step.
SYSTEM_STATES = frozenset({S.VALIDATING, S.AUTHORIZED, S.ARCHIVING, S.ARCHIVED, S.PUBLISHING})
