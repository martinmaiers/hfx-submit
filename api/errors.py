"""Error envelope: {"error": {"code", "message", "details"}} with stable codes."""

from rest_framework import exceptions
from rest_framework.views import exception_handler as drf_exception_handler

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


def error_code(exc):
    for cls, code in CODES.items():
        if isinstance(exc, cls):
            return code
    return "error"


def exception_handler(exc, context):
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
