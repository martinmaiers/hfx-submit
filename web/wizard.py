"""Wizard step logic. Progress is derived from the saved submission, so it survives restarts,
logouts and device changes and needs no extra table. Edits go through `submissions.services`."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.http import QueryDict

from accounts import services as accounts
from accounts.models import Profile
from submissions import datafiles, hfx_metadata, services, validation
from submissions.models import Submission
from submissions.states import EDITABLE, Actor, ActorType, State


def human_actor(user) -> Actor:
    return Actor(ActorType.RESEARCHER, str(user.id), human_session=True)


class StepForm(forms.Form):
    """A wizard step. `initial_for` reads the saved submission, `edit_fields` says what to save.

    A step is complete when its saved values pass its own form, so the form is the only rule."""

    # HFX metadata keys this step owns. A key left empty is removed, not saved as "".
    hfx_keys: tuple[str, ...] = ()

    @classmethod
    def initial_for(cls, s: Submission) -> dict:
        return {}

    def hfx_fragment(self) -> dict:
        return {}

    def edit_fields(self, s: Submission) -> dict:
        hfx = {k: v for k, v in (s.metadata.get("hfx") or {}).items() if k not in self.hfx_keys}
        hfx.update(self.hfx_fragment())
        return {"metadata": {**s.metadata, "hfx": hfx}}


def _hfx(s: Submission) -> dict:
    return s.metadata.get("hfx") or {}


class DetailsForm(StepForm):
    title = forms.CharField(max_length=300)
    description = forms.CharField(widget=forms.Textarea, max_length=5000)

    @classmethod
    def initial_for(cls, s):
        return {k: s.metadata.get(k, "") for k in services.REQUIRED_METADATA}

    def edit_fields(self, s):
        return {"metadata": {**s.metadata, **{k: self.cleaned_data[k] for k in self.fields}}}


class CohortForm(StepForm):
    hfx_keys = ("cohortDescription",)
    species = forms.CharField(max_length=200, initial="Homo sapiens")
    population_name = forms.CharField(max_length=100, label="Population name or code")
    country = forms.RegexField(
        r"^[A-Z]{2}$", label="Country (ISO 3166-1 alpha-2, e.g. US)", max_length=2
    )
    cohort_size = forms.IntegerField(min_value=1, label="Number of individuals in the sample")
    data_source = forms.CharField(max_length=300, required=False, label="Data source (optional)")

    @classmethod
    def initial_for(cls, s):
        c = _hfx(s).get("cohortDescription")
        if not c:
            return {}
        pop = (c.get("population") or [{}])[0]
        return {
            "species": c.get("species", ""),
            "population_name": pop.get("name", ""),
            "country": pop.get("geoLocation", {}).get("ISO3166", ""),
            "cohort_size": c.get("cohortSize"),
            "data_source": c.get("dataSource", ""),
        }

    def hfx_fragment(self):
        d = self.cleaned_data
        cohort = {
            "species": d["species"],
            "population": [
                {
                    "name": d["population_name"],
                    "geoLocation": {"ISO3166": d["country"], "subdivision": []},
                }
            ],
            "cohortSize": d["cohort_size"],
        }
        if d["data_source"]:
            cohort["dataSource"] = d["data_source"]
        return {"cohortDescription": cohort}


# From the HFX 0.2.0 schema (hlaResolution, kirResolution, nomenclature.database).
DATABASES = ["IPD-IMGT/HLA", "IPD-KIR", "IPD-MHC", "IPD-NHKIR"]
HLA_RESOLUTIONS = [
    "G", "P", "g", "allele-family", "protein-sequence", "coding-sequence",
    "genomic-sequence", "Serology",
]  # fmt: skip
KIR_RESOLUTIONS = ["protein-sequence", "coding-sequence", "genomic-sequence"]
LOCUS = r"^[A-Za-z0-9-]{1,20}$"


def _choices(values):
    return [(v, v) for v in values]


class MethodForm(StepForm):
    hfx_keys = ("outputResolution", "hfeMethod", "nomenclatureUsed")
    loci = forms.CharField(max_length=300, help_text="Comma separated, e.g. A, B, C, DRB1, DQB1")
    resolution = forms.ChoiceField(
        choices=_choices(HLA_RESOLUTIONS), help_text="Applied to every locus listed"
    )
    method = forms.CharField(max_length=200, label="Frequency estimation method", initial="EM")
    parameters = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
        max_length=2000,
        help_text="One name=value per line (optional)",
    )
    database = forms.ChoiceField(choices=_choices(DATABASES), label="Nomenclature database")
    database_version = forms.CharField(max_length=50, label="Database version, e.g. 3.57.0")
    group = forms.CharField(max_length=100, required=False, label="Group (optional)")

    # shortcut: one resolution for all loci. Per-locus resolution needs a repeating form, add it
    # when a submitter has mixed resolutions.

    @classmethod
    def initial_for(cls, s):
        h = _hfx(s)
        res = h.get("outputResolution")
        if not res:
            return {}
        method = h.get("hfeMethod", {})
        nom = h.get("nomenclatureUsed", {})
        return {
            "loci": ", ".join(r["locus"] for r in res),
            "resolution": res[0]["resolution"],
            "method": method.get("method", ""),
            "parameters": "\n".join(
                f"{p['parameter']}={p['value']}" for p in method.get("parameters", [])
            ),
            "database": nom.get("database", ""),
            "database_version": nom.get("version", ""),
            "group": nom.get("group", ""),
        }

    def clean_loci(self):
        loci = [x.strip() for x in self.cleaned_data["loci"].split(",") if x.strip()]
        if not loci or any(not re.match(LOCUS, x) for x in loci):
            raise forms.ValidationError("List loci such as A, B, DRB1.")
        if len(set(loci)) != len(loci):
            raise forms.ValidationError("A locus is listed twice.")
        return loci

    def clean_parameters(self):
        out = []
        for line in self.cleaned_data["parameters"].splitlines():
            if not line.strip():
                continue
            name, sep, value = line.partition("=")
            if not sep or not name.strip():
                raise forms.ValidationError("Use name=value on each line.")
            out.append({"parameter": name.strip(), "value": value.strip()})
        return out

    def clean(self):
        d = super().clean()
        if d.get("database") and d["database"] != "IPD-IMGT/HLA" and d.get("resolution"):
            if d["resolution"] not in KIR_RESOLUTIONS:
                self.add_error("resolution", "This database allows only sequence resolutions.")
        return d

    def hfx_fragment(self):
        d = self.cleaned_data
        nom = {"database": d["database"], "version": d["database_version"]}
        if d["group"]:
            nom["group"] = d["group"]
        return {
            "outputResolution": [{"locus": x, "resolution": d["resolution"]} for x in d["loci"]],
            "hfeMethod": {"method": d["method"], "parameters": d["parameters"]},
            "nomenclatureUsed": nom,
        }


class ProducerForm(StepForm):
    hfx_keys = ("producer",)
    name = forms.CharField(max_length=200, label="Producer name")
    organisation = forms.CharField(max_length=200)
    email = forms.EmailField(max_length=254)
    doi = forms.CharField(max_length=200, required=False, label="Publication DOI (optional)")
    year = forms.RegexField(
        r"^\d{4}$", required=False, max_length=4, label="Publication year (optional)"
    )

    @classmethod
    def initial_for(cls, s):
        p = _hfx(s).get("producer")
        if not p:
            return {}
        pub = p.get("publication", {})
        return {
            "name": p.get("name", ""),
            "organisation": p.get("organisation", ""),
            "email": p.get("email", ""),
            "doi": pub.get("doi", ""),
            "year": pub.get("year", ""),
        }

    def hfx_fragment(self):
        d = self.cleaned_data
        producer = {"name": d["name"], "organisation": d["organisation"], "email": d["email"]}
        pub = {k: d[v] for k, v in (("doi", "doi"), ("year", "year")) if d[v]}
        if pub:
            producer["publication"] = pub
        return {"producer": producer}


class DataForm(StepForm):
    """Data is referenced by URL, never stored (ADR 0010). On a real submission the URL is checked
    (https, public host, HEAD size cap) and the file is streamed once to record its hashes."""

    data_reference = forms.URLField(max_length=2000, assume_scheme="https")

    @classmethod
    def initial_for(cls, s):
        return {"data_reference": s.data_reference}

    def clean_data_reference(self):
        url = self.cleaned_data["data_reference"]
        if urlsplit(url).scheme not in datafiles.ALLOWED_SCHEMES:
            raise forms.ValidationError("Use an https URL.")
        # `complete()` rebuilds this form from saved values on every page. Only a posted form
        # (a QueryDict) touches the network.
        if isinstance(self.data, QueryDict):
            try:
                self.info = datafiles.hash_reference(url)
            except datafiles.DataFileError as exc:
                raise forms.ValidationError(str(exc)) from None
        return url

    def edit_fields(self, s):
        out = {"data_reference": self.cleaned_data["data_reference"]}
        info = getattr(self, "info", None)
        if info:
            out["data_hashes"] = [info.to_hash_entry()]
        return out


ACCESS_CONDITIONS = ["open", "registration", "agreement", "embargoed", "controlled"]


class LicenseForm(StepForm):
    """License of the frequency data, access conditions and attribution.

    Access conditions are separate from the license (policy section 5.4). The submitter chooses
    the license: the data owner decides (policy section 5)."""

    hfx_keys = ("metadataLicense", "accessRights", "attribution")
    license = forms.ChoiceField(choices=(), label="License of the frequency data")
    metadata_license = forms.ChoiceField(
        choices=(),
        initial="CC0-1.0",
        label="License of this metadata document",
        help_text="CC0-1.0 is encouraged for descriptive metadata.",
    )
    access_condition = forms.ChoiceField(choices=_choices(ACCESS_CONDITIONS), initial="open")
    access_notes = forms.CharField(max_length=1000, required=False)
    access_url = forms.URLField(max_length=2000, required=False, assume_scheme="https")
    copyright_holder = forms.CharField(max_length=300, required=False)
    required_citation = forms.CharField(max_length=1000, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = [
            (v, f"{v}: {hfx_metadata.LICENSES[v][2]}" if v in hfx_metadata.LICENSES else v)
            for v in settings.WIZARD_LICENSES
        ]
        self.fields["license"].choices = choices
        self.fields["metadata_license"].choices = choices

    @classmethod
    def initial_for(cls, s):
        h = _hfx(s)
        if "metadataLicense" not in h:
            return {"license": s.license}
        access = h.get("accessRights", {})
        attr = h.get("attribution", {})
        return {
            "license": s.license,
            "metadata_license": h["metadataLicense"].get("identifier", ""),
            "access_condition": access.get("condition", ""),
            "access_notes": access.get("notes", ""),
            "access_url": access.get("url", ""),
            "copyright_holder": attr.get("copyrightHolder", ""),
            "required_citation": attr.get("requiredCitation", ""),
        }

    def hfx_fragment(self):
        d = self.cleaned_data
        access = {"condition": d["access_condition"]}
        access.update({k: d[f"access_{k}"] for k in ("notes", "url") if d[f"access_{k}"]})
        out = {
            "metadataLicense": hfx_metadata.license_object(d["metadata_license"]),
            "accessRights": access,
        }
        attr = {
            k: d[v]
            for k, v in (
                ("copyrightHolder", "copyright_holder"),
                ("requiredCitation", "required_citation"),
            )
            if d[v]
        }
        if attr:
            out["attribution"] = attr
        return out

    def edit_fields(self, s):
        return {**super().edit_fields(s), "license": self.cleaned_data["license"]}


class ReviewForm(StepForm):
    """No fields. The review step only confirms and submits."""


@dataclass(frozen=True)
class Step:
    slug: str
    title: str
    form: type[StepForm]

    def initial(self, s: Submission) -> dict:
        return self.form.initial_for(s)

    def complete(self, s: Submission) -> bool:
        if self.form is ReviewForm:
            return s.state != State.DRAFT  # review is done once submitted
        return self.form(self.initial(s)).is_valid()


STEPS = (
    Step("details", "Dataset details", DetailsForm),
    Step("cohort", "Cohort", CohortForm),
    Step("method", "Method and nomenclature", MethodForm),
    Step("producer", "Producer", ProducerForm),
    Step("data", "Data location", DataForm),
    Step("license", "License and access", LicenseForm),
    Step("review", "Review and submit", ReviewForm),
)
BY_SLUG = {s.slug: s for s in STEPS}


def first_incomplete(s: Submission) -> Step:
    """Where to resume: the first step whose content is missing, else review."""
    for step in STEPS[:-1]:
        if not step.complete(s):
            return step
    return STEPS[-1]


def can_reach(s: Submission, step: Step) -> bool:
    """A step is reachable when every earlier step is complete."""
    return all(p.complete(s) for p in STEPS[: STEPS.index(step)])


def is_editable(s: Submission) -> bool:
    return State(s.state) in EDITABLE


def create_draft(user, request_id: str = "") -> Submission:
    """Create a draft through the service layer so the audit event is written.

    Raises `services.NotPermitted` when the account's role may not create a submission."""
    try:
        actor = accounts.actor_for_user(user, human_session=True)
    except Profile.DoesNotExist:
        raise services.NotPermitted("account has no profile") from None
    return services.create(user, actor, request_id=request_id)


def save_step(s: Submission, form: StepForm, user, request_id: str = "") -> Submission:
    """Persist one step. A submission in needs_fixes returns to draft first."""
    actor = human_actor(user)
    if State(s.state) == State.NEEDS_FIXES:
        s = services.transition(s, State.DRAFT, actor, request_id=request_id)
    fields = form.edit_fields(s)
    return services.edit(s, actor, request_id=request_id, **fields)


def submit(s: Submission, user, request_id: str = "") -> Submission:
    actor = human_actor(user)
    if State(s.state) == State.NEEDS_FIXES:
        s = services.transition(s, State.DRAFT, actor, request_id=request_id)
    s = services.transition(s, State.VALIDATING, actor, request_id=request_id)
    # shortcut: runs inline in the request. Move to the procrastinate worker (ADR 0013) before
    # large data is validated; the service is already idempotent and resumable.
    return validation.run_validation(s, request_id=request_id)
