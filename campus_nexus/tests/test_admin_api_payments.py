import smtplib
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.utils import timezone

from campus_nexus.models import (
    Association,
    AuditLog,
    Bill,
    BillableItem,
    BillMembership,
    Charge,
    Fee,
    Membership,
    Notification,
    Payment,
)
from campus_nexus.services.membership_application import approve_membership_application
from campus_nexus.services.subscriptions import ensure_current_subscription_charge
from campus_nexus.tests.admin_api_base import (
    ASSOCIATION_ADMIN,
    DEAN,
    GUILD,
    MEMBER_REF_KEYS,
    REF_KEYS,
    STAFF_KEYS,
    SUPERUSER,
    AdminApiTestCase,
)

PAYMENT_KEYS = {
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
}
PICKER_KEYS = {"id", "member", "association", "status", "status_display", "outstanding_balance", "next_charge"}
NEXT_CHARGE_KEYS = {"id", "title", "purpose", "purpose_display", "balance", "due_date"}
NOT_PAYABLE = "Payments can only be recorded for an active membership or one awaiting its membership fee."
NOTHING_OWED = "This membership has no outstanding charge to pay."
SERVICE_LOGGER = "campus_nexus.api.admin.payments.services"


class AdminPaymentTestCase(AdminApiTestCase):
    def pay(self, membership, amount, role=ASSOCIATION_ADMIN, expected=201, **extra):
        data = {"membership": getattr(membership, "pk", membership), "amount_paid": amount, **extra}
        return self.call(role, "post", "admin-api-payments", data, status=expected)

    def picker(self, membership, role=SUPERUSER):
        rows = self.results(role, "admin-api-memberships", page_size=100)
        return next((row for row in rows if row["id"] == membership.pk), None)

    def approved_application(self, association=None, **member):
        application = self.make_application(self.make_member("Applicant", **member), association or self.alpha)
        return approve_membership_application(application=application, reviewed_by=self.users[SUPERUSER])

    def make_bill(self, membership, amount="100.00", waived="0.00", **extra):
        item = BillableItem.objects.create(
            association=membership.association, name=f"Item {BillableItem.objects.count()}", amount=Decimal(amount)
        )
        bill = Bill.objects.create(association=membership.association, billable_item=item, status="active")
        bill_membership = BillMembership.objects.create(
            bill=bill, membership=membership, amount_due=Decimal(amount), amount_waived=Decimal(waived), **extra
        )
        charge = self.make_charge(membership, amount, title="Gala", bill_membership=bill_membership)
        return bill_membership, charge


