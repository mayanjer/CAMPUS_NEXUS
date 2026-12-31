from rest_framework import serializers

from campus_nexus.api.admin.serializers import AssociationRefSerializer, NamedRefSerializer
from campus_nexus.models import Member, Membership


class MemberMembershipSerializer(serializers.ModelSerializer):
    association = AssociationRefSerializer(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Membership
        fields = ("id", "association", "status", "status_display")


class MemberMembershipDetailSerializer(MemberMembershipSerializer):
    class Meta(MemberMembershipSerializer.Meta):
        fields = MemberMembershipSerializer.Meta.fields + ("joined_at",)


class MemberRowSerializer(serializers.ModelSerializer):
    member_type_display = serializers.CharField(source="get_member_type_display", read_only=True)
    course = NamedRefSerializer(read_only=True)
    faculty = serializers.SerializerMethodField()
    memberships = MemberMembershipSerializer(many=True, read_only=True)

    class Meta:
        model = Member
        fields = (
            "id",
            "first_name",
            "last_name",
            "full_name",
            "email",
            "registration_number",
            "member_type",
            "member_type_display",
            "course",
            "faculty",
            "memberships",
        )

    def get_faculty(self, obj):
        faculty = obj.faculty or (obj.course.faculty if obj.course else None)
        return NamedRefSerializer(faculty).data if faculty else None


class MemberDetailSerializer(MemberRowSerializer):
    memberships = MemberMembershipDetailSerializer(many=True, read_only=True)

    class Meta(MemberRowSerializer.Meta):
        fields = MemberRowSerializer.Meta.fields + ("phone", "nationality", "photo", "created_at")
