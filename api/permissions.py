from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission

from accounts.models import ApiToken


class IsHumanSession(BasePermission):
    """Only a browser session counts as a human. Agent tokens (R5) never pass.

    Use on the authorization endpoint. Services must enforce the same rule.
    """

    message = "This action requires a signed-in human session."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and isinstance(request.successful_authenticator, SessionAuthentication)
        )


class HasScope(BasePermission):
    """API tokens need the scope the view lists for the request method in `required_scopes`.

    Sessions are not scoped (the role rules in the services apply). A token on a method the
    view does not list is refused.
    """

    message = "The token lacks the required scope."

    def has_permission(self, request, view):
        token = request.auth if isinstance(request.auth, ApiToken) else None
        if token is None:
            return True
        needed = getattr(view, "required_scopes", {}).get(request.method)
        return needed is not None and needed in token.scopes
