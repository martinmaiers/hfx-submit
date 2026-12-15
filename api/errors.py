"""Error envelope: {"error": {"code", "message", "details"}} with stable codes."""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import exceptions
from rest_framework.views import exception_handler as drf_exception_handler

from submissions import services

CODES = {
    exceptions.ValidationError: "validation_error",
    exceptions.ParseError: "parse_error",
    exceptions.NotAuthenticated: "not_authenticated",
    exceptions.AuthenticationFailed: "authentication_failed",
    exceptions.PermissionDenied: "permission_denied",
    exceptions.NotFound: "not_found",
    exceptions.MethodNotAllowed: "method_not_allowed",
    exceptions.NotAcceptable: "not_acceptable",
    exceptions.UnsupportedMediaType: "unsupported_media_type",
    exceptions.Throttled: "throttled",
}


EXTRA_CODES = frozenset(
    {"invalid_transition", "guard_failed", "idempotency_key_reused", "idempotency_in_progress"}
)


def error_code(exc):
    if isinstance(exc, exceptions.APIException) and exc.default_code in EXTRA_CODES:
        return exc.default_code
    for cls, code in CODES.items():
        if isinstance(exc, cls):
            return code
    return "error"


class Conflict(exceptions.APIException):
    status_code = 409
    default_code = "invalid_transition"
    default_detail = "The submission is not in a state that allows this."


class GuardFailed(exceptions.APIException):
    status_code = 422
    default_code = "guard_failed"
    default_detail = "A precondition for this action is not met."


def _translate(exc):
    """Map service exceptions to API errors so every endpoint answers the same way."""
    if isinstance(exc, services.InvalidTransition):
        return Conflict(str(exc))
    if isinstance(exc, services.GuardFailed):
        return GuardFailed(str(exc))
    if isinstance(exc, services.NotPermitted | DjangoPermissionDenied):
        return exceptions.PermissionDenied(str(exc) or None)
    if isinstance(exc, DjangoValidationError):
        return exceptions.ValidationError({"detail": exc.messages})
    return exc


def exception_handler(exc, context):
    exc = _translate(exc)
    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # unhandled errors stay a plain 500; never leak internals
    details = None
    message = str(getattr(exc, "default_detail", "Request failed."))
    if isinstance(exc, exceptions.ValidationError):
        details = response.data
        message = "Invalid input."
    elif isinstance(exc, exceptions.APIException):
        message = str(exc.detail)
    response.data = {"error": {"code": error_code(exc), "message": message, "details": details}}
    return response