class AdminPaymentRecordingTests(AdminPaymentTestCase):
    def test_paying_the_full_fee_activates_the_membership(self):
        application = self.approved_application()
        mail.outbox.clear()
        row = self.pay(
            application.membership,
            "100.00",
            payment_method="momo",
            reference_code=" MM-1 ",
            paid_at="2026-01-02",
            note="Front desk",
        )
        self.assertEqual(set(row), PAYMENT_KEYS | {"email_sent"})
        self.assertEqual(set(row["member"]), MEMBER_REF_KEYS)
        self.assertEqual(set(row["association"]), REF_KEYS)
        self.assertEqual(set(row["recorded_by"]), STAFF_KEYS)
        self.assertEqual(
            row["membership"], {"id": application.membership_id, "status": "active", "status_display": "Active"}
        )
        self.assertEqual(
            row["charge"],
            {
                "id": application.charge_id,
                "title": "Membership",
                "purpose": "membership_fee",
                "purpose_display": "Membership Fee",
                "status": "paid",
            },
        )
        self.assertEqual(
            {key: row[key] for key in ("amount_paid", "payment_method_display", "reference_code", "paid_at", "note")},
            {
                "amount_paid": "100.00",
                "payment_method_display": "Mobile Money",
                "reference_code": "MM-1",
                "paid_at": "2026-01-02T00:00:00Z",
                "note": "Front desk",
            },
        )
        self.assertEqual((row["status"], row["email_sent"]), ("recorded", True))
        application.refresh_from_db()
        self.assertEqual(application.status, "active")
        self.assertEqual([message.to for message in mail.outbox], [[application.member.email]])
        self.assertEqual(Payment.objects.get().fee, self.alpha_fee)

    def test_partial_payments_activate_only_when_complete(self):
        membership = self.approved_application().membership
        row = self.pay(membership, "40")
        self.assertEqual((row["charge"]["status"], row["membership"]["status"]), ("partial", "inactive"))
        self.assertEqual(self.picker(membership)["outstanding_balance"], "60.00")
        error = self.pay(membership, "60.01", expected=400)
        self.assertEqual(error, {"amount_paid": ["Payment amount exceeds the outstanding balance of UGX 60.00."]})
        row = self.pay(membership, "60.00")
        self.assertEqual((row["charge"]["status"], row["membership"]["status"]), ("paid", "active"))
        self.assertEqual(self.pay(membership, "1", expected=400), {"membership": [NOTHING_OWED]})

    def test_defaults(self):
        self.make_charge(self.ann_alpha, "10.00")
        row = self.pay(self.ann_alpha, "5", reference_code="  ")
        self.assertRegex(row["reference_code"], r"^PAY-\d{4}-[0-9A-F]{8}$")
        self.assertEqual((row["payment_method"], row["note"]), ("cash", ""))
        self.assertLess(timezone.now() - Payment.objects.get().paid_at, timedelta(minutes=1))

    def test_nothing_owed_never_creates_a_charge(self):
        self.assertEqual(self.pay(self.ann_alpha, "5", expected=400), {"membership": [NOTHING_OWED]})
        self.assertEqual((Charge.objects.count(), Payment.objects.count()), (0, 0))

    def test_protected_fields_in_the_body_are_ignored(self):
        first = self.make_charge(self.ann_alpha, "30.00", due_date=date(2027, 1, 1))
        other = self.make_charge(self.ann_alpha, "30.00", due_date=date(2027, 2, 1))
        row = self.pay(
            self.ann_alpha,
            "10",
            id=999,
            status="reversed",
            charge=other.pk,
            fee=self.beta_fee.pk,
            recorded_by=self.users[DEAN].pk,
            recorded_at="2000-01-01",
        )
        self.assertNotEqual(row["id"], 999)
        self.assertEqual((row["status"], row["charge"]["id"]), ("recorded", first.pk))
        self.assertEqual(row["recorded_by"]["id"], self.users[ASSOCIATION_ADMIN].pk)
        payment = Payment.objects.get()
        self.assertIsNone(payment.fee)
        self.assertLess(timezone.now() - payment.recorded_at, timedelta(minutes=1))

    def test_field_validation(self):
        self.make_charge(self.ann_alpha, "100.00")
        amounts = ("0", "-5", "0.001", "1.234", "x", "", None, "NaN", "Infinity", "1e400", "99999999999.00", [], True)
        for amount in amounts:
            with self.subTest(amount=amount):
                self.assertEqual(set(self.pay(self.ann_alpha, amount, expected=400)), {"amount_paid"})
        cases = {
            "payment_method": ("gold", None),
            "paid_at": ("yesterday", "2026-02-30", "", None, 5),
            "reference_code": ("x" * 121, None, "a\x00b"),
            "note": (None, ["x"]),
        }
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    self.assertEqual(set(self.pay(self.ann_alpha, "1", expected=400, **{field: value})), {field})
        body = self.call(ASSOCIATION_ADMIN, "post", "admin-api-payments", {}, status=400)
        self.assertEqual(set(body), {"membership", "amount_paid"})
        self.assertEqual(Payment.objects.count(), 0)

    def test_form_encoded_body(self):
        self.make_charge(self.ann_alpha, "10.00")
        data = {"membership": self.ann_alpha.pk, "amount_paid": "10"}
        row = self.call(ASSOCIATION_ADMIN, "post", "admin-api-payments", data, status=201, format="multipart")
        self.assertEqual((row["amount_paid"], row["payment_method"]), ("10.00", "cash"))

    def test_reference_codes_are_unique_ignoring_case(self):
        self.make_charge(self.ann_alpha, "10.00")
        self.pay(self.ann_alpha, "1", reference_code="Ref-1")
        error = self.pay(self.ann_alpha, "1", reference_code="rEF-1", expected=400)
        self.assertEqual(error, {"reference_code": ["Payment reference code must be unique."]})
        self.assertEqual(Payment.objects.count(), 1)

    def test_out_of_scope_and_unknown_memberships_give_the_same_error(self):
        self.make_charge(self.bob_beta, "10.00")
        hidden = self.pay(self.bob_beta, "1", expected=400)
        self.assertEqual(hidden, {"membership": [f'Invalid pk "{self.bob_beta.pk}" - object does not exist.']})
        missing = self.pay(987654321, "1", expected=400)
        self.assertEqual(missing, {"membership": ['Invalid pk "987654321" - object does not exist.']})
        self.assertEqual(self.pay(self.bob_beta, "1", SUPERUSER)["association"]["id"], self.beta.pk)

    def test_guild_and_dean_cannot_record(self):
        self.make_charge(self.ann_alpha, "10.00")
        for role in (GUILD, DEAN):
            self.pay(self.ann_alpha, "1", role, expected=403)
        self.assertEqual(Payment.objects.count(), 0)

    def test_suspended_and_plain_inactive_memberships_are_not_payable(self):
        self.make_charge(self.ann_alpha, "10.00")
        for status in ("suspended", "inactive"):
            with self.subTest(status=status):
                Membership.objects.filter(pk=self.ann_alpha.pk).update(status=status)
                self.assertEqual(self.pay(self.ann_alpha, "1", expected=400), {"membership": [NOT_PAYABLE]})
                self.assertIsNone(self.picker(self.ann_alpha))
        approved = self.approved_application()
        Membership.objects.filter(pk=approved.membership_id).update(status="suspended")
        self.assertEqual(self.pay(approved.membership_id, "1", expected=400), {"membership": [NOT_PAYABLE]})

    def test_a_membership_that_stops_being_payable_is_caught_under_the_lock(self):
        self.make_charge(self.ann_alpha, "10.00")
        with patch(
            "campus_nexus.api.admin.payments.serializers.payable_memberships",
            side_effect=lambda access: Membership.objects.all(),
        ):
            Membership.objects.filter(pk=self.ann_alpha.pk).update(status="suspended")
            self.assertEqual(self.pay(self.ann_alpha, "1", expected=400), {"membership": [NOT_PAYABLE]})

    def test_activation_conflict_rolls_everything_back(self):
        application = self.approved_application()
        other = Association.objects.create(name="Other academic", faculty=self.law)
        Membership.objects.create(member=application.member, association=other)
        mail.outbox.clear()
        body = self.pay(application.membership, "100.00", expected=409)
        self.assertEqual(set(body), {"detail", "code"})
        self.assertEqual(body["code"], "academic_membership_limit_reached")
        application.refresh_from_db()
        self.assertEqual((application.status, application.charge.status), ("approved_pending_payment", "unpaid"))
        self.assertEqual((Payment.objects.count(), mail.outbox), (0, []))
        self.assertFalse(AuditLog.objects.filter(action="payment_recorded").exists())

    def test_audit_and_notification(self):
        charge = self.make_charge(self.ann_alpha, "10.00")
        with self.captureOnCommitCallbacks(execute=True):
            row = self.pay(self.ann_alpha, "4.5")
        entry = AuditLog.objects.get(action="payment_recorded")
        self.assertEqual((entry.actor, entry.association), (self.users[ASSOCIATION_ADMIN], self.alpha))
        self.assertEqual(entry.object_id, str(row["id"]))
        self.assertEqual(entry.metadata, {"amount_paid": "4.50", "status": "recorded", "charge_id": str(charge.pk)})
        self.assertEqual(Notification.objects.filter(notification_type="payment").count(), 1)


