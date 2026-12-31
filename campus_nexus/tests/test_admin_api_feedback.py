from campus_nexus.models import AuditLog, Notification
from campus_nexus.tests.admin_api_base import (
    ASSOCIATION_ADMIN,
    DEAN,
    GUILD,
    MEMBER_REF_KEYS,
    REF_KEYS,
    STAFF_KEYS,
    AdminApiTestCase,
)

FEEDBACK_KEYS = {
    "id",
    "category",
    "category_display",
    "subject",
    "message",
    "status",
    "status_display",
    "association",
    "member",
    "admin_response",
    "responded_by",
    "responded_at",
    "submitted_at",
    "updated_at",
}


class AdminFeedbackReadTests(AdminApiTestCase):
    def setUp(self):
        self.own = self.make_feedback(self.alpha, self.ann, "Lost card", category="membership")
        self.anonymous = self.make_feedback(subject="Suggestion", message="More chairs", status="resolved")

    def test_shape(self):
        anonymous, own = self.results(DEAN, "admin-api-feedback")
        self.assertEqual((set(own), set(anonymous)), (FEEDBACK_KEYS, FEEDBACK_KEYS))
        self.assertEqual((set(own["association"]), set(own["member"])), (REF_KEYS, MEMBER_REF_KEYS))
        self.assertEqual((own["category_display"], own["status_display"]), ("Membership", "Open"))
        self.assertEqual((own["admin_response"], own["responded_by"], own["responded_at"]), ("", None, None))
        self.assertEqual((anonymous["association"], anonymous["member"]), (None, None))
        self.assertEqual(self.get(DEAN, "admin-api-feedback-detail", args=(own["id"],)), own)

    def test_filters_search_and_scope(self):
        def ids(role=DEAN, **query):
            return self.ids(role, "admin-api-feedback", **query)

        self.assertEqual(ids(status="open"), [self.own.pk])
        self.assertEqual(ids(status="resolved"), [self.anonymous.pk])
        self.assertEqual(ids(status="closed"), [])
        self.assertEqual(ids(status="nonsense"), [])
        self.assertEqual(len(ids(status="all")), 2)
        self.assertEqual(ids(search="chairs"), [self.anonymous.pk])
        self.assertEqual(ids(search="ann"), [self.own.pk])
        self.assertEqual(ids(ordering="submitted_at"), [self.own.pk, self.anonymous.pk])
        self.assertEqual(ids(ASSOCIATION_ADMIN), [self.own.pk])
        self.get(ASSOCIATION_ADMIN, "admin-api-feedback-detail", args=(self.anonymous.pk,), status=404)
        self.get(DEAN, "admin-api-feedback-detail", args=(987654321,), status=404)


class AdminFeedbackRespondTests(AdminApiTestCase):
    def setUp(self):
        self.feedback = self.make_feedback(self.alpha, self.ann, "Lost card")

    def respond(self, data, role=ASSOCIATION_ADMIN, status=200):
        return self.call(
            role, "post", "admin-api-feedback-respond", data, args=(self.feedback.pk,), status=status
        )

    def test_reply_and_status(self):
        with self.captureOnCommitCallbacks(execute=True):
            row = self.respond({"status": "resolved", "admin_response": "  Collect a new one.  "})
        self.assertEqual(set(row), FEEDBACK_KEYS)
        self.assertEqual((row["status"], row["admin_response"]), ("resolved", "Collect a new one."))
        self.assertEqual(set(row["responded_by"]), STAFF_KEYS)
        self.assertEqual(row["responded_by"]["id"], self.users[ASSOCIATION_ADMIN].pk)
        self.assertIsNotNone(row["responded_at"])
        actions = set(AuditLog.objects.values_list("action", flat=True))
        self.assertLessEqual({"MEMBER_FEEDBACK_STATUS_CHANGED", "MEMBER_FEEDBACK_RESPONDED"}, actions)
        self.assertEqual(Notification.objects.count(), 1)

    def test_status_alone_does_not_claim_a_reply(self):
        row = self.respond({"status": "in_review"})
        self.assertEqual((row["status"], row["responded_by"], row["responded_at"]), ("in_review", None, None))

    def test_any_status_may_follow_any_other(self):
        for status in ("closed", "open", "resolved", "in_review", "open"):
            self.assertEqual(self.respond({"status": status}, GUILD)["status"], status)

    def test_a_blank_reply_clears_the_text_and_keeps_the_responder(self):
        self.respond({"admin_response": "Hello"})
        row = self.respond({"admin_response": " "}, GUILD)
        self.assertEqual((row["admin_response"], row["status"]), ("", "open"))
        self.assertEqual(row["responded_by"]["id"], self.users[ASSOCIATION_ADMIN].pk)

    def test_validation(self):
        self.assertEqual(set(self.respond({}, status=400)), {"non_field_errors"})
        self.assertEqual(set(self.respond({"subject": "Changed"}, status=400)), {"non_field_errors"})
        for data in ({"status": "nonsense"}, {"status": ""}, {"status": None}, {"status": []}):
            self.assertEqual(set(self.respond(data, status=400)), {"status"})
        self.assertEqual(set(self.respond({"admin_response": None}, status=400)), {"admin_response"})

    def test_other_fields_are_ignored(self):
        self.respond({"status": "closed", "subject": "Changed", "member": self.bob.pk, "responded_by": 1})
        self.feedback.refresh_from_db()
        self.assertEqual(
            (self.feedback.subject, self.feedback.member, self.feedback.responded_by), ("Lost card", self.ann, None)
        )

    def test_missing_row(self):
        self.call(GUILD, "post", "admin-api-feedback-respond", {}, args=(987654321,), status=404)
