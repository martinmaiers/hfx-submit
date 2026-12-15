"""Idempotency-Key support for POSTs (docs/api-design.md).

The first request with a key runs and its response is stored. A repeat with the same key and
the same request replays that response. The same key on a different request is a 422. A repeat
while the first is still running is a 409. Keys are per user. Never use this on a response that
carries a secret.
"""

import hashlib
import re

from django.db import IntegrityError, transaction
from rest_framework import exceptions, status
from rest_framework.response import Response

from .models import IdempotencyRecord

KEY_RE = re.compile(r"^[\x21-\x7e]{1,255}$")  # printable ASCII, no spaces


class IdempotencyKeyReused(exceptions.APIException):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_code = "idempotency_key_reused"
    default_detail = "This Idempotency-Key was used with a different request."


class IdempotencyInProgress(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "idempotency_in_progress"
    default_detail = "A request with this Idempotency-Key is still running."


def run(request, handler):
    """Call `handler()` once per (user, Idempotency-Key). Without the header, just call it."""
    key = request.headers.get("Idempotency-Key")
    if key is None:
        return handler()
    if not KEY_RE.match(key):
        raise exceptions.ValidationError({"Idempotency-Key": ["Use 1-255 printable characters."]})
    digest = hashlib.sha256(
        b"\0".join([request.method.encode(), request.path.encode(), request.body or b""])
    ).hexdigest()
    try:
        with transaction.atomic():
            record = IdempotencyRecord.objects.create(
                user=request.user, key=key, request_hash=digest
            )
    except IntegrityError:
        record = IdempotencyRecord.objects.get(user=request.user, key=key)
        if record.request_hash != digest:
            raise IdempotencyKeyReused() from None
        if record.status_code is None:
            raise IdempotencyInProgress() from None
        response = Response(record.response_body, status=record.status_code)
        response["Idempotent-Replayed"] = "true"
        return response
    try:
        response = handler()
    except BaseException:
        # Failed calls are not stored, so a retry with the same key runs again.
        record.delete()
        raise
    record.status_code = response.status_code
    record.response_body = response.data
    record.save(update_fields=["status_code", "response_body"])
    return response