class AdminPaymentAllocationTests(AdminPaymentTestCase):
    def test_oldest_due_charge_first_and_undated_last(self):
        undated = self.make_charge(self.ann_alpha, "10.00", title="Badge")
        late = self.make_charge(self.ann_alpha, "20.00", title="Late", due_date=date(2027, 5, 1))
        early = self.make_charge(self.ann_alpha, "30.00", purpose="event", due_date=date(2027, 1, 1))
        self.make_charge(self.ann_alpha, "7.00", due_date=date(2020, 1, 1), status="cancelled")

        row = self.picker(self.ann_alpha)
        self.assertEqual(row["outstanding_balance"], "60.00")
        self.assertEqual(
            row["next_charge"],
            {
                "id": early.pk,
                "title": "Event / Dinner",
                "purpose": "event",
                "purpose_display": "Event / Dinner",
                "balance": "30.00",
                "due_date": "2027-01-01",
            },
        )
        error = self.pay(self.ann_alpha, "60", expected=400)
        self.assertEqual(
            error,
            {
                "amount_paid": [
                    "This payment applies to Event / Dinner, which has UGX 30.00 outstanding. "
                    "Record the remainder as a separate payment."
                ]
            },
        )
        paid = [self.pay(self.ann_alpha, amount)["charge"]["id"] for amount in ("30", "20", "10")]
        self.assertEqual(paid, [early.pk, late.pk, undated.pk])
        row = self.picker(self.ann_alpha)
        self.assertEqual((row["outstanding_balance"], row["next_charge"]), ("0.00", None))

    def test_the_membership_fee_comes_first_while_it_awaits_payment(self):
        application = self.approved_application()
        self.make_charge(application.membership, "5.00", title="Old", due_date=date(2020, 1, 1))
        self.assertEqual(self.picker(application.membership)["next_charge"]["id"], application.charge_id)
        self.assertEqual(self.pay(application.membership, "100")["membership"]["status"], "active")
        self.assertEqual(self.picker(application.membership)["next_charge"]["title"], "Old")

    def test_reversed_payments_do_not_count(self):
        self.make_charge(self.ann_alpha, "10.00")
        row = self.pay(self.ann_alpha, "10")
        payment = Payment.objects.get(pk=row["id"])
        payment.status = "reversed"
        payment.save()
        self.assertEqual(self.picker(self.ann_alpha)["outstanding_balance"], "10.00")
        self.assertEqual(self.pay(self.ann_alpha, "10")["charge"]["status"], "paid")

    def test_reversing_the_fee_payment_reopens_the_membership_for_payment(self):
        application = self.approved_application()
        payment = Payment.objects.get(pk=self.pay(application.membership, "100")["id"])
        payment.status = "reversed"
        payment.save()
        self.assertEqual(self.picker(application.membership)["status"], "inactive")
        self.assertEqual(self.pay(application.membership, "100")["membership"]["status"], "active")

    def test_stale_charge_status_is_corrected(self):
        """Balances come from payments, so a wrong stored status neither blocks nor allows a payment."""
        open_charge = self.make_charge(self.ann_alpha, "10.00", status="paid", is_overdue=True)
        self.assertEqual(self.picker(self.ann_alpha)["outstanding_balance"], "10.00")
        self.pay(self.ann_alpha, "4")
        open_charge.refresh_from_db()
        self.assertEqual((open_charge.status, open_charge.is_overdue), ("partial", True))
        self.pay(self.ann_alpha, "6")
        open_charge.refresh_from_db()
        self.assertEqual((open_charge.status, open_charge.is_overdue), ("paid", False))
        Charge.objects.filter(pk=open_charge.pk).update(status="unpaid")
        self.assertEqual(self.pay(self.ann_alpha, "1", expected=400), {"membership": [NOTHING_OWED]})

    def test_subscription_charge_ends_paid(self):
        Fee.objects.create(
            association=self.alpha, fee_type="subscription", amount=Decimal("25.00"), duration_months=12
        )
        charge = ensure_current_subscription_charge(self.ann_alpha)
        self.assertIsNotNone(charge)
        row = self.pay(self.ann_alpha, "25.00")
        self.assertEqual((row["charge"]["id"], row["charge"]["status"]), (charge.pk, "paid"))


