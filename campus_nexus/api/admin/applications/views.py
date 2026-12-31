from django.db import transaction
from rest_framework import generics
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from campus_nexus.api.admin.applications.serializers import ApplicationRejectSerializer, ApplicationRowSerializer
from campus_nexus.api.admin.exceptions import AdminConflict
from campus_nexus.api.admin.mixins import AdminAPIMixin, AdminListMixin
from campus_nexus.api.admin.permissions import admin_permission
from campus_nexus.api.admin.scoping import filter_by_association, filter_by_choice, scope_to_association
from campus_nexus.models import MembershipApplication
from campus_nexus.services.membership_application import (
    MembershipApplicationError,
    approve_membership_application,
    reject_membership_application,
)


def applications_queryset():
    return MembershipApplication.objects.select_related("member", "association", "reviewed_by")


class AdminApplicationListView(AdminListMixin, generics.ListAPIView):
    serializer_class = ApplicationRowSerializer
    permission_classes = (admin_permission("applications.view"),)
    search_fields = (
        "member__first_name",
        "member__last_name",
        "member__registration_number",
        "member__email",
        "association__name",
    )
    ordering_fields = ("applied_at", "reviewed_at")
    ordering = ("-applied_at",)

    def get_queryset(self):
        queryset = filter_by_association(applications_queryset(), self.request)
        return filter_by_choice(queryset, self.request, "status", MembershipApplication.STATUS_CHOICES)


class ApplicationActionView(AdminAPIMixin, APIView):
    permission_classes = (admin_permission("applications.review"),)

    def application_response(self, identifier):
        application = applications_queryset().get(pk=identifier)
        return Response(ApplicationRowSerializer(application, context={"request": self.request}).data)


class AdminApplicationApproveView(ApplicationActionView):
    def post(self, request, identifier):
        try:
            with transaction.atomic():
                application = get_object_or_404(
                    scope_to_association(MembershipApplication.objects.select_for_update(), self.access),
                    pk=identifier,
                )
                # The service silently returns for already approved applications.
                if application.status != MembershipApplication.STATUS_PENDING_APPROVAL:
                    raise AdminConflict("Only pending applications can be approved.", "invalid_application_transition")
                approve_membership_application(application=application, reviewed_by=request.user)
        except MembershipApplicationError as exc:
            raise AdminConflict(exc.message, exc.code) from exc
        return self.application_response(identifier)


class AdminApplicationRejectView(ApplicationActionView):
    def post(self, request, identifier):
        application = get_object_or_404(
            scope_to_association(MembershipApplication.objects.all(), self.access),
            pk=identifier,
        )
        serializer = ApplicationRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            reject_membership_application(
                application=application,
                reviewed_by=request.user,
                reason=serializer.validated_data["reason"],
            )
        except MembershipApplicationError as exc:
            raise AdminConflict(exc.message, exc.code) from exc
        return self.application_response(identifier)
