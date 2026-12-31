"""Dashboard, associations and members."""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from campus_nexus.models import Association, Fee, Member, Membership, Payment
from campus_nexus.tests.admin_api_base import (
    ASSOCIATION_ADMIN,
    DEAN,
    GUILD,
    SUPERUSER,
    AdminApiTestCase,
)

DASHBOARD_KEYS = {"counts", "recent_applications", "upcoming_events", "memberships_by_association", "finance"}
ASSOCIATION_KEYS = {
    "id",
    "name",
    "association_type",
    "faculty",
    "member_count",
    "upcoming_event_count",
    "membership_fee",
}
MEMBER_KEYS = {
    "id",
    "first_name",
    "last_name",
    "full_name",
    "email",
    "registration_number",
    "member_type",
    "member_type_display",
    "course",
    "faculty",
    "memberships",
}


class AdminDashboardTests(AdminApiTestCase):
    def setUp(self):
        self.empty = Association.objects.create(name="Empty")
        Membership.objects.filter(pk=self.bob_beta.pk).update(status="suspended")
        for number in range(6):
            application = self.make_application(self.make_member(f"Applicant{number}"), self.alpha)
            type(application).objects.filter(pk=application.pk).update(
                applied_at=timezone.now() - timedelta(hours=number)
            )
        self.make_application(self.make_member("Betty"), self.beta, status="rejected")
        for days in (5, 3, 1, 4, 2):
            self.make_event(self.alpha, f"In {days}", days=days)
        self.make_event(self.alpha, "Past", days=-1)
        self.make_event(self.beta, "Beta event", days=6)
        self.make_feedback(self.alpha, self.ann)
        self.make_feedback(self.beta, self.bob)
        self.make_feedback(self.alpha, self.ann, status="closed")
        for membership, due, paid in ((self.ann_alpha, "100.00", "30.00"), (self.bob_beta, "50.00", "50.00")):
            charge = self.make_charge(membership, due)
            Payment.objects.create(charge=charge, membership=membership, amount_paid=Decimal(paid))
        Payment.objects.create(membership=self.ann_alpha, amount_paid=Decimal("9.00"), status="reversed")
        self.make_charge(self.ann_alpha, "77.00", status="cancelled")

    def test_global_overview(self):
        body = self.get(SUPERUSER, "admin-api-dashboard")
        self.assertEqual(set(body), DASHBOARD_KEYS)
        self.assertEqual(
            body["counts"],
            {
                "members": Member.objects.count(),
                "active_memberships": 2,
                "applications_to_review": 6,
                "upcoming_events": 6,
                "open_feedback": 2,
            },
        )
        self.assertEqual(body["finance"], {"total_collected": "80.00", "total_outstanding": "70.00"})
        self.assertEqual([row["title"] for row in body["upcoming_events"]], ["In 1", "In 2", "In 3", "In 4"])
        self.assertEqual(len(body["recent_applications"]), 5)
        self.assertEqual(
            body["memberships_by_association"],
            [
                {"association": {"id": self.beta.pk, "name": "Beta"}, "memberships": 2, "active_memberships": 1},
                {"association": {"id": self.alpha.pk, "name": "Alpha"}, "memberships": 1, "active_memberships": 1},
                {"association": {"id": self.empty.pk, "name": "Empty"}, "memberships": 0, "active_memberships": 0},
            ],
        )

    def test_rows_match_the_list_endpoints(self):
        body = self.get(DEAN, "admin-api-dashboard")
        self.assertEqual(body["recent_applications"], self.results(DEAN, "admin-api-applications", page_size=5))
        self.assertEqual(
            body["upcoming_events"], self.results(DEAN, "admin-api-events", when="upcoming", page_size=4)
        )

    def test_association_admin_overview(self):
        body = self.get(ASSOCIATION_ADMIN, "admin-api-dashboard", {"association": self.beta.pk})
        self.assertEqual(
            body["counts"],
            {
                "members": 1,
                "active_memberships": 1,
                "applications_to_review": 6,
                "upcoming_events": 5,
                "open_feedback": 1,
            },
        )
        self.assertEqual(body["finance"], {"total_collected": "30.00", "total_outstanding": "70.00"})
        self.assertEqual([row["association"]["id"] for row in body["memberships_by_association"]], [self.alpha.pk])

    def test_finance_needs_the_payments_key(self):
        for role in (DEAN, GUILD):
            body = self.get(role, "admin-api-dashboard")
            self.assertEqual(set(body), DASHBOARD_KEYS)
            self.assertIsNone(body["finance"])
            self.assertNotIn(None, body["counts"].values())


class AdminDashboardEmptyTests(AdminApiTestCase):
    def test_money_and_lists_without_data(self):
        body = self.get(ASSOCIATION_ADMIN, "admin-api-dashboard")
        self.assertEqual(body["finance"], {"total_collected": "0.00", "total_outstanding": "0.00"})
        self.assertEqual((body["recent_applications"], body["upcoming_events"]), ([], []))