class AdminPaymentBillTests(AdminPaymentTestCase):
    def test_bill_status_follows_payments(self):
        bill, _charge = self.make_bill(self.ann_alpha)
        self.pay(self.ann_alpha, "40")
        bill.refresh_from_db()
        self.assertEqual(bill.status, "partial")
        self.pay(self.ann_alpha, "60")
        bill.refresh_from_db()
        self.assertEqual(bill.status, "paid")

    def test_only_the_unwaived_part_of_a_bill_is_payable(self):
        bill, charge = self.make_bill(self.ann_alpha, "100.00", waived="30.00", status="partial")
        row = self.picker(self.ann_alpha)
        self.assertEqual((row["outstanding_balance"], row["next_charge"]["balance"]), ("70.00", "70.00"))
        dashboard = self.get(ASSOCIATION_ADMIN, "admin-api-dashboard")
        self.assertEqual(dashboard["finance"]["total_outstanding"], "70.00")

        exceeds = "Payment amount exceeds the outstanding balance of UGX {}."
        for amount in ("70.01", "100.00"):
            error = self.pay(self.ann_alpha, amount, expected=400)
            self.assertEqual(error, {"amount_paid": [exceeds.format("70.00")]})
        self.pay(self.ann_alpha, "20.00")
        self.assertEqual(self.picker(self.ann_alpha)["outstanding_balance"], "50.00")
        self.assertEqual(self.pay(self.ann_alpha, "50.01", expected=400), {"amount_paid": [exceeds.format("50.00")]})
        self.pay(self.ann_alpha, "50.00")
        self.assertEqual(self.pay(self.ann_alpha, "0.01", expected=400), {"membership": [NOTHING_OWED]})
        bill.refresh_from_db()
        self.assertEqual((bill.balance, bill.amount_paid_total), (0, Decimal("70.00")))
        charge.refresh_from_db()
        self.assertEqual(charge.status, "partial")

    def test_fully_waived_and_cancelled_bills_are_not_payable(self):
        waived, _charge = self.make_bill(self.ann_alpha, waived="100.00", status="waived")
        self.make_bill(self.ann_alpha, status="cancelled")
        self.make_bill(self.ann_alpha, waived="100.00", status="partial")
        self.assertEqual(self.picker(self.ann_alpha)["outstanding_balance"], "0.00")
        self.assertEqual(self.pay(self.ann_alpha, "1", expected=400), {"membership": [NOTHING_OWED]})
        waived.refresh_from_db()
        self.assertEqual(waived.status, "waived")


