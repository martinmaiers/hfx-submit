"""The PHYCUS step as `pipeline` expects it (ADR 0015): `open_pull_request`.

`pipeline.phycus_step` imports this module (`PHYCUS_MODULE`), calls `open_pull_request` and, on
success, moves the submission to `published` with `pipeline.on_published`. The work itself is
`phycus_pr.run_phycus_step`. This module only adapts the two: an expected failure becomes
`pipeline.PhycusStepError`, and `pipeline` records it, so the step is not asked to record it too.
"""

from . import phycus_pr, pipeline
from .models import Submission


def open_pull_request(submission: Submission, *, request_id: str = "") -> str:
    """Open (or find) the PHYCUS pull request and return its URL. Idempotent."""
    result = phycus_pr.run_phycus_step(submission, request_id=request_id, record_failure=False)
    if not result.ok:
        raise pipeline.PhycusStepError(result.error)
    return result.pr_url
