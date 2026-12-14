import secrets

from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from integrations import orcid

from . import services
from .forms import OnboardingForm

STATE_KEY = "orcid_state"


@require_GET
def orcid_login(request):
    state = secrets.token_urlsafe(32)
    request.session[STATE_KEY] = state
    return redirect(orcid.get_client().authorize_url(state))


@require_GET
def orcid_callback(request):
    expected = request.session.pop(STATE_KEY, None)
    state = request.GET.get("state", "")
    code = request.GET.get("code", "")
    if not expected or not secrets.compare_digest(expected, state) or not code:
        return HttpResponseBadRequest("Invalid ORCID login response")
    try:
        identity = orcid.get_client().exchange_code(code)
    except orcid.OrcidError:
        return HttpResponseBadRequest("ORCID login failed")
    user, _ = services.get_or_create_user(identity)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    if not user.profile.onboarded:
        return redirect("onboarding")
    return redirect("home")


@login_required
def onboarding(request):
    profile = request.user.profile
    form = OnboardingForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        services.complete_onboarding(
            profile, form.cleaned_data["display_name"], form.cleaned_data["email"]
        )
        return redirect("home")
    return render(request, "accounts/onboarding.html", {"form": form, "orcid": profile.orcid})


@login_required
def home(request):
    return render(request, "accounts/home.html", {"profile": request.user.profile})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("login")


def login_page(request):
    return render(request, "accounts/login.html")
