from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.fields import empty

from campus_nexus.api.admin.access import get_admin_access
from campus_nexus.api.admin.exceptions import raise_validation_error
from campus_nexus.api.admin.serializers import (
    AssociationRefSerializer,
    NamedRefSerializer,
    PinnedAssociationMixin,
    StaffRefSerializer,
)
from campus_nexus.models import Announcement


class AnnouncementRowSerializer(serializers.ModelSerializer):
    audience_display = serializers.CharField(source="get_audience_display", read_only=True)
    association = AssociationRefSerializer(read_only=True)
    faculty = NamedRefSerializer(read_only=True)
    posted_by = StaffRefSerializer(read_only=True)

    class Meta:
        model = Announcement
        fields = (
            "id",
            "title",
            "message",
            "audience",
            "audience_display",
            "association",
            "faculty",
            "is_published",
            "created_at",
            "posted_by",
        )


class PublishedField(serializers.BooleanField):
    """Treat a field missing from form data as not supplied; DRF would read it as False."""

    default_empty_html = empty


class AnnouncementWriteSerializer(PinnedAssociationMixin, serializers.ModelSerializer):
    pinned_fields = ("audience", "association")
    is_published = PublishedField(required=False)

    class Meta:
        model = Announcement
        fields = ("title", "message", "audience", "association", "is_published")
        extra_kwargs = {"audience": {"required": True}}

    def validate_audience(self, value):
        # The API has no faculty field, so this audience can only be kept, not chosen.
        if value == "faculty" and (self.instance is None or self.instance.audience != "faculty"):
            self.fields["audience"].fail("invalid_choice", input=value)
        return value

    def validate(self, attrs):
        access = get_admin_access(self.context["request"])
        if access.association_id is not None:
            attrs["audience"] = "association"
            attrs["association"] = access.association

        announcement = self.instance
        audience = attrs["audience"] if "audience" in attrs else announcement.audience
        if audience == "association":
            association = attrs["association"] if "association" in attrs else getattr(announcement, "association", None)
            if association is None:
                raise serializers.ValidationError({"association": ["Select an association for this audience."]})
        else:
            attrs["association"] = None
        if audience != "faculty":
            attrs["faculty"] = None
        return attrs

    def create(self, validated_data):
        return self.update(Announcement(), validated_data)

    def update(self, instance, validated_data):
        for field, value in validated_data.items():
            setattr(instance, field, value)
        try:
            instance.full_clean()
        except DjangoValidationError as exc:
            raise_validation_error(exc)
        instance.save()
        return instance
