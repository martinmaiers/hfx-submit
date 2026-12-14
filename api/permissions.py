from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission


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