class AdminPaymentEmailTests(AdminPaymentTestCase):
    def test_a_failing_mail_server_keeps_exactly_one_payment(self):
        for error in (smtplib.SMTPException("down"), ConnectionRefusedError(), TimeoutError()):
            with self.subTest(error=type(error).__name__):
                application = self.approved_application()
                with (
                    patch("campus_nexus.signals.send_mail", side_effect=error) as send_mail,
                    self.assertLogs(SERVICE_LOGGER, "ERROR"),
                ):
                    row = self.pay(application.membership, "100")
                send_mail.assert_called_once()
                self.assertIs(row["email_sent"], False)
                self.assertEqual((row["membership"]["status"], row["charge"]["status"]), ("active", "paid"))
                self.assertEqual(Payment.objects.filter(membership=application.membership).count(), 1)
                application.refresh_from_db()
                self.assertEqual(application.status, "active")
                self.assertTrue(AuditLog.objects.filter(action="payment_recorded", object_id=str(row["id"])).exists())

    def test_bill_status_is_updated_when_the_email_fails(self):
        bill, _charge = self.make_bill(self.ann_alpha)
        with patch("campus_nexus.signals.send_mail", side_effect=OSError), self.assertLogs(SERVICE_LOGGER, "ERROR"):
            self.pay(self.ann_alpha, "40")
            bill.refresh_from_db()
            self.assertEqual(bill.status, "partial")
            self.pay(self.ann_alpha, "60")
        bill.refresh_from_db()
        self.assertEqual(bill.status, "paid")

    def test_an_address_the_mailer_cannot_encode_does_not_block_the_payment(self):
        """Such an address passes EmailField, then raises UnicodeEncodeError while the message is built."""
        application = self.approved_application(email="a@" + "\u00e9" * 62 + ".com")
        with self.assertLogs(SERVICE_LOGGER, "ERROR"):
            row = self.pay(application.membership, "100")
        self.assertEqual((row["email_sent"], row["membership"]["status"]), (False, "active"))

    def test_member_without_an_email(self):
        application = self.approved_application(email="")
        mail.outbox.clear()
        self.assertIs(self.pay(application.membership, "100")["email_sent"], False)
        self.assertEqual(mail.outbox, [])

    def test_errors_before_the_insert_are_not_mistaken_for_mail_errors(self):
        self.make_charge(self.ann_alpha, "10.00")
        with patch.object(Payment, "save", side_effect=ValueError("not saved")), self.assertRaises(ValueError):
            self.pay(self.ann_alpha, "1")