class AdminAssociationTests(AdminApiTestCase):
    def setUp(self):
        for number in range(3):
            Membership.objects.create(member=self.make_member(), association=self.alpha, status="inactive")
            self.make_event(self.alpha, days=number + 1)
        self.make_event(self.alpha, days=-1)
        Fee.objects.create(association=self.alpha, fee_type="membership", amount=Decimal("120.00"))
        Fee.objects.create(association=self.alpha, fee_type="subscription", amount=Decimal("5.00"))
        Association.objects.create(name="Charlie")

    def test_rows_are_not_inflated_by_joins(self):
        rows = self.results(DEAN, "admin-api-associations")
        self.assertEqual([row["name"] for row in rows], ["Alpha", "Beta", "Charlie"])
        self.assertEqual(set(rows[0]), ASSOCIATION_KEYS)
        self.assertEqual(
            rows[0],
            {
                "id": self.alpha.pk,
                "name": "Alpha",
                "association_type": "academic",
                "faculty": {"id": self.science.pk, "name": "Science"},
                "member_count": 4,
                "upcoming_event_count": 3,
                "membership_fee": "120.00",
            },
        )
        self.assertEqual((rows[1]["association_type"], rows[1]["faculty"]), ("non_academic", None))
        self.assertEqual(
            (rows[2]["member_count"], rows[2]["upcoming_event_count"], rows[2]["membership_fee"]), (0, 0, None)
        )

    def test_search_and_ordering(self):
        def names(**query):
            return [row["name"] for row in self.results(GUILD, "admin-api-associations", **query)]

        self.assertEqual(names(search="science"), ["Alpha"])
        self.assertEqual(names(ordering="member_count"), ["Charlie", "Beta", "Alpha"])
        self.assertEqual(names(ordering="-upcoming_event_count")[0], "Alpha")
        self.assertEqual(names(ordering="-name"), ["Charlie", "Beta", "Alpha"])


class AdminMemberTests(AdminApiTestCase):
    def test_row_and_detail_shape(self):
        row = self.results(DEAN, "admin-api-members", search="ann")[0]
        self.assertEqual(set(row), MEMBER_KEYS)
        self.assertEqual((row["full_name"], row["member_type_display"]), ("Ann Tester", "Student"))
        self.assertEqual(row["course"], {"id": self.course.pk, "name": "Computing"})
        self.assertEqual(row["faculty"], {"id": self.science.pk, "name": "Science"})
        self.assertEqual([item["association"]["name"] for item in row["memberships"]], ["Alpha", "Beta"])
        self.assertEqual(set(row["memberships"][0]), {"id", "association", "status", "status_display"})

        detail = self.get(DEAN, "admin-api-member-detail", args=(self.ann.pk,))
        self.assertEqual(set(detail), MEMBER_KEYS | {"phone", "nationality", "photo", "created_at"})
        self.assertEqual((detail["photo"], detail["nationality"]), (None, ""))
        self.assertEqual(
            set(detail["memberships"][0]), {"id", "association", "status", "status_display", "joined_at"}
        )
        self.get(DEAN, "admin-api-member-detail", args=(987654321,), status=404)

    def test_national_id_is_never_exposed_or_searchable(self):
        member = self.make_member(
            "Ext", member_type="external", registration_number=None, national_id_number="CM123SECRET", course=None
        )
        detail = self.get(SUPERUSER, "admin-api-member-detail", args=(member.pk,))
        self.assertNotIn("CM123SECRET", str(detail))
        self.assertEqual((detail["registration_number"], detail["course"], detail["faculty"]), (None, None, None))
        self.assertEqual(self.ids(SUPERUSER, "admin-api-members", search="CM123"), [])

    def test_photo_is_an_absolute_url_and_own_faculty_wins(self):
        Member.objects.filter(pk=self.ann.pk).update(photo="members/photos/ann.png", faculty=self.law)
        detail = self.get(DEAN, "admin-api-member-detail", args=(self.ann.pk,))
        self.assertEqual(detail["photo"], "http://testserver/media/members/photos/ann.png")
        self.assertEqual(detail["faculty"]["name"], "Law")

    def test_search_ordering_and_no_duplicates(self):
        def names(role=DEAN, **query):
            return [row["first_name"] for row in self.results(role, "admin-api-members", **query)]

        self.assertEqual(names(), ["Ann", "Bob"])
        self.assertEqual(names(ordering="-first_name"), ["Bob", "Ann"])
        self.assertEqual(names(search=self.bob.registration_number), ["Bob"])
        self.assertEqual(names(search="bob nobody"), [])
        self.assertEqual(names(association=self.beta.pk), ["Ann", "Bob"])
        self.assertEqual(names(ASSOCIATION_ADMIN), ["Ann"])
