"""The validation system step: `validating` -> `ready_for_review` or `needs_fixes`.

Idempotent and resumable (docs/state-machine.md): the HFX-tools result is stored with
`record_step_progress` before the transition, so a restart after a crash reuses it instead of
running again. An adapter failure keeps the state and goes to `record_failure`.
"""

from integrations.hfx_tools import AdapterError, get_adapter

from . import services
from .hfx_metadata import build_document
from .models import Submission
from .states import Actor, ActorType, State

SYSTEM = Actor(ActorType.SYSTEM, "task:validate")
STEP = "validation"


def run_validation(submission: Submission, *, adapter=None, request_id: str = "") -> Submission:
    submission = Submission.objects.get(pk=submission.pk)
    if State(submission.state) != State.VALIDATING:
        raise services.InvalidTransition(f"nothing to validate in {submission.state}")
    result = submission.step_progress.get(STEP)
    if result is None:
        try:
            outcome = (adapter or get_adapter()).validate(build_document(submission))
        except AdapterError as exc:
            return services.record_failure(submission, SYSTEM, str(exc), request_id=request_id)
        submission = services.record_step_progress(
            submission, SYSTEM, STEP, outcome.to_dict(), request_id=request_id
        )
        result = submission.step_progress[STEP]
    if not result["ok"]:
        return services.transition(
            submission,
            State.NEEDS_FIXES,
            SYSTEM,
            details={"issues": result["errors"]},
            request_id=request_id,
        )
    return services.transition(
        submission,
        State.READY_FOR_REVIEW,
        SYSTEM,
        details={
            "validation_passed": True,
            "individual_level_data_detected": result["individual_level_data_detected"],
            "individual_level_findings": result["individual_level_findings"],
        },
        request_id=request_id,
    )
