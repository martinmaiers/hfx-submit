"""Zenodo OAuth views (issue #23): start the flow, and receive Zenodo's redirect.

The flow is the authorization code grant with a one-time `state` kept in the researcher's
session. The state is bound to the signed-in account, to the Zenodo target and to a time limit, so
a callback cannot be replayed, completed by another account, or finished after the deployment
switched targets. Tokens are never put in a URL, a message, a log line or an audit event.
"""

import secrets
import time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_POST

from integrations.zenodo_oauth import ZenodoOAuthError
from submissions.states import ActorType

from . import zenodo
from .services import actor_for_user

STATE_KEY = "zenodo_oauth"
STATE_TTL_SECONDS = 600


def _researcher_actor(request):
    actor = actor_for_user(request.user, human_session=True)
    if actor.type != ActorType.RESEARCHER:
        raise PermissionDenied("only researchers connect Zenodo")
    return actor


@login_required
@require_POST
def zenodo_authorize(request):
    """Start the flow. POST only, so a link on another site cannot start it for the researcher."""
    _researcher_actor(request)
    if not zenodo.oauth_available():
        messages.error(request, "Zenodo sign-in is not set up on this server. Paste a token.")
        return redirect("zenodo-connection")
    state = secrets.token_urlsafe(32)
    request.session[STATE_KEY] = {
        "state": state,
        "user": request.user.pk,
        "target": zenodo.configured_target(),
        "at": time.time(),
    }
    return redirect(zenodo.oauth_client().authorize_url(state))


def _state_is_valid(request, pending) -> bool:
    given = request.GET.get("state", "")
    return bool(
        isinstance(pending, dict)
        and given
        and pending.get("user") == request.user.pk
        and pending.get("target") == zenodo.configured_target()
        and time.time() - float(pending.get("at", 0)) <= STATE_TTL_SECONDS
        and secrets.compare_digest(str(pending.get("state", "")), given)
    )


@login_required
@require_GET
def zenodo_callback(request):
    """Zenodo redirects the researcher here with `code` and `state`, or with `error`."""
    actor = _researcher_actor(request)
    pending = request.session.pop(STATE_KEY, None)  # one use, whatever the outcome
    if not _state_is_valid(request, pending):
        zenodo.record_oauth_event(request.user, actor, "oauth_state_rejected")
        return HttpResponseBadRequest(
            "Invalid or expired Zenodo authorization. Start again from the Zenodo connection page."
        )
    if request.GET.get("error"):
        # The researcher said no, or Zenodo refused. Nothing is stored.
        zenodo.record_oauth_event(request.user, actor, "oauth_denied")
        messages.warning(request, "Zenodo was not connected: the authorization was not granted.")
        return redirect("zenodo-connection")
    code = request.GET.get("code", "")
    if not code:
        return HttpResponseBadRequest("Zenodo did not return an authorization code.")
    try:
        tokens = zenodo.oauth_client().exchange_code(code)
    except ZenodoOAuthError as exc:
        zenodo.record_oauth_event(request.user, actor, "oauth_failed", error=exc.code or "error")
        messages.error(request, f"Zenodo was not connected: {exc}.")
        return redirect("zenodo-connection")
    zenodo.connect_oauth(request.user, actor, tokens)
    messages.success(
        request,
        "Zenodo connected. Nothing is published until you authorize each submission.",
    )
    return redirect("zenodo-connection")
