"""The only module that imports HFX-tools (ADR 0009, ADR 0007).

It uses the stable `hfx_tools.api` and nothing else from the package. Tests replace `get_adapter`
with a fake, so they never run HFX-tools or touch the network.
"""

import json
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from hfx_tools import api

MAX_MESSAGES = 50


class AdapterError(Exception):
    """HFX-tools could not run (I/O, network). The step is retried. Not a finding about the data."""


@dataclass(frozen=True)
class HfxResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    qc: dict = field(default_factory=dict)
    # ADR 0011 layers 1 and 2. True when the detector has any finding (reject or flag).
    # `individual_level_findings` holds each finding as a dict (layer, code, action, reason).
    individual_level_data_detected: bool = False
    individual_level_findings: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _messages(issues) -> list[str]:
    return [f"{i.validator}: {i.message}" for i in issues][:MAX_MESSAGES]


class HfxToolsAdapter:
    def validate(self, metadata: dict) -> HfxResult:
        """Validate one HFX metadata document, then compute QC if it is valid.

        The document is untrusted: it is written to a private temporary folder that is deleted
        afterwards, and only read by HFX-tools.
        """
        try:
            with tempfile.TemporaryDirectory(prefix="hfx-submit-") as tmp:
                path = Path(tmp) / "hfx.json"
                path.write_text(json.dumps(metadata), encoding="utf-8")
                try:
                    report = api.validate_hfx(path)
                except api.ConfigError as exc:
                    return HfxResult(ok=False, errors=[str(exc)])
                if not report.ok:
                    return HfxResult(
                        ok=False,
                        errors=_messages(report.errors),
                        warnings=_messages(report.warnings),
                    )
                detection = api.detect_individual_level_data(path)
                findings = [f.to_dict() for f in detection.findings][:MAX_MESSAGES]
                if detection.rejected:
                    reasons = [f["reason"] for f in findings if f["action"] == "reject"]
                    return HfxResult(
                        ok=False,
                        errors=[f"individual-level data: {r}" for r in reasons],
                        warnings=_messages(report.warnings),
                        individual_level_data_detected=True,
                        individual_level_findings=findings,
                    )
                qc = api.qc_hfx(path)
                return HfxResult(
                    ok=True,
                    warnings=_messages(report.warnings),
                    qc=qc,
                    individual_level_data_detected=detection.flagged,
                    individual_level_findings=findings,
                )
        except Exception as exc:
            # Class name only: a message from a fetch or parse error may quote remote content.
            raise AdapterError(f"HFX-tools failed: {type(exc).__name__}") from exc


def get_adapter() -> HfxToolsAdapter:
    return HfxToolsAdapter()
