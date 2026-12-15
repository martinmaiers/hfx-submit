from datetime import timedelta

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import exceptions, generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import tokens as token_services
from accounts.models import ApiToken, Profile
from accounts.services import actor_for_agent, actor_for_user
from submissions import jobs, permissions, services
from submissions.models import Submission
from submissions.states import EDITABLE, Actor, State

from . import idempotency
from .permissions import HasScope, IsHumanSession
from .serializers import (
    ApiTokenCreatedSerializer,
    ApiTokenCreateSerializer,
    ApiTokenSerializer,
    AuditEventSerializer,
    MeSerializer,
    SubmissionSerializer,
    SubmissionWriteSerializer,
    ValidationResultSerializer,
)

READ = token_services.SCOPE_SUBMISSIONS_READ
WRITE = token_services.SCOPE_SUBMISSIONS_WRITE
AUDIT = token_services.SCOPE_AUDIT_READ
IDEMPOTENCY_KEY = OpenApiParameter(
    "Idempotency-Key",
    str,
    OpenApiParameter.HEADER,
    required=False,
    description="Repeat the call with the same key to get the first response back.",
)


def actor_of(request) -> Actor:
    """Who is calling. A token is an agent acting for its owner; a session is a human."""
    try:
        if isinstance(request.auth, ApiToken):
            return actor_for_agent(request.user, f"token:{request.auth.pk}")
        return actor_for_user(request.user, human_session=True)
    except Profile.DoesNotExist:
        raise exceptions.PermissionDenied("Account has no profile.") from None


def request_id_of(request) -> str:
    return request.headers.get("X-Request-ID", "")[:100]


class MeView(APIView):
    """The authenticated user."""

    serializer_class = MeSerializer

    def get(self, request):
        return Response(MeSerializer(request.user).data)


class ScopedView:
    permission_classes = [IsAuthenticated, HasScope]
    required_scopes: dict[str, str] = {}


def _visible(request, pk) -> Submission:
    """404, not 403, for a submission the caller may not see."""
    return get_object_or_404(permissions.visible_submissions(actor_of(request)), pk=pk)


class SubmissionListCreate(ScopedView, generics.ListCreateAPIView):
    """List the caller's submissions, or create a draft."""

    serializer_class = SubmissionSerializer
    required_scopes = {"GET": READ, "POST": WRITE}

    def get_queryset(self):
        actor = actor_of(self.request)
        qs = permissions.visible_submissions(actor)
        if actor.type.value in ("researcher", "agent"):
            qs = qs.filter(owner=self.request.user)
        params = self.request.query_params
        if state := params.get("state"):
            if state not in State.values:
                raise exceptions.ValidationError({"state": ["Unknown state."]})
            qs = qs.filter(state=state)
        if (owner := params.get("owner")) and actor.type.value in ("curator", "administrator"):
            if not owner.isdigit():
                raise exceptions.ValidationError({"owner": ["Use a user id."]})
            qs = qs.filter(owner_id=int(owner))
        return qs

    @extend_schema(
        request=SubmissionWriteSerializer,
        responses={201: SubmissionSerializer},
        parameters=[IDEMPOTENCY_KEY],
    )
    def post(self, request):
        def handler():
            data = SubmissionWriteSerializer(data=request.data)
            data.is_valid(raise_exception=True)
            submission = services.create(
                request.user,
                actor_of(request),
                request_id=request_id_of(request),
                **data.validated_data,
            )
            return Response(SubmissionSerializer(submission).data, status=status.HTTP_201_CREATED)

        return idempotency.run(request, handler)


class SubmissionDetail(ScopedView, generics.GenericAPIView):
    serializer_class = SubmissionSerializer
    required_scopes = {"GET": READ, "PATCH": WRITE}

    def get(self, request, pk):
        return Response(SubmissionSerializer(_visible(request, pk)).data)

    @extend_schema(request=SubmissionWriteSerializer, responses={200: SubmissionSerializer})
    def patch(self, request, pk):
        """Edit content. Allowed only in `draft` and `needs_fixes`; any other state is a 409."""
        submission = _visible(request, pk)
        data = SubmissionWriteSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        if not data.validated_data:
            raise exceptions.ValidationError({"detail": ["Send at least one field."]})
        submission = services.edit(
            submission,
            actor_of(request),
            request_id=request_id_of(request),
            only_in=EDITABLE,  # the API edits drafts only; the web wizard may also reopen
            **data.validated_data,
        )
        return Response(SubmissionSerializer(submission).data)


