from datetime import timedelta
from decimal import Decimal

from django.core import mail
from django.utils import timezone

from campus_nexus.models import AuditLog, Charge, Fee, Membership, Notification
from campus_nexus.services.membership_application import create_membership_application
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

APPLICATION_KEYS = {
    "id",
    "member",
    "association",
    "status",
    "status_display",
    "applied_at",
    "reviewed_at",
    "reviewed_by",
    "rejection_reason",
}


class AdminApplicationListTests(AdminApiTestCase):
    def setUp(self):
        self.carl = self.make_member("Carl")
        self.pending = self.make_application(self.carl, self.alpha)
        self.rejected = self.make_application(
            self.bob,
            self.beta,
            status="rejected",
            rejection_reason="Incomplete",
            reviewed_by=self.users[GUILD],
            reviewed_at=timezone.now(),
        )
        type(self.rejected).objects.filter(pk=self.rejected.pk).update(applied_at=timezone.now() - timedelta(days=1))

    def test_row_shape(self):
        pending, rejected = self.results(DEAN, "admin-api-applications")
        for row in (pending, rejected):
            self.assertEqual(set(row), APPLICATION_KEYS)
            self.assertEqual(set(row["member"]), MEMBER_REF_KEYS)
            self.assertEqual(set(row["association"]), REF_KEYS)
        self.assertEqual((pending["reviewed_by"], pending["reviewed_at"]), (None, None))
        self.assertEqual(pending["rejection_reason"], "")
        self.assertEqual(pending["status_display"], "Pending Approval")
        self.assertEqual(set(rejected["reviewed_by"]), STAFF_KEYS)
        self.assertEqual(rejected["reviewed_by"]["full_name"], "Grace Guild")
        self.assertTrue(pending["applied_at"].endswith("Z"))

    def test_status_filter(self):
        def ids(**query):
            return self.ids(DEAN, "admin-api-applications", **query)

        both = [self.pending.pk, self.rejected.pk]
        self.assertEqual(ids(), both)
        self.assertEqual(ids(status="all"), both)
        self.assertEqual(ids(status=""), both)
        self.assertEqual(ids(status="pending_approval"), [self.pending.pk])
        self.assertEqual(ids(status="rejected"), [self.rejected.pk])
        self.assertEqual(ids(status="nonsense"), [])
        self.assertEqual(ids(status="rejected", association=self.alpha.pk), [])

    def test_search_and_ordering(self):
        def ids(**query):
            return self.ids(DEAN, "admin-api-applications", **query)

        self.assertEqual(ids(search="carl tester"), [self.pending.pk])
        self.assertEqual(ids(search=self.bob.registration_number), [self.rejected.pk])
        self.assertEqual(ids(search=self.bob.email), [self.rejected.pk])
        self.assertEqual(ids(search="beta"), [self.rejected.pk])
        self.assertEqual(ids(ordering="applied_at"), [self.rejected.pk, self.pending.pk])

    def test_association_admin_sees_only_their_own(self):
        self.assertEqual(self.ids(ASSOCIATION_ADMIN, "admin-api-applications"), [self.pending.pk])