class AdminPaymentListTests(AdminPaymentTestCase):
    def setUp(self):
        now = timezone.now()
        charge = self.make_charge(self.ann_alpha, "100.00", title="Dues")
        self.newest = Payment.objects.create(
            charge=charge,
            membership=self.ann_alpha,
            amount_paid=Decimal("5.00"),
            paid_at=now,
            reference_code="AAA",
            recorded_by=self.users[ASSOCIATION_ADMIN],
        )
        self.legacy = Payment.objects.create(
            membership=self.bob_beta,
            amount_paid=Decimal("50.50"),
            paid_at=now - timedelta(days=3),
            reference_code="BBB",
        )

    def test_row_shape(self):
        newest, legacy = self.results(SUPERUSER, "admin-api-payments")
        self.assertEqual((set(newest), set(legacy)), (PAYMENT_KEYS, PAYMENT_KEYS))
        self.assertEqual(set(newest["charge"]), {"id", "title", "purpose", "purpose_display", "status"})
        self.assertEqual((legacy["charge"], legacy["recorded_by"], legacy["amount_paid"]), (None, None, "50.50"))

    def test_scope_search_and_ordering(self):
        def ids(role=SUPERUSER, **query):
            return self.ids(role, "admin-api-payments", **query)

        self.assertEqual(ids(), [self.newest.pk, self.legacy.pk])
        self.assertEqual(ids(ASSOCIATION_ADMIN), [self.newest.pk])
        self.assertEqual(ids(search="bbb"), [self.legacy.pk])
        self.assertEqual(ids(search="ann tester"), [self.newest.pk])
        self.assertEqual(ids(search=self.bob.email), [self.legacy.pk])
        self.assertEqual(ids(ordering="paid_at"), [self.legacy.pk, self.newest.pk])
        self.assertEqual(ids(ordering="-amount_paid"), [self.legacy.pk, self.newest.pk])


class AdminMembershipPickerTests(AdminPaymentTestCase):
    def test_row_shape_and_page_size(self):
        for number in range(9):
            Membership.objects.create(member=self.make_member(f"Zed{number}"), association=self.beta)
        self.make_charge(self.ann_alpha, "10.00")
        page = self.get(SUPERUSER, "admin-api-memberships")
        self.assertEqual((page["count"], len(page["results"])), (12, 8))
        self.assertEqual(len(self.results(SUPERUSER, "admin-api-memberships", page_size=50)), 12)
        names = [row["member"]["full_name"] for row in page["results"]]
        self.assertEqual(names, sorted(names))
        for row in page["results"]:
            self.assertEqual(set(row), PICKER_KEYS)
        self.assertEqual(set(self.picker(self.ann_alpha)["next_charge"]), NEXT_CHARGE_KEYS)

    def test_approved_applicants_are_listed_until_and_after_they_pay(self):
        application = self.approved_application()
        row = self.picker(application.membership, ASSOCIATION_ADMIN)
        self.assertEqual((row["status"], row["outstanding_balance"]), ("inactive", "100.00"))
        self.pay(application.membership, "100")
        row = self.picker(application.membership, ASSOCIATION_ADMIN)
        self.assertEqual((row["status"], row["outstanding_balance"]), ("active", "0.00"))

    def test_search_and_scope(self):
        self.assertEqual(self.ids(SUPERUSER, "admin-api-memberships", search="bob"), [self.bob_beta.pk])
        self.assertEqual(
            self.ids(SUPERUSER, "admin-api-memberships", association=self.alpha.pk), [self.ann_alpha.pk]
        )
        self.assertEqual(self.ids(ASSOCIATION_ADMIN, "admin-api-memberships", search="bob"), [])
