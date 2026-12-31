from django.db import transaction
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from campus_nexus.api.admin.events.serializers import EventRowSerializer, EventWriteSerializer
from campus_nexus.api.admin.mixins import AdminAPIMixin, AdminListMixin
from campus_nexus.api.admin.permissions import admin_permission
from campus_nexus.api.admin.scoping import filter_by_association, scope_to_association
from campus_nexus.models import Event
from campus_nexus.services.audit import record_audit_event


def events_queryset():
    return Event.objects.select_related("association")


class AdminEventListCreateView(AdminListMixin, generics.ListCreateAPIView):
    serializer_class = EventRowSerializer
    permission_classes = (admin_permission("events.view", "events.manage"),)
    search_fields = ("title", "venue", "description")
    ordering_fields = ("event_date", "created_at", "title")

    @property
    def ordering(self):
        return ("event_date",) if self.request.query_params.get("when") == "upcoming" else ("-event_date",)

    def get_queryset(self):
        queryset = filter_by_association(events_queryset(), self.request)
        when = self.request.query_params.get("when") or "all"
        if when == "all":
            return queryset
        if when == "upcoming":
            return queryset.filter(event_date__gte=timezone.now())
        if when == "past":
            return queryset.filter(event_date__lt=timezone.now())
        return queryset.none()

    def create(self, request, *args, **kwargs):
        serializer = EventWriteSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            event = serializer.save()
            record_audit_event(actor=request.user, action="event_created", obj=event)
        return Response(self.get_serializer(event).data, status=status.HTTP_201_CREATED)


class AdminEventDetailView(AdminAPIMixin, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = EventRowSerializer
    permission_classes = (admin_permission("events.view", "events.manage"),)

    def get_queryset(self):
        return scope_to_association(events_queryset(), self.access)

    def get_locked_event(self):
        return get_object_or_404(
            scope_to_association(Event.objects.select_for_update(), self.access),
            pk=self.kwargs["identifier"],
        )

    def update(self, request, *args, **kwargs):
        with transaction.atomic():
            serializer = EventWriteSerializer(
                self.get_locked_event(),
                data=request.data,
                partial=kwargs.get("partial", False),
                context=self.get_serializer_context(),
            )
            serializer.is_valid(raise_exception=True)
            event = serializer.save()
            record_audit_event(actor=request.user, action="event_updated", obj=event)
        return Response(self.get_serializer(event).data)

    def destroy(self, request, *args, **kwargs):
        with transaction.atomic():
            event = self.get_locked_event()
            record_audit_event(actor=request.user, action="event_deleted", obj=event)
            event.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
