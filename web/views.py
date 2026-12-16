import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from accounts.services import actor_for_user
from submissions import services
from submissions.hfx_metadata import build_document
from submissions.models import Submission

from . import wizard


def _own(request, pk) -> Submission:
    # Owner-only: another user's submission is a 404, not a 403, so ids do not leak.
    return get_object_or_404(Submission, pk=pk, owner=request.user)


def _step(slug):
    step = wizard.BY_SLUG.get(slug)
    if step is None:
        raise Http404
    return step


def _context(s, step, form):
    return {
        "document": json.dumps(build_document(s), indent=2) if step.slug == "review" else "",
        "submission": s,
        "step": step,
        "form": form,
        "editable": wizard.is_editable(s),
        "steps": [
            {
                "step": st,
                "complete": st.complete(s),
                "reachable": wizard.can_reach(s, st),
                "current": st == step,
            }
            for st in wizard.STEPS
        ],
    }


def _render(request, s, step, form, status=200):
    # HTMX requests get the fragment, full navigation gets the page. Same URL either way.
    template = "web/_wizard.html" if request.htmx else "web/wizard.html"
    resp = render(request, template, _context(s, step, form), status=status)
    resp["Vary"] = "HX-Request"
    return resp


@login_required
@require_POST
def start(request):
    try:
        s = wizard.create_draft(request.user, request.headers.get("X-Request-ID", ""))
    except services.NotPermitted:
        raise PermissionDenied from None
    return redirect("wizard", pk=s.pk, slug=wizard.STEPS[0].slug)


@login_required
def resume(request, pk):
    s = _own(request, pk)
    return redirect("wizard", pk=s.pk, slug=wizard.first_incomplete(s).slug)


@login_required
@require_http_methods(["GET", "POST"])
def wizard_step(request, pk, slug):
    s = _own(request, pk)
    step = _step(slug)
    if not wizard.can_reach(s, step):
        return redirect("wizard", pk=s.pk, slug=wizard.first_incomplete(s).slug)
    can_edit = wizard.is_editable(s)

    if request.method == "GET":
        return _render(request, s, step, step.form(initial=step.initial(s)))

    if not can_edit:
        return _render(request, s, step, step.form(initial=step.initial(s)), status=409)
    form = step.form(request.POST)
    if not form.is_valid():
        return _render(request, s, step, form, status=422)

    try:
        if step.slug == "review":
            wizard.submit(s, request.user, request.headers.get("X-Request-ID", ""))
            return _redirect(request, reverse("wizard-done", args=[s.pk]))
        s = wizard.save_step(s, form, request.user)
    except services.TransitionError as exc:
        form.add_error(None, str(exc))
        return _render(request, s, step, form, status=409)
    nxt = wizard.STEPS[wizard.STEPS.index(step) + 1]
    return _redirect(request, reverse("wizard", args=[s.pk, nxt.slug]))


def _redirect(request, url):
    """HTMX follows a 302 with XHR, which would swap a full page into the fragment target."""
    if request.htmx:
        resp = render(request, "web/_empty.html")
        resp["HX-Location"] = url
        return resp
    return redirect(url)


@login_required
def done(request, pk):
    return render(request, "web/done.html", {"submission": _own(request, pk)})


@login_required
def my_submissions(request):
    items = Submission.objects.filter(owner=request.user).order_by("-updated_at")
    return render(request, "web/my_submissions.html", {"submissions": items})


@login_required
@require_http_methods(["GET", "POST"])
def zenodo_connection(request):
    """Paste, replace or delete the Zenodo token. The token is never rendered back or logged."""
    # Imported here because accounts.zenodo needs `cryptography`, which pyproject does not list
    # yet. Importing at module level would break every web page where it is missing.
    from accounts import zenodo

    if request.method == "POST":
        actor = actor_for_user(request.user, human_session=True)
        if request.POST.get("action") == "disconnect":
            was_oauth = zenodo.status(request.user).get("oauth", False)
            zenodo.disconnect(request.user, actor)
            if was_oauth:
                messages.success(
                    request,
                    "Zenodo disconnected and the stored tokens deleted. To end Zenodo's side too, "
                    "remove HFX Submit under Authorized applications on Zenodo.",
                )
            else:
                messages.success(
                    request, "Zenodo connection removed. Revoke the token at zenodo.org."
                )
        else:
            try:
                zenodo.connect(request.user, actor, request.POST.get("token", ""))
            except zenodo.InvalidToken:
                messages.error(request, "That does not look like a valid Zenodo token.")
                return render(request, "web/zenodo.html", _zenodo_context(request), status=422)
            messages.success(request, "Zenodo connected. The token is stored encrypted.")
        return redirect("zenodo-connection")
    return render(request, "web/zenodo.html", _zenodo_context(request))


def _zenodo_context(request):
    from accounts import zenodo

    target = zenodo.configured_target()
    host = "sandbox.zenodo.org" if target == "sandbox" else "zenodo.org"
    return {
        "zenodo": zenodo.status(request.user),
        "target": target,
        "oauth_available": zenodo.oauth_available(),
        "token_url": f"https://{host}/account/settings/applications/",
    }
