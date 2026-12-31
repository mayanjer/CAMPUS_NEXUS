from rest_framework import serializers

from campus_nexus.api.admin.serializers import AssociationRefSerializer, MemberRefSerializer, StaffRefSerializer
from campus_nexus.models import MembershipApplication


class ApplicationRowSerializer(serializers.ModelSerializer):
    member = MemberRefSerializer(read_only=True)
    association = AssociationRefSerializer(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    reviewed_by = StaffRefSerializer(read_only=True)

    class Meta:
        model = MembershipApplication
        fields = (
            "id",
            "member",
            "association",
            "status",
            "status_display",
            "applied_at",
            "reviewed_at",
            "reviewed_by",
            "rejection_reason",
        )


class ApplicationRejectSerializer(serializers.Serializer):
    reason = serializers.CharField()
