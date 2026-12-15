"""Compare local publication state with Zenodo (issue #37).

Reads each submission that has a Zenodo deposition and is between `archiving` and `published`,
asks Zenodo about that deposition (read only) and reports mismatches. With `apply=True` it fixes
only the ones that cannot lose or invent data:

- `published_remotely`: Zenodo published but the crash came before we recorded it. Records the DOI
  and record id, moves `archived -> publishing` if needed, and enqueues the next step.
- `stalled`: nothing failed and nothing moved for a while. Re-enqueues the step (steps are
  idempotent).

Everything else is reported for a curator: a deposition that vanished, a draft that was published
locally but is not on Zenodo, a DOI that differs. A submission whose owner has no usable token is
reported as unchecked.
"""

from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone

from accounts import zenodo as connections
from accounts.credentials import CredentialError
from integrations.zenodo import ConfigError, ZenodoError, fetch_deposition

from . import archival, pipeline, services
from .models import Submission
from .states import State

CHECKED = (State.ARCHIVING, State.ARCHIVED, State.PUBLISHING)


@dataclass
class Finding:
    submission_id: int
    kind: str
    detail: str
    fixed: bool = False

    def __str__(self) -> str:
        return f"submission {self.submission_id}: {self.kind}: {self.detail}" + (
            " [fixed]" if self.fixed else ""
        )


def _fix_published_remotely(s: Submission, dep: dict) -> Submission:
    if s.state == State.ARCHIVED:
        s = services.transition(s, State.PUBLISHING, archival.SYSTEM)
    data = {
        "published": True,
        "doi": dep.get("doi"),
        "record_id": dep.get("record_id") or dep["id"],
    }
    return services.record_step_progress(
        s, archival.SYSTEM, archival.STEP, {k: v for k, v in data.items() if v is not None}
    )


def check(s: Submission, dep: dict | None, *, apply: bool, stale: timedelta) -> list[Finding]:
    z = s.step_progress.get(archival.STEP, {})
    found = []

    def add(kind, detail, fixed=False):
        found.append(Finding(s.pk, kind, detail, fixed))

    if dep is None:
        add("deposition_missing", f"deposition {z['deposition_id']} does not exist on Zenodo")
        return found
    remote = bool(dep.get("submitted"))
    local = bool(z.get("published"))
    if local and not remote:
        add("published_locally_only", "recorded as published but the deposition is a draft")
    elif remote and not local:
        if s.state == State.ARCHIVING:
            add("published_remotely", "published on Zenodo before the archive was verified")
        else:
            fixed = False
            if apply:
                s = _fix_published_remotely(s, dep)
                pipeline.enqueue_next(s)
                fixed = True
            add(
                "published_remotely", f"Zenodo has DOI {dep.get('doi')}; local state did not", fixed
            )
    elif local and remote and z.get("doi") and dep.get("doi") and z["doi"] != dep["doi"]:
        add("doi_mismatch", f"local {z['doi']} differs from Zenodo {dep['doi']}")
    if (
        not found
        and not s.last_error
        and s.updated_at < timezone.now() - stale
        and pipeline.step_for(s)
    ):
        fixed = False
        if apply:
            pipeline.enqueue_next(s)
            fixed = True
        add("stalled", f"no progress since {s.updated_at:%Y-%m-%d %H:%M}", fixed)
    return found


def reconcile(*, apply: bool = False, stale: timedelta = timedelta(hours=1), opener=None):
    """Return a list of findings. Never raises for one submission's problem."""
    findings: list[Finding] = []
    qs = Submission.objects.filter(state__in=CHECKED).select_related("owner").order_by("pk")
    for s in qs:
        z = s.step_progress.get(archival.STEP, {})
        if not z.get("deposition_id"):
            continue  # no deposition yet, nothing on Zenodo to compare
        try:
            token = connections.token_for_archival(s.owner, archival.SYSTEM).reveal()
            dep = fetch_deposition(
                z["deposition_id"],
                target=connections.configured_target(),
                token=token,
                opener=opener,
            )
            findings += check(s, dep, apply=apply, stale=stale)
        except (connections.NotConnected, CredentialError) as exc:
            findings.append(Finding(s.pk, "unchecked", str(exc)))
        except (ZenodoError, ConfigError) as exc:
            findings.append(Finding(s.pk, "unchecked", f"{type(exc).__name__}: {exc}"))
    return findings
