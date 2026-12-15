"""The validation system step and the HFX-tools adapter. No network: the service tests use a
fake adapter, and the adapter tests run HFX-tools on inline documents only."""

import json

import pytest
from django.contrib.auth import get_user_model

from integrations.hfx_tools import AdapterError, HfxResult, HfxToolsAdapter
from submissions import services, validation
from submissions.audit import AuditEvent
from submissions.models import Submission
from submissions.states import State

pytestmark = pytest.mark.django_db


class FakeAdapter:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, 0

    def validate(self, metadata):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


@pytest.fixture
def s():
    owner = get_user_model().objects.create_user("owner")
    return Submission.objects.create(
        owner=owner,
        state=State.VALIDATING,
        metadata={"title": "T", "description": "D"},
        data_reference="https://example.org/d.tsv",
        license="CC0-1.0",
    )


def test_pass_moves_to_ready_for_review(s):
    out = validation.run_validation(
        s, adapter=FakeAdapter(HfxResult(ok=True, warnings=["w"], qc={"nHaplotypes": 2}))
    )
    assert out.state == State.READY_FOR_REVIEW
    assert out.step_progress["validation"]["qc"] == {"nHaplotypes": 2}
    ev = AuditEvent.objects.get(submission=s, to_state=State.READY_FOR_REVIEW)
    assert ev.actor_type == "system" and ev.details["validation_passed"] is True


def test_failure_moves_to_needs_fixes_and_stores_issues(s):
    out = validation.run_validation(s, adapter=FakeAdapter(HfxResult(ok=False, errors=["bad"])))
    assert out.state == State.NEEDS_FIXES and out.validation_issues == ["bad"]


def test_adapter_error_keeps_state_and_records_failure(s):
    out = validation.run_validation(s, adapter=FakeAdapter(error=AdapterError("HFX-tools failed")))
    assert out.state == State.VALIDATING
    assert out.attempt_count == 1 and out.last_error == "HFX-tools failed"
    assert AuditEvent.objects.filter(submission=s, action="step_failed").count() == 1


def test_resumes_from_stored_result_without_running_again(s):
    services.record_step_progress(s, validation.SYSTEM, "validation", HfxResult(ok=True).to_dict())
    adapter = FakeAdapter(error=AssertionError("must not run"))
    assert validation.run_validation(s, adapter=adapter).state == State.READY_FOR_REVIEW
    assert adapter.calls == 0


def test_retry_after_failure_runs_again(s):
    validation.run_validation(s, adapter=FakeAdapter(error=AdapterError("x")))
    ok = FakeAdapter(HfxResult(ok=True))
    assert validation.run_validation(s, adapter=ok).state == State.READY_FOR_REVIEW


def test_only_runs_in_validating(s):
    Submission.objects.filter(pk=s.pk).update(state=State.DRAFT)
    with pytest.raises(services.InvalidTransition):
        validation.run_validation(s, adapter=FakeAdapter(HfxResult(ok=True)))


VALID_DOC = {
    "version": "0.1.1",
    "metadata": {
        "outputResolution": [{"locus": "A", "resolution": "g"}],
        "hfeMethod": {"method": "EM", "parameters": []},
        "cohortDescription": {
            "species": "Homo sapiens",
            "cohortSize": 2,
            "population": [{"name": "TEST", "geoLocation": {"ISO3166": "US"}, "populationSize": 2}],
        },
        "nomenclatureUsed": {"database": "IPD-IMGT/HLA", "version": "3.57.0"},
        "frequencyLocation": "inline",
    },
    "frequencyData": [
        {"haplotype": "A*01:01", "frequency": 0.6},
        {"haplotype": "A*02:01", "frequency": 0.4},
    ],
}


def test_adapter_valid_document_runs_qc():
    result = HfxToolsAdapter().validate(VALID_DOC)
    assert result.ok and result.qc["nHaplotypes"] == 2
    assert result.individual_level_data_detected is False


def _doc(rows, cohort_size=2):
    doc = json.loads(json.dumps(VALID_DOC))
    doc["metadata"]["cohortDescription"]["cohortSize"] = cohort_size
    doc["metadata"]["cohortDescription"]["population"][0]["populationSize"] = cohort_size
    doc["frequencyData"] = rows
    return doc


class _FakeResponse:
    headers = None

    def __init__(self, body: bytes):
        self._body = body

    def read(self, n=-1):
        body, self._body = self._body, b""
        return body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_adapter_rejects_genotype_rows(monkeypatch, tmp_path):
    # Only the network is replaced; HFX-tools reads the downloaded file itself.
    csv = b"haplotype,frequency\nA*01:01+A*02:01,0.6\nA*02:01+A*02:01,0.4\n"
    monkeypatch.setenv("HFX_TOOLS_CACHE", str(tmp_path))
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: _FakeResponse(csv))
    doc = json.loads(json.dumps(VALID_DOC))
    del doc["frequencyData"]
    doc["metadata"]["frequencyLocation"] = "https://example.org/freqs.csv"
    result = HfxToolsAdapter().validate(doc)
    assert not result.ok and result.individual_level_data_detected
    assert any("genotype" in e for e in result.errors)
    assert result.individual_level_findings[0]["action"] == "reject"


def test_adapter_flags_one_row_per_individual_but_stays_ok():
    rows = [{"haplotype": f"A*{i:02d}:01", "frequency": 0.05} for i in range(1, 21)]
    result = HfxToolsAdapter().validate(_doc(rows, cohort_size=10))
    assert result.ok and result.individual_level_data_detected
    assert {f["action"] for f in result.individual_level_findings} == {"flag"}
    assert result.qc


def test_adapter_reports_invalid_document():
    result = HfxToolsAdapter().validate({"title": "T", "description": "D"})
    assert not result.ok and result.errors and result.qc == {}


def test_adapter_wraps_unexpected_failure(monkeypatch):
    def boom(path):
        raise OSError("secret-path-detail")

    monkeypatch.setattr("integrations.hfx_tools.api.validate_hfx", boom)
    with pytest.raises(AdapterError) as exc:
        HfxToolsAdapter().validate({})
    assert "secret-path-detail" not in str(exc.value)


def test_reject_finding_moves_to_needs_fixes(s):
    result = HfxResult(
        ok=False, errors=["individual-level data: genotype"], individual_level_data_detected=True
    )
    out = validation.run_validation(s, adapter=FakeAdapter(result))
    assert out.state == State.NEEDS_FIXES and out.validation_issues == result.errors


def test_flag_finding_stays_reviewable_and_is_audited(s):
    finding = {
        "layer": "cardinality",
        "code": "rows_near_cohort_size",
        "action": "flag",
        "reason": "r",
    }
    result = HfxResult(
        ok=True, individual_level_data_detected=True, individual_level_findings=[finding]
    )
    out = validation.run_validation(s, adapter=FakeAdapter(result))
    assert out.state == State.READY_FOR_REVIEW
    ev = AuditEvent.objects.get(submission=s, to_state=State.READY_FOR_REVIEW)
    assert ev.details["individual_level_findings"] == [finding]
