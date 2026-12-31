from decimal import Decimal

from rest_framework import serializers

from campus_nexus.api.admin.access import get_admin_access
from campus_nexus.api.admin.payments.services import (
    NOT_PAYABLE_MESSAGE,
    charge_title,
    payable_memberships,
    select_payable_charge,
)
from campus_nexus.api.admin.scoping import scope_to_association
from campus_nexus.api.admin.serializers import AssociationRefSerializer, MemberRefSerializer, StaffRefSerializer
from campus_nexus.models import Charge, Membership, Payment
from campus_nexus.services.member_portal_finance import decimal_string


class PaymentMembershipSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Membership
        fields = ("id", "status", "status_display")


class PaymentChargeSerializer(serializers.ModelSerializer):
    purpose_display = serializers.CharField(source="get_purpose_display", read_only=True)

    class Meta:
        model = Charge
        fields = ("id", "title", "purpose", "purpose_display", "status")


class PaymentRowSerializer(serializers.ModelSerializer):
    amount_paid = serializers.SerializerMethodField()
    payment_method_display = serializers.CharField(source="get_payment_method_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    recorded_by = StaffRefSerializer(read_only=True)
    member = MemberRefSerializer(source="membership.member", read_only=True)
    membership = PaymentMembershipSerializer(read_only=True)
    association = AssociationRefSerializer(source="membership.association", read_only=True)
    charge = PaymentChargeSerializer(read_only=True)

    class Meta:
        model = Payment
        fields = (
            "id",
            "reference_code",
            "amount_paid",
            "payment_method",
            "payment_method_display",
            "status",
            "status_display",
            "paid_at",
            "recorded_at",
            "recorded_by",
            "note",
            "member",
            "membership",
            "association",
            "charge",
        )

    def get_amount_paid(self, obj):
        return decimal_string(obj.amount_paid)


class PaymentCreateSerializer(serializers.ModelSerializer):
    membership = serializers.PrimaryKeyRelatedField(queryset=Membership.objects.all())
    amount_paid = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    paid_at = serializers.DateTimeField(required=False, input_formats=["iso-8601", "%Y-%m-%d"])

    class Meta:
        model = Payment
        fields = ("membership", "amount_paid", "payment_method", "reference_code", "paid_at", "note")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.access = get_admin_access(self.context["request"])
        membership_field = self.fields["membership"]
        membership_field.queryset = scope_to_association(membership_field.queryset, self.access)

    def validate_membership(self, value):
        if not payable_memberships(self.access).filter(pk=value.pk).exists():
            raise serializers.ValidationError(NOT_PAYABLE_MESSAGE)
        return value


class MembershipPickerSerializer(serializers.ModelSerializer):
    """Expects open_charges() prefetched to the open_charges attribute."""

    member = MemberRefSerializer(read_only=True)
    association = AssociationRefSerializer(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    outstanding_balance = serializers.SerializerMethodField()
    next_charge = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = (
            "id",
            "member",
            "association",
            "status",
            "status_display",
            "outstanding_balance",
            "next_charge",
        )

    def get_outstanding_balance(self, obj):
        return decimal_string(sum(charge.open_balance for charge in obj.open_charges))

    def get_next_charge(self, obj):
        charge = select_payable_charge(obj.open_charges, getattr(obj, "application", None))
        if charge is None:
            return None
        return {
            "id": charge.pk,
            "title": charge_title(charge),
            "purpose": charge.purpose,
            "purpose_display": charge.get_purpose_display(),
            "balance": decimal_string(charge.open_balance),
            "due_date": charge.due_date,
        }
