"""Read-only references shared by the admin domains, and association pinning."""

from rest_framework import serializers

from campus_nexus.api.admin.access import get_admin_access


class NamedRefSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)


class AssociationRefSerializer(NamedRefSerializer):
    pass


class StaffRefSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    full_name = serializers.SerializerMethodField()

    def get_full_name(self, obj) -> str:
        return obj.get_full_name() or obj.get_username()


class MemberRefSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    full_name = serializers.CharField(read_only=True)
    registration_number = serializers.CharField(read_only=True, allow_null=True)
    email = serializers.EmailField(read_only=True)


class PinnedAssociationMixin:
    """Drop the pinned fields for association admins, so submitted values are ignored.

    The serializer using this mixin sets the caller's own association itself.
    """

    pinned_fields = ("association",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if get_admin_access(self.context["request"]).association_id is not None:
            for field_name in self.pinned_fields:
                self.fields.pop(field_name, None)
