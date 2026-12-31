from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from campus_nexus.api.admin.access import get_admin_access
from campus_nexus.api.admin.exceptions import raise_validation_error
from campus_nexus.api.admin.serializers import AssociationRefSerializer, PinnedAssociationMixin
from campus_nexus.models import Event


class EventRowSerializer(serializers.ModelSerializer):
    association = AssociationRefSerializer(read_only=True)

    class Meta:
        model = Event
        fields = ("id", "title", "description", "event_date", "venue", "association", "created_at")


class EventWriteSerializer(PinnedAssociationMixin, serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = ("title", "description", "event_date", "venue", "association")

    def validate(self, attrs):
        access = get_admin_access(self.context["request"])
        if access.association_id is not None:
            attrs["association"] = access.association

        event = self.instance
        association = attrs.get("association")
        if event and event.posted_by_id and association and association.pk != event.association_id:
            raise serializers.ValidationError(
                {"association": ["The association cannot be changed because a member of it posted this event."]}
            )
        return attrs

    def create(self, validated_data):
        return self.update(Event(), validated_data)

    def update(self, instance, validated_data):
        for field, value in validated_data.items():
            setattr(instance, field, value)
        try:
            # posted_by is nullable but not blank, so an event without a poster would fail its own validation.
            instance.full_clean(exclude=["posted_by"])
        except DjangoValidationError as exc:
            raise_validation_error(exc)
        instance.save()
        return instance
