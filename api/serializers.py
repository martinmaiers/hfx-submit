from django.contrib.auth import get_user_model
from rest_framework import serializers


class MeSerializer(serializers.ModelSerializer):
    class Meta:
        model = get_user_model()
        fields = ["id", "username"]
        read_only_fields = fields


from accounts import tokens as token_services  # noqa: E402
from accounts.models import ApiToken  # noqa: E402
from submissions.audit import AuditEvent  # noqa: E402
from submissions.models import Submission  # noqa: E402
from submissions.states import State  # noqa: E402

_NEXT_ACTIONS = {
    State.DRAFT: ["update", "submit", "withdraw"],
    State.NEEDS_FIXES: ["update", "submit", "withdraw"],
    State.READY_FOR_REVIEW: ["await_curator_approval", "await_researcher_authorization"],
}


class SubmissionSerializer(serializers.ModelSerializer):
    next_actions = serializers.SerializerMethodField()

    class Meta:
        model = Submission
        fields = [
            "id",
            "state",
            "metadata",
            "data_reference",
            "license",
            "next_actions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_next_actions(self, obj) -> list[str]:
        # Authorization and approval are human steps and are never an agent action (ADR 0012).
        return _NEXT_ACTIONS.get(State(obj.state), [])


class SubmissionWriteSerializer(serializers.Serializer):
    """Fields an owner may set. `partial=True` for PATCH."""

    metadata = serializers.DictField(required=False)
    data_reference = serializers.URLField(required=False, allow_blank=True, max_length=2000)
    license = serializers.CharField(required=False, allow_blank=True, max_length=100)


class ValidationResultSerializer(serializers.Serializer):
    state = serializers.CharField()
    passed = serializers.BooleanField(
        allow_null=True, help_text="Null until validation has finished."
    )
    issues = serializers.ListField(child=serializers.CharField())
    warnings = serializers.ListField(child=serializers.CharField())
    individual_level_data_detected = serializers.BooleanField()
    individual_level_findings = serializers.ListField(child=serializers.DictField())


class AuditEventSerializer(serializers.ModelSerializer):
    from_state = serializers.CharField(read_only=True)
    to_state = serializers.CharField(read_only=True)

    class Meta:
        model = AuditEvent
        fields = [
            "id",
            "timestamp",
            "actor_type",
            "actor_id",
            "action",
            "from_state",
            "to_state",
            "fingerprint",
            "details",
            "request_id",
        ]
        read_only_fields = fields


class ApiTokenSerializer(serializers.ModelSerializer):
    class Meta:
        model = ApiToken
        fields = [
            "id",
            "name",
            "prefix",
            "scopes",
            "created_at",
            "expires_at",
            "revoked_at",
            "last_used_at",
        ]
        read_only_fields = fields


class ApiTokenCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    scopes = serializers.ListField(
        child=serializers.ChoiceField(choices=token_services.SCOPES), min_length=1
    )
    lifetime_days = serializers.IntegerField(required=False, min_value=1, max_value=365, default=90)


class ApiTokenCreatedSerializer(ApiTokenSerializer):
    """Returned once, on creation. The secret is never stored or shown again."""

    secret = serializers.CharField(read_only=True)

    class Meta(ApiTokenSerializer.Meta):
        fields = [*ApiTokenSerializer.Meta.fields, "secret"]
        read_only_fields = fields