class SubmissionSubmit(ScopedView, generics.GenericAPIView):
    """Move a draft (or a submission needing fixes) to validation. Safe to repeat."""

    serializer_class = SubmissionSerializer
    required_scopes = {"POST": WRITE}

    @extend_schema(
        request=None, responses={202: SubmissionSerializer}, parameters=[IDEMPOTENCY_KEY]
    )
    def post(self, request, pk):
        def handler():
            submission = _visible(request, pk)
            actor, rid = actor_of(request), request_id_of(request)
            if State(submission.state) == State.NEEDS_FIXES:
                submission = services.transition(submission, State.DRAFT, actor, request_id=rid)
            submission = services.transition(submission, State.VALIDATING, actor, request_id=rid)
            # Queued on PostgreSQL (ADR 0013); runs inline on the SQLite fallback.
            jobs.enqueue("validate", submission.pk, request_id=rid)
            submission = Submission.objects.get(pk=submission.pk)
            return Response(SubmissionSerializer(submission).data, status=status.HTTP_202_ACCEPTED)

        return idempotency.run(request, handler)


class SubmissionValidation(ScopedView, generics.GenericAPIView):
    serializer_class = ValidationResultSerializer
    required_scopes = {"GET": READ}

    def get(self, request, pk):
        s = _visible(request, pk)
        result = s.step_progress.get("validation") if isinstance(s.step_progress, dict) else None
        result = result or {}
        passed = result.get("ok")
        if passed is None and s.state == State.NEEDS_FIXES:
            passed = False
        body = {
            "state": s.state,
            "passed": passed,
            "issues": s.validation_issues if passed is False else result.get("errors", []),
            "warnings": result.get("warnings", []),
            "individual_level_data_detected": result.get("individual_level_data_detected", False),
            "individual_level_findings": result.get("individual_level_findings", []),
        }
        return Response(ValidationResultSerializer(body).data)


class SubmissionEvents(ScopedView, generics.ListAPIView):
    """The submission's audit log, read-only."""

    serializer_class = AuditEventSerializer
    required_scopes = {"GET": AUDIT}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Submission.objects.none()
        s = _visible(self.request, self.kwargs["pk"])
        if not permissions.can_view_audit_log(actor_of(self.request), s):
            raise exceptions.NotFound()
        return s.audit_events.all()


class TokenListCreate(generics.ListCreateAPIView):
    """Your API tokens. Human session only: an agent token cannot mint or list tokens."""

    permission_classes = [IsHumanSession]
    serializer_class = ApiTokenSerializer

    def get_queryset(self):
        return ApiToken.objects.filter(user=self.request.user)

    @extend_schema(request=ApiTokenCreateSerializer, responses={201: ApiTokenCreatedSerializer})
    def post(self, request):
        data = ApiTokenCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        token, secret = token_services.create_token(
            actor_of(request),
            request.user,
            name=v["name"],
            scopes=v["scopes"],
            lifetime=timedelta(days=v["lifetime_days"]),
            request_id=request_id_of(request),
        )
        body = ApiTokenCreatedSerializer(token).data
        body["secret"] = secret
        return Response(body, status=status.HTTP_201_CREATED)


class TokenRevoke(generics.GenericAPIView):
    permission_classes = [IsHumanSession]
    serializer_class = ApiTokenSerializer

    @extend_schema(request=None, responses={200: ApiTokenSerializer})
    def post(self, request, pk):
        token = get_object_or_404(ApiToken, pk=pk, user=request.user)
        token = token_services.revoke_token(
            actor_of(request), token, request_id=request_id_of(request)
        )
        return Response(ApiTokenSerializer(token).data)
