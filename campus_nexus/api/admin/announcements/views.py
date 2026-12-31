from django.db import transaction
from rest_framework import generics, status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from campus_nexus.api.admin.access import ROLE_DEAN
from campus_nexus.api.admin.announcements.serializers import AnnouncementRowSerializer, AnnouncementWriteSerializer
from campus_nexus.api.admin.mixins import AdminAPIMixin, AdminListMixin
from campus_nexus.api.admin.permissions import admin_permission
from campus_nexus.api.admin.scoping import filter_by_association, scope_to_association
from campus_nexus.models import Announcement
from campus_nexus.services.audit import record_audit_event


def visible_announcements(access):
    queryset = Announcement.objects.all()
    if access.role == ROLE_DEAN:
        return queryset.filter(is_published=True)
    if access.association_id is not None:
        # Announcements for other audiences can also carry an association.
        return scope_to_association(queryset, access).filter(audience="association")
    return queryset


def with_announcement_relations(queryset):
    return queryset.select_related("association", "faculty", "posted_by")


class AdminAnnouncementListCreateView(AdminListMixin, generics.ListCreateAPIView):
    serializer_class = AnnouncementRowSerializer
    permission_classes = (admin_permission("announcements.view", "announcements.manage"),)
    search_fields = ("title", "message")
    ordering_fields = ("created_at", "title")
    ordering = ("-created_at",)

    def get_queryset(self):
        return filter_by_association(with_announcement_relations(visible_announcements(self.access)), self.request)

    def create(self, request, *args, **kwargs):
        serializer = AnnouncementWriteSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            announcement = serializer.save(posted_by=request.user)
            record_audit_event(actor=request.user, action="announcement_created", obj=announcement)
        return Response(self.get_serializer(announcement).data, status=status.HTTP_201_CREATED)


class AdminAnnouncementDetailView(AdminAPIMixin, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = AnnouncementRowSerializer
    permission_classes = (admin_permission("announcements.view", "announcements.manage"),)

    def get_queryset(self):
        return with_announcement_relations(visible_announcements(self.access))

    def get_locked_announcement(self):
        return get_object_or_404(
            visible_announcements(self.access).select_for_update(),
            pk=self.kwargs["identifier"],
        )

    def update(self, request, *args, **kwargs):
        with transaction.atomic():
            serializer = AnnouncementWriteSerializer(
                self.get_locked_announcement(),
                data=request.data,
                partial=kwargs.get("partial", False),
                context=self.get_serializer_context(),
            )
            serializer.is_valid(raise_exception=True)
            announcement = serializer.save()
            record_audit_event(actor=request.user, action="announcement_updated", obj=announcement)
        return Response(self.get_serializer(announcement).data)

    def destroy(self, request, *args, **kwargs):
        with transaction.atomic():
            announcement = self.get_locked_announcement()
            record_audit_event(actor=request.user, action="announcement_deleted", obj=announcement)
            announcement.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
