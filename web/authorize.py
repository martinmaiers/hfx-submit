"""Researcher authorization page (issue #30, ADR 0012, docs/state-machine.md).

Shows the exact content the fingerprint covers and records the researcher's confirmations through
`submissions.services.authorize`. Only a logged-in owner reaches it (agents have no browser
session), and the service refuses anything but a human researcher session. Curator approval is
independent: either order completes the submission (ADR 0012).
"""

import json

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from submissions import hfx_metadata, services
from submissions.models import Submission
from submissions.states import Actor, ActorType, State


def _human(user) -> Actor:
    return Actor(ActorType.RESEARCHER, str(user.id), human_session=True)


class AuthorizeForm(forms.Form):
    fingerprint = forms.CharField(widget=forms.HiddenInput)
    confirm_authority = forms.BooleanField(
        label="I hold the authority to license this resource under the license shown above."
    )
    confirm_metadata = forms.BooleanField(
        label="I permit SIP to index and publicly display the descriptive metadata shown above."
    )
    confirm_publication = forms.BooleanField(
        label="I authorize archiving and publication of this exact content. "
        "Publishing to Zenodo cannot be undone."
    )


def _license_info(spdx_id):
    name, url, note = hfx_metadata.LICENSES.get(spdx_id, (spdx_id, "", ""))
    return {"id": spdx_id, "name": name, "url": url, "note": note}


def _context(s, form):
    return {
        "submission": s,
        "form": form,
        "fingerprint": s.fingerprint(),
        "license": _license_info(s.license),
        "metadata_json": json.dumps(s.metadata, indent=2, sort_keys=True),
        "files": s.data_hashes,
        "authorizable": s.state == State.READY_FOR_REVIEW,
        "authorized": bool(s.authorized_by_id) and s.authorized_fingerprint == s.fingerprint(),
        "approved": bool(s.approved_by_id) and s.approved_fingerprint == s.fingerprint(),
    }


@login_required
@require_http_methods(["GET", "POST"])
def authorize(request, pk):
    # Owner-only: another user's submission is a 404 so ids do not leak.
    s = get_object_or_404(Submission, pk=pk, owner=request.user)
    if request.method == "GET":
        form = AuthorizeForm(initial={"fingerprint": s.fingerprint()})
        return render(request, "web/authorize/authorize.html", _context(s, form))

    form = AuthorizeForm(request.POST)
    status = 422
    if form.is_valid():
        if form.cleaned_data["fingerprint"] != s.fingerprint():
            form.add_error(None, "The submission changed since you opened this page. Review again.")
            status = 409
        elif s.license not in settings.WIZARD_LICENSES:
            form.add_error(None, "The license is not one of the offered licenses.")
            status = 409
        else:
            try:
                services.authorize(
                    s,
                    _human(request.user),
                    license=s.license,
                    consents={
                        "licensing_authority": True,
                        "metadata_display": True,
                        "publication": True,
                    },
                    request_id=request.headers.get("X-Request-ID", ""),
                )
            except services.NotPermitted:
                raise PermissionDenied from None
            except services.TransitionError as exc:
                form.add_error(None, str(exc))
                status = 409
            else:
                return redirect("authorize", pk=s.pk)
    form.data = form.data.copy()
    form.data["fingerprint"] = s.fingerprint()
    return render(request, "web/authorize/authorize.html", _context(s, form), status=status)
