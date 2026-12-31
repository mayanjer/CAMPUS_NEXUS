from rest_framework import serializers

from campus_nexus.api.admin.serializers import NamedRefSerializer
from campus_nexus.models import Association
from campus_nexus.services.member_portal_finance import decimal_string
from campus_nexus.services.membership_eligibility import association_membership_category


class AssociationRowSerializer(serializers.ModelSerializer):
    association_type = serializers.SerializerMethodField()
    faculty = NamedRefSerializer(read_only=True)
    member_count = serializers.IntegerField(read_only=True)
    upcoming_event_count = serializers.IntegerField(read_only=True)
    membership_fee = serializers.SerializerMethodField()

    class Meta:
        model = Association
        fields = (
            "id",
            "name",
            "association_type",
            "faculty",
            "member_count",
            "upcoming_event_count",
            "membership_fee",
        )

    def get_association_type(self, obj):
        return association_membership_category(obj)

    def get_membership_fee(self, obj):
        return None if obj.membership_fee is None else decimal_string(obj.membership_fee)
