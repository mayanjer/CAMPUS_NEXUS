from rest_framework import serializers

from campus_nexus.api.admin.serializers import AssociationRefSerializer, MemberRefSerializer, StaffRefSerializer
from campus_nexus.models import Feedback


class FeedbackRowSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    association = AssociationRefSerializer(read_only=True)
    member = MemberRefSerializer(read_only=True)
    responded_by = StaffRefSerializer(read_only=True)

    class Meta:
        model = Feedback
        fields = (
            "id",
            "category",
            "category_display",
            "subject",
            "message",
            "status",
            "status_display",
            "association",
            "member",
            "admin_response",
            "responded_by",
            "responded_at",
            "submitted_at",
            "updated_at",
        )


class FeedbackRespondSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Feedback.STATUS_CHOICES, required=False)
    admin_response = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide a status, a reply, or both.")
        return attrs