class AdminApplicationReviewTests(AdminApiTestCase):
    def setUp(self):
        self.carl = self.make_member("Carl")

    def approve(self, application, role=GUILD, status=200):
        return self.call(role, "post", "admin-api-application-approve", args=(application.pk,), status=status)

    def reject(self, application, data, role=GUILD, status=200):
        return self.call(role, "post", "admin-api-application-reject", data, args=(application.pk,), status=status)

    def test_approve_prepares_the_membership_and_its_fee(self):
        for role in (SUPERUSER, GUILD, ASSOCIATION_ADMIN):
            with self.subTest(role=role):
                application = self.make_application(self.make_member(), self.alpha)
                row = self.approve(application, role)
                self.assertEqual(set(row), APPLICATION_KEYS)
                self.assertEqual(row["status"], "approved_pending_payment")
                self.assertEqual(row["reviewed_by"]["id"], self.users[role].pk)
                self.assertIsNotNone(row["reviewed_at"])
                application.refresh_from_db()
                self.assertEqual(application.membership.status, "inactive")
                self.assertEqual(application.charge.amount_due, Decimal("100.00"))
                self.assertEqual(application.charge.status, "unpaid")
        self.assertEqual(AuditLog.objects.filter(action="MEMBERSHIP_APPLICATION_APPROVED").count(), 3)
        self.assertEqual(mail.outbox, [])

    def test_approve_notifies_the_member(self):
        application = self.make_application(self.ann, self.make_beta_like())
        with self.captureOnCommitCallbacks(execute=True):
            self.approve(application)
        self.assertEqual(Notification.objects.get().recipient, self.users["member"])

    def make_beta_like(self):
        association = type(self.beta).objects.create(name="Gamma")
        Fee.objects.create(association=association, fee_type="membership", amount=Decimal("10.00"))
        return association

    def test_only_pending_applications_can_be_reviewed(self):
        application = self.make_application(self.carl, self.alpha)
        self.approve(application)
        for status in ("approved_pending_payment", "active", "rejected", "cancelled"):
            with self.subTest(status=status):
                type(application).objects.filter(pk=application.pk).update(status=status)
                body = self.approve(application, status=409)
                self.assertEqual(
                    body,
                    {"detail": "Only pending applications can be approved.", "code": "invalid_application_transition"},
                )
                body = self.reject(application, {"reason": "Late"}, status=409)
                self.assertEqual(set(body), {"detail", "code"})
                self.assertEqual(body["code"], "invalid_application_transition")
        self.assertEqual(Charge.objects.count(), 1)
        self.assertEqual(AuditLog.objects.filter(action="MEMBERSHIP_APPLICATION_APPROVED").count(), 1)

    def test_approve_without_a_configured_fee_changes_nothing(self):
        Fee.objects.all().delete()
        application = self.make_application(self.carl, self.alpha)
        self.assertEqual(self.approve(application, status=409)["code"], "membership_fee_not_configured")
        application.refresh_from_db()
        self.assertEqual((application.status, application.membership), ("pending_approval", None))
        self.assertFalse(Membership.objects.filter(member=self.carl).exists())

    def test_approve_an_ineligible_member(self):
        existing = self.make_application(self.ann, self.alpha)
        self.assertEqual(self.approve(existing, status=409)["code"], "membership_already_exists")
        law_society = type(self.alpha).objects.create(name="Law Society", faculty=self.law)
        Fee.objects.create(association=law_society, fee_type="membership", amount=Decimal("10.00"))
        mismatch = self.make_application(self.carl, law_society)
        self.assertEqual(self.approve(mismatch, status=409)["code"], "academic_faculty_mismatch")

    def test_reject_records_the_reason(self):
        application = self.make_application(self.carl, self.alpha)
        row = self.reject(application, {"reason": "  Not a student.  ", "status": "active"}, ASSOCIATION_ADMIN)
        self.assertEqual(set(row), APPLICATION_KEYS)
        self.assertEqual((row["status"], row["rejection_reason"]), ("rejected", "Not a student."))
        self.assertEqual(row["reviewed_by"]["id"], self.users[ASSOCIATION_ADMIN].pk)
        self.assertEqual(AuditLog.objects.get(action="MEMBERSHIP_APPLICATION_REJECTED").actor.username, "alpha.admin")

    def test_reject_requires_a_reason(self):
        application = self.make_application(self.carl, self.alpha)
        for data in ({}, {"reason": ""}, {"reason": "   "}, {"reason": None}, {"reason": ["x"]}):
            with self.subTest(data=data):
                self.assertEqual(set(self.reject(application, data, status=400)), {"reason"})
        application.refresh_from_db()
        self.assertEqual(application.status, "pending_approval")

    def test_reject_checks_the_body_before_the_state(self):
        application = self.make_application(self.carl, self.alpha, status="cancelled")
        self.reject(application, {}, status=400)

    def test_missing_application(self):
        self.call(GUILD, "post", "admin-api-application-approve", args=(987654321,), status=404)
        self.call(GUILD, "post", "admin-api-application-reject", {}, args=(987654321,), status=404)

    def test_an_application_submitted_through_the_member_service(self):
        application = create_membership_application(member=self.carl, association=self.alpha)
        self.assertEqual(self.approve(application)["status"], "approved_pending_payment")
