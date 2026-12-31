from django.db.models import Prefetch
from rest_framework import generics, status
from rest_framework.response import Response

from campus_nexus.api.admin.exceptions import AdminConflict
from campus_nexus.api.admin.mixins import AdminListMixin
from campus_nexus.api.admin.pagination import AdminPagination
from campus_nexus.api.admin.payments.serializers import (
    MembershipPickerSerializer,
    PaymentCreateSerializer,
    PaymentRowSerializer,
)
from campus_nexus.api.admin.payments.services import open_charges, payable_memberships, record_payment
from campus_nexus.api.admin.permissions import admin_permission
from campus_nexus.api.admin.scoping import filter_by_association
from campus_nexus.models import Payment
from campus_nexus.services.membership_application import MembershipApplicationError


class MembershipPickerPagination(AdminPagination):
    page_size = 8


def payments_queryset():
    return Payment.objects.select_related(
        "membership__member",
        "membership__association",
        "charge",
        "recorded_by",
    )


class AdminPaymentListCreateView(AdminListMixin, generics.ListCreateAPIView):
    serializer_class = PaymentRowSerializer
    permission_classes = (admin_permission("payments.view", "payments.record"),)
    search_fields = (
        "membership__member__first_name",
        "membership__member__last_name",
        "membership__member__registration_number",
        "membership__member__email",
        "reference_code",
    )
    ordering_fields = ("paid_at", "recorded_at", "amount_paid")
    ordering = ("-paid_at", "-recorded_at")

    def get_queryset(self):
        return filter_by_association(payments_queryset(), self.request, field="membership__association_id")

    def create(self, request, *args, **kwargs):
        serializer = PaymentCreateSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        try:
            payment, email_sent = record_payment(
                access=self.access,
                actor=request.user,
                data=serializer.validated_data,
            )
        except MembershipApplicationError as exc:
            raise AdminConflict(exc.message, exc.code) from exc
        row = self.get_serializer(payments_queryset().get(pk=payment.pk)).data
        return Response({**row, "email_sent": email_sent}, status=status.HTTP_201_CREATED)


class AdminMembershipPickerView(AdminListMixin, generics.ListAPIView):
    """Memberships a payment can be recorded for, with what each one owes."""

    serializer_class = MembershipPickerSerializer
    permission_classes = (admin_permission("payments.record"),)
    pagination_class = MembershipPickerPagination
    search_fields = (
        "member__first_name",
        "member__last_name",
        "member__registration_number",
        "member__email",
    )
    ordering = ("member__first_name", "member__last_name")

    def get_queryset(self):
        return filter_by_association(payable_memberships(self.access), self.request).select_related(
            "member", "association", "application"
        ).prefetch_related(Prefetch("charges", queryset=open_charges(), to_attr="open_charges"))
