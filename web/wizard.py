"""Wizard step logic. Progress is derived from the saved submission, so it survives restarts,
logouts and device changes and needs no extra table. Edits go through `submissions.services`."""

from dataclasses import dataclass

from django import forms
from django.conf import settings

from accounts import services as accounts
from accounts.models import Profile
from submissions import services, validation
from submissions.models import Submission
from submissions.states import EDITABLE, Actor, ActorType, State


def human_actor(user) -> Actor:
    return Actor(ActorType.RESEARCHER, str(user.id), human_session=True)


class DetailsForm(forms.Form):
    title = forms.CharField(max_length=300)
    description = forms.CharField(widget=forms.Textarea, max_length=5000)


class DataForm(forms.Form):
    data_reference = forms.URLField(max_length=2000, assume_scheme="https")

    def clean_data_reference(self):
        url = self.cleaned_data["data_reference"]
        if not url.startswith(("https://", "http://")):
            raise forms.ValidationError("Use an http or https URL.")
        return url


class LicenseForm(forms.Form):
    license = forms.ChoiceField(choices=())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["license"].choices = [(v, v) for v in settings.WIZARD_LICENSES]


class ReviewForm(forms.Form):
    """No fields. The review step only confirms and submits."""


@dataclass(frozen=True)
class Step:
    slug: str
    title: str
    form: type[forms.Form]

    def initial(self, s: Submission) -> dict:
        if self.slug == "details":
            return {k: s.metadata.get(k, "") for k in services.REQUIRED_METADATA}
        if self.slug == "data":
            return {"data_reference": s.data_reference}
        if self.slug == "license":
            return {"license": s.license}
        return {}

    def complete(self, s: Submission) -> bool:
        if self.slug == "details":
            return all(s.metadata.get(k) for k in services.REQUIRED_METADATA)
        if self.slug == "data":
            return bool(s.data_reference)
        if self.slug == "license":
            return s.license in settings.WIZARD_LICENSES
        return s.state != State.DRAFT  # review is done once submitted


STEPS = (
    Step("details", "Dataset details", DetailsForm),
    Step("data", "Data location", DataForm),
    Step("license", "License", LicenseForm),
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


def save_step(s: Submission, step: Step, data: dict, user, request_id: str = "") -> Submission:
    """Persist one step. A submission in needs_fixes returns to draft first."""
    actor = human_actor(user)
    if State(s.state) == State.NEEDS_FIXES:
        s = services.transition(s, State.DRAFT, actor, request_id=request_id)
    if step.slug == "details":
        fields = {"metadata": {**s.metadata, **{k: data[k] for k in services.REQUIRED_METADATA}}}
    elif step.slug == "data":
        fields = {"data_reference": data["data_reference"]}
    else:
        fields = {"license": data["license"]}
    return services.edit(s, actor, request_id=request_id, **fields)


def submit(s: Submission, user, request_id: str = "") -> Submission:
    actor = human_actor(user)
    if State(s.state) == State.NEEDS_FIXES:
        s = services.transition(s, State.DRAFT, actor, request_id=request_id)
    s = services.transition(s, State.VALIDATING, actor, request_id=request_id)
    # shortcut: runs inline in the request. Move to the procrastinate worker (ADR 0013) before
    # large data is validated; the service is already idempotent and resumable.
    return validation.run_validation(s, request_id=request_id)
