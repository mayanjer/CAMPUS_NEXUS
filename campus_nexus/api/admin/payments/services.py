import logging
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import DecimalField, ExpressionWrapper, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from rest_framework import serializers

from campus_nexus.api.admin.exceptions import raise_validation_error
from campus_nexus.api.admin.scoping import scope_to_association
from campus_nexus.models import Charge, Membership, MembershipApplication, Payment
from campus_nexus.services.audit import record_audit_event
from campus_nexus.services.member_portal_finance import decimal_string

logger = logging.getLogger(__name__)

MONEY = DecimalField(max_digits=14, decimal_places=2)
NOT_PAYABLE_MESSAGE = "Payments can only be recorded for an active membership or one awaiting its membership fee."


def open_charges():
    """Charges with a balance, computed from payments because Charge.status can be stale.

    A linked bill's waived amount is not owed, as in BillMembership.balance.
    """
    paid = (
        Payment.objects.filter(charge=OuterRef("pk"), status="recorded")
        .order_by()
        .values("charge")
        .annotate(total=Sum("amount_paid"))
        .values("total")
    )
    return (
        Charge.objects.exclude(status="cancelled")
        .exclude(bill_membership__status__in=("waived", "cancelled"))
        .annotate(
            paid_total=Coalesce(Subquery(paid, output_field=MONEY), Value(Decimal("0.00")), output_field=MONEY),
            waived_total=Coalesce(F("bill_membership__amount_waived"), Value(Decimal("0.00")), output_field=MONEY),
        )
        .annotate(
            open_balance=ExpressionWrapper(
                F("amount_due") - F("paid_total") - F("waived_total"), output_field=MONEY
            )
        )
        .filter(open_balance__gt=0)
        .order_by(F("due_date").asc(nulls_last=True), "created_at", "pk")
    )


def payable_memberships(access):
    """Active memberships, plus approved applicants whose membership is inactive until the fee is paid."""
    return scope_to_association(Membership.objects.all(), access).filter(
        Q(status="active")
        | Q(status="inactive", application__status=MembershipApplication.STATUS_APPROVED_PENDING_PAYMENT)
    )


def select_payable_charge(charges, application):
    """Pick the charge the next payment goes to from open_charges() rows, or None."""
    if application and application.status == MembershipApplication.STATUS_APPROVED_PENDING_PAYMENT:
        for charge in charges:
            if charge.pk == application.charge_id:
                return charge
    return charges[0] if charges else None


def charge_title(charge):
    return charge.title or charge.get_purpose_display()


def _lock_payment_rows(membership_id):
    # Same order as the approval service and the payment signals, to avoid deadlocks.
    application = MembershipApplication.objects.select_for_update().filter(membership_id=membership_id).first()
    Membership.objects.select_for_update().filter(pk=membership_id).first()
    list(Charge.objects.select_for_update().filter(membership_id=membership_id).order_by("pk"))
    return application


def _check_balance(amount_paid, charge, charges):
    if amount_paid <= charge.open_balance:
        return
    balance = decimal_string(charge.open_balance)
    if len(charges) == 1:
        message = f"Payment amount exceeds the outstanding balance of UGX {balance}."
    else:
        message = (
            f"This payment applies to {charge_title(charge)}, which has UGX {balance} outstanding. "
            "Record the remainder as a separate payment."
        )
    raise serializers.ValidationError({"amount_paid": [message]})


def _save_payment(payment):
    """Save the payment and return whether its email was sent."""
    try:
        payment.full_clean()
    except DjangoValidationError as exc:
        raise_validation_error(exc)
    try:
        payment.save()
    except (OSError, ValueError):
        # Mail errors come from a post_save receiver, after the row is inserted. SMTP and
        # network failures are OSError; an address that cannot be encoded is ValueError.
        if payment.pk is None:
            raise
        logger.exception("Payment %s recorded but its email could not be sent", payment.pk)
        return False
    return bool(payment.membership.member.email)


def _finalise_charge(charge, email_sent):
    # The payment signal only recomputes charges linked to an application.
    charge.refresh_from_db()
    charge.recompute_status()
    if charge.status == "paid":
        charge.is_overdue = False
    charge.save(update_fields=["status", "is_overdue"])
    # The bill receiver runs after the email one, so a failed email skips it.
    if not email_sent and charge.bill_membership_id:
        charge.bill_membership.update_status_from_payments()


def record_payment(*, access, actor, data):
    """Record a payment against the membership's next open charge. Returns (payment, email_sent)."""
    data = dict(data)
    membership_id = data.pop("membership").pk
    with transaction.atomic():
        application = _lock_payment_rows(membership_id)
        membership = (
            payable_memberships(access).select_related("member", "association").filter(pk=membership_id).first()
        )
        if membership is None:
            raise serializers.ValidationError({"membership": [NOT_PAYABLE_MESSAGE]})

        charges = list(open_charges().filter(membership_id=membership_id))
        charge = select_payable_charge(charges, application)
        if charge is None:
            raise serializers.ValidationError(
                {"membership": ["This membership has no outstanding charge to pay."]}
            )
        _check_balance(data["amount_paid"], charge, charges)

        payment = Payment(
            **data,
            charge=charge,
            membership=membership,
            fee=charge.fee,
            recorded_by=actor,
            status="recorded",
        )
        email_sent = _save_payment(payment)
        _finalise_charge(charge, email_sent)
        record_audit_event(
            actor=actor,
            action="payment_recorded",
            obj=payment,
            metadata={
                "amount_paid": str(payment.amount_paid),
                "status": payment.status,
                "charge_id": str(charge.pk),
            },
        )
    return payment, email_sent
