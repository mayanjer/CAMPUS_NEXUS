from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import generics
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from campus_nexus.api.admin.exceptions import raise_validation_error
from campus_nexus.api.admin.feedback.serializers import FeedbackRespondSerializer, FeedbackRowSerializer
from campus_nexus.api.admin.mixins import AdminAPIMixin, AdminListMixin
from campus_nexus.api.admin.permissions import admin_permission
from campus_nexus.api.admin.scoping import filter_by_association, filter_by_choice, scope_to_association
from campus_nexus.models import Feedback
from campus_nexus.services.member_feedback import apply_admin_feedback_update


def feedback_queryset():
    return Feedback.objects.select_related("association", "member", "responded_by")


class AdminFeedbackListView(AdminListMixin, generics.ListAPIView):
    serializer_class = FeedbackRowSerializer
    permission_classes = (admin_permission("feedback.view"),)
    search_fields = (
        "subject",
        "message",
        "member__first_name",
        "member__last_name",
        "member__registration_number",
        "member__email",
    )
    ordering_fields = ("submitted_at", "updated_at")
    ordering = ("-submitted_at",)

    def get_queryset(self):
        queryset = filter_by_association(feedback_queryset(), self.request)
        return filter_by_choice(queryset, self.request, "status", Feedback.STATUS_CHOICES)


class AdminFeedbackDetailView(AdminAPIMixin, generics.RetrieveAPIView):
    serializer_class = FeedbackRowSerializer
    permission_classes = (admin_permission("feedback.view"),)

    def get_queryset(self):
        return scope_to_association(feedback_queryset(), self.access)


class AdminFeedbackRespondView(AdminAPIMixin, APIView):
    permission_classes = (admin_permission("feedback.respond"),)

    def post(self, request, identifier):
        with transaction.atomic():
            feedback = get_object_or_404(
                scope_to_association(Feedback.objects.select_for_update(), self.access),
                pk=identifier,
            )
            serializer = FeedbackRespondSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            old_status, old_response = feedback.status, feedback.admin_response
            for field, value in serializer.validated_data.items():
                setattr(feedback, field, value)
            try:
                apply_admin_feedback_update(
                    feedback=feedback,
                    actor=request.user,
                    old_status=old_status,
                    old_response=old_response,
                )
            except DjangoValidationError as exc:
                raise_validation_error(exc)
        feedback = feedback_queryset().get(pk=identifier)
        return Response(FeedbackRowSerializer(feedback, context={"request": request}).data)
