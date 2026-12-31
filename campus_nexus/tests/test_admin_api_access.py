"""Who may call what: the role and permission matrix, scoping and hostile requests."""

import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework_simplejwt.tokens import AccessToken

from campus_nexus.api.admin.access import ALL_PERMISSIONS, ROLE_PERMISSIONS, resolve_admin_access
from campus_nexus.api.admin.permissions import admin_permission
from campus_nexus.models import AssociationAdmin, Dean, Guild, Membership, Payment
from campus_nexus.tests.admin_api_base import (
    ASSOCIATION_ADMIN,
    DEAN,
    GUILD,
    OUTSIDERS,
    PAGE_KEYS,
    ROLES,
    SUPERUSER,
    AdminApiTestCase,
)

EVERYONE = set(ROLES)
WRITERS = {SUPERUSER, GUILD, ASSOCIATION_ADMIN}
TREASURERS = {SUPERUSER, ASSOCIATION_ADMIN}

LISTS = {
    "admin-api-associations": {SUPERUSER, DEAN, GUILD},
    "admin-api-members": EVERYONE,
    "admin-api-applications": EVERYONE,
    "admin-api-events": EVERYONE,
    "admin-api-payments": TREASURERS,
    "admin-api-memberships": TREASURERS,
    "admin-api-announcements": EVERYONE,
    "admin-api-feedback": EVERYONE,
}


class AdminApiPermissionMatrixTests(AdminApiTestCase):
    def setUp(self):
        self.event = self.make_event(self.alpha)
        self.announcement = self.make_announcement(self.alpha)
        self.feedback = self.make_feedback(self.alpha, self.ann)
        self.application = self.make_application(self.bob, self.alpha)

    def assert_access(self, method, name, allowed, *, args=(), allowed_status=200, data=None):
        with self.subTest(method=method, name=name):
            body = self.call(None, method, name, data, args=args, status=401)
            self.assertEqual(set(body), {"detail"})
            for role in ROLES + OUTSIDERS:
                with self.subTest(role=role):
                    status = allowed_status if role in allowed else 403
                    body = self.call(role, method, name, data, args=args, status=status)
                    if status == 403:
                        self.assertEqual(set(body), {"detail"})

    def test_permission_keys_match_the_documented_role_table(self):
        views = {
            "dashboard.view",
            "associations.view",
            "members.view",
            "applications.view",
            "events.view",
            "announcements.view",
            "feedback.view",
        }
        writes = {"applications.review", "events.manage", "announcements.manage", "feedback.respond"}
        payments = {"payments.view", "payments.record"}
        self.assertEqual(set(ALL_PERMISSIONS), views | writes | payments)
        self.assertEqual(set(ROLE_PERMISSIONS[SUPERUSER]), views | writes | payments)
        self.assertEqual(set(ROLE_PERMISSIONS[DEAN]), views)
        self.assertEqual(set(ROLE_PERMISSIONS[GUILD]), views | writes)
        self.assertEqual(
            set(ROLE_PERMISSIONS[ASSOCIATION_ADMIN]), (views | writes | payments) - {"associations.view"}
        )

    def test_read_endpoints(self):
        self.assert_access("get", "admin-api-me", EVERYONE)
        self.assert_access("get", "admin-api-dashboard", EVERYONE)
        for name, allowed in LISTS.items():
            self.assert_access("get", name, allowed)
        self.assert_access("get", "admin-api-member-detail", EVERYONE, args=(self.ann.pk,))
        self.assert_access("get", "admin-api-event-detail", EVERYONE, args=(self.event.pk,))
        self.assert_access("get", "admin-api-announcement-detail", EVERYONE, args=(self.announcement.pk,))
        self.assert_access("get", "admin-api-feedback-detail", EVERYONE, args=(self.feedback.pk,))

    def test_write_endpoints(self):
        """An empty body reaches validation (400) only for roles that hold the key."""
        cases = (
            ("post", "admin-api-events", WRITERS, ()),
            ("put", "admin-api-event-detail", WRITERS, (self.event.pk,)),
            ("post", "admin-api-announcements", WRITERS, ()),
            ("put", "admin-api-announcement-detail", WRITERS, (self.announcement.pk,)),
            ("post", "admin-api-application-reject", WRITERS, (self.application.pk,)),
            ("post", "admin-api-feedback-respond", WRITERS, (self.feedback.pk,)),
            ("post", "admin-api-payments", TREASURERS, ()),
        )
        for method, name, allowed, args in cases:
            self.assert_access(method, name, allowed, args=args, allowed_status=400, data={})
        for name, pk in (
            ("admin-api-event-detail", self.event.pk),
            ("admin-api-announcement-detail", self.announcement.pk),
        ):
            self.assert_access("patch", name, WRITERS, args=(pk,), data={})
            self.assert_access("delete", name, WRITERS, args=(0,), allowed_status=404)
        self.assert_access(
            "post", "admin-api-application-approve", WRITERS, args=(0,), allowed_status=404
        )

    def test_permission_is_checked_before_the_row(self):
        for name in ("admin-api-application-approve", "admin-api-application-reject", "admin-api-feedback-respond"):
            self.call(DEAN, "post", name, {}, args=(0,), status=403)

    def test_unsupported_methods_return_405(self):
        self.call(SUPERUSER, "post", "admin-api-associations", {}, status=405)
        self.call(SUPERUSER, "delete", "admin-api-member-detail", args=(self.ann.pk,), status=405)
        self.call(SUPERUSER, "patch", "admin-api-payments", {}, status=405)
        self.call(SUPERUSER, "post", "admin-api-memberships", {}, status=405)
        self.call(SUPERUSER, "get", "admin-api-application-approve", args=(self.application.pk,), status=405)

    def test_unknown_permission_key_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            admin_permission("events.veiw")


class AdminApiRoleResolutionTests(AdminApiTestCase):
    def me(self, user):
        token = AccessToken.for_user(user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return self.client.get(reverse("admin-api-me"))

    def test_the_most_restrictive_role_wins_for_users_with_several(self):
        user = self.users[ASSOCIATION_ADMIN]
        Guild.objects.create(user=user)
        self.assertEqual(resolve_admin_access(user).role, GUILD)
        self.assertIsNone(resolve_admin_access(user).association_id)
        Dean.objects.create(user=user)
        self.assertEqual(resolve_admin_access(user).role, DEAN)
        user.is_superuser = True
        self.assertEqual(resolve_admin_access(user).role, SUPERUSER)

    def test_clearing_is_staff_revokes_access(self):
        user = self.users[GUILD]
        self.assertEqual(self.me(user).status_code, 200)
        get_user_model().objects.filter(pk=user.pk).update(is_staff=False)
        self.assertEqual(self.me(user).status_code, 403)

    def test_removing_the_role_revokes_access_for_live_tokens(self):
        user = self.users[ASSOCIATION_ADMIN]
        AssociationAdmin.objects.filter(user=user).delete()
        self.assertEqual(self.me(user).status_code, 403)

    def test_inactive_user_is_unauthenticated(self):
        user = self.users[SUPERUSER]
        get_user_model().objects.filter(pk=user.pk).update(is_active=False)
        self.assertEqual(self.me(user).status_code, 401)


class AdminApiScopingTests(AdminApiTestCase):
    def setUp(self):
        self.event = self.make_event(self.beta, "Beta event")
        self.announcement = self.make_announcement(self.beta, title="Beta notice")
        self.feedback = self.make_feedback(self.beta, self.bob, "Beta feedback")
        self.application = self.make_application(self.make_member("Carl"), self.beta)
        charge = self.make_charge(self.bob_beta, "50.00")
        self.payment = Payment.objects.create(
            charge=charge, membership=self.bob_beta, amount_paid=Decimal("10.00"), reference_code="BETA-REF"
        )

    def test_rows_of_other_associations_never_appear_in_lists(self):
        hostile_queries = (
            {},
            {"association": self.beta.pk},
            {"association": "all"},
            {"search": "Beta"},
            {"search": "Bob"},
            {"search": "BETA-REF"},
            {"ordering": "association__name"},
            {"page_size": 100, "association": self.beta.pk, "search": "e"},
        )
        own = {"admin-api-members": {self.ann.pk}, "admin-api-memberships": {self.ann_alpha.pk}}
        for name, allowed in LISTS.items():
            if ASSOCIATION_ADMIN not in allowed:
                continue
            for query in hostile_queries:
                with self.subTest(name=name, query=query):
                    ids = set(self.ids(ASSOCIATION_ADMIN, name, **query))
                    self.assertLessEqual(ids, own.get(name, set()))
                    if "search" not in query:
                        self.assertEqual(ids, own.get(name, set()))

    def test_member_rows_hide_other_associations(self):
        row = self.results(ASSOCIATION_ADMIN, "admin-api-members")[0]
        self.assertEqual([item["association"]["id"] for item in row["memberships"]], [self.alpha.pk])
        detail = self.get(ASSOCIATION_ADMIN, "admin-api-member-detail", args=(self.ann.pk,))
        self.assertEqual([item["association"]["id"] for item in detail["memberships"]], [self.alpha.pk])
        detail = self.get(DEAN, "admin-api-member-detail", args=(self.ann.pk,))
        self.assertEqual(len(detail["memberships"]), 2)

    def test_out_of_scope_rows_look_missing(self):
        cases = (
            ("get", "admin-api-member-detail", self.bob.pk),
            ("get", "admin-api-event-detail", self.event.pk),
            ("put", "admin-api-event-detail", self.event.pk),
            ("patch", "admin-api-event-detail", self.event.pk),
            ("delete", "admin-api-event-detail", self.event.pk),
            ("get", "admin-api-announcement-detail", self.announcement.pk),
            ("put", "admin-api-announcement-detail", self.announcement.pk),
            ("patch", "admin-api-announcement-detail", self.announcement.pk),
            ("delete", "admin-api-announcement-detail", self.announcement.pk),
            ("get", "admin-api-feedback-detail", self.feedback.pk),
            ("post", "admin-api-feedback-respond", self.feedback.pk),
            ("post", "admin-api-application-approve", self.application.pk),
            ("post", "admin-api-application-reject", self.application.pk),
        )
        for method, name, pk in cases:
            with self.subTest(method=method, name=name):
                hidden = self.call(ASSOCIATION_ADMIN, method, name, {}, args=(pk,), status=404)
                missing = self.call(ASSOCIATION_ADMIN, method, name, {}, args=(987654321,), status=404)
                self.assertEqual(hidden, missing)
        self.event.refresh_from_db()
        self.announcement.refresh_from_db()
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "pending_approval")

    def test_an_admin_with_no_rows_in_scope_sees_nothing_of_a_shared_member(self):
        Membership.objects.filter(pk=self.ann_alpha.pk).delete()
        self.assertEqual(self.ids(ASSOCIATION_ADMIN, "admin-api-members"), [])
        self.get(ASSOCIATION_ADMIN, "admin-api-member-detail", args=(self.ann.pk,), status=404)

    def test_global_roles_can_filter_by_association(self):
        self.assertEqual(self.ids(DEAN, "admin-api-events", association=self.beta.pk), [self.event.pk])
        self.assertEqual(self.ids(DEAN, "admin-api-events", association=self.alpha.pk), [])
        self.assertEqual(self.ids(DEAN, "admin-api-members", association=self.alpha.pk), [self.ann.pk])
        self.assertEqual(self.ids(SUPERUSER, "admin-api-payments", association=self.beta.pk), [self.payment.pk])
        self.assertEqual(self.ids(SUPERUSER, "admin-api-payments", association=self.alpha.pk), [])
        for value in ("x", "1.5", "-1", "9" * 40, "9" * 5000, "\x00"):
            with self.subTest(value=value[:20]):
                self.assertEqual(self.ids(DEAN, "admin-api-events", association=value), [])


class AdminApiListConventionTests(AdminApiTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.events = [cls.make_event(cls.alpha, f"Event {number:03d}") for number in range(105)]

    def test_pagination_defaults_caps_and_links(self):
        name = "admin-api-events"
        page = self.get(DEAN, name)
        self.assertEqual((page["count"], len(page["results"]), page["previous"]), (105, 20, None))
        self.assertIn("page=2", page["next"])
        self.assertEqual(len(self.results(DEAN, name, page_size=5)), 5)
        self.assertEqual(len(self.results(DEAN, name, page_size=1000)), 100)
        for value in ("0", "-1", "x", "9" * 5000):
            self.assertEqual(len(self.results(DEAN, name, page_size=value)), 20)
        self.assertEqual(len(self.results(DEAN, name, page="last")), 5)
        for value in ("0", "-1", "7", "x", "9" * 5000):
            with self.subTest(page=value[:10]):
                self.assertEqual(set(self.get(DEAN, name, {"page": value}, status=404)), {"detail"})

    def test_pages_never_repeat_or_skip_rows_with_equal_sort_values(self):
        type(self.events[0]).objects.update(title="Same")
        seen = []
        for page in range(1, 7):
            seen += self.ids(DEAN, "admin-api-events", ordering="title", page=page)
        self.assertEqual(sorted(seen), sorted(event.pk for event in self.events))

    def test_unlisted_ordering_fields_are_ignored(self):
        default = self.ids(DEAN, "admin-api-events")
        for value in ("association__name", "posted_by__member__national_id_number", "--title", ",", "\x00", "?"):
            with self.subTest(value=value):
                self.assertEqual(self.ids(DEAN, "admin-api-events", ordering=value), default)

    def test_search_terms_are_combined_and_capped(self):
        self.assertEqual(self.ids(DEAN, "admin-api-events", search="event 007"), [self.events[7].pk])
        self.assertEqual(self.ids(DEAN, "admin-api-events", search="event nowhere"), [])
        self.assertEqual(self.get(DEAN, "admin-api-events", {"search": "e " * 3000})["count"], 105)
        for value in ("%", "_", "'; --"):
            self.assertEqual(self.ids(DEAN, "admin-api-events", search=value), [])


class AdminApiHostileRequestTests(AdminApiTestCase):
    """Every malformed request must be answered with a client error, never a 500."""

    def setUp(self):
        self.make_charge(self.ann_alpha, "100.00")
        event = self.make_event(self.alpha)
        announcement = self.make_announcement(self.alpha)
        feedback = self.make_feedback(self.alpha, self.ann)
        application = self.make_application(self.bob, self.alpha)
        event_body = {
            "title": "T",
            "description": "D",
            "event_date": "2030-01-01T00:00:00Z",
            "venue": "V",
            "association": self.alpha.pk,
        }
        announcement_body = {
            "title": "T",
            "message": "M",
            "audience": "association",
            "association": self.alpha.pk,
            "is_published": False,
        }
        payment_body = {
            "membership": self.ann_alpha.pk,
            "amount_paid": "1.00",
            "payment_method": "cash",
            "reference_code": "",
            "paid_at": "2026-01-01",
            "note": "",
        }
        self.targets = (
            ("post", reverse("admin-api-events"), event_body),
            ("patch", reverse("admin-api-event-detail", args=(event.pk,)), event_body),
            ("post", reverse("admin-api-announcements"), announcement_body),
            ("patch", reverse("admin-api-announcement-detail", args=(announcement.pk,)), announcement_body),
            ("post", reverse("admin-api-payments"), payment_body),
            ("post", reverse("admin-api-feedback-respond", args=(feedback.pk,)), {"status": "open"}),
            ("post", reverse("admin-api-application-reject", args=(application.pk,)), {"reason": ""}),
        )
        self.superuser = self.client_for(SUPERUSER)
        self.superuser.raise_request_exception = False

    def send(self, method, url, body, content_type="application/json"):
        return self.superuser.generic(method.upper(), url, body, content_type=content_type)

    def test_hostile_field_values(self):
        values = (
            "null",
            "true",
            "-1",
            "1e999",
            "-1e999",
            "NaN",
            '"NaN"',
            '"Infinity"',
            '"sNaN"',
            "1" + "0" * 40,
            "1" + "0" * 5000,
            '""',
            '"\\u0000"',
            '"\\ud800"',
            "[]",
            "{}",
            '["\\ud800"]',
            json.dumps("x" * 5000),
            '"0001-01-01T00:00:00+14:00"',
            '"9999-12-31T23:59:59-14:00"',
            '"2026-02-30"',
        )
        for method, url, body in self.targets:
            for field in body:
                for value in values:
                    parts = [f'"{key}": {value if key == field else json.dumps(item)}' for key, item in body.items()]
                    with self.subTest(method=method, url=url, field=field, value=value[:30]):
                        response = self.send(method, url, "{" + ", ".join(parts) + "}")
                        self.assertLess(response.status_code, 500)

    def test_malformed_bodies(self):
        bodies = ("", "{", "[", "null", "1", '"text"', "[]", "[{}]", "[" * 200000, '{"a":' * 100000, '{"a": 1e999}')
        for method, url, _body in self.targets:
            for body in bodies:
                with self.subTest(method=method, url=url, body=body[:20]):
                    response = self.send(method, url, body)
                    if method == "patch" and body == "":
                        self.assertEqual(response.status_code, 200)
                    else:
                        self.assertEqual(response.status_code, 400)
                        self.assertIsInstance(response.json(), dict)

    def test_unusual_content_types(self):
        surrogate_form = '--x\r\nContent-Disposition: form-data; name="{}"\r\n\r\n+2AA-\r\n--x--\r\n'
        for method, url, body in self.targets:
            with self.subTest(method=method, url=url):
                self.assertEqual(self.send(method, url, "<a/>", "text/xml").status_code, 415)
                self.assertEqual(self.send(method, url, "a", "multipart/form-data").status_code, 400)
                for charset in ("rot13", "base64", "utf-16", "unknown"):
                    response = self.send(method, url, json.dumps(body), f"application/json; charset={charset}")
                    self.assertLess(response.status_code, 500)
                for field in body:
                    response = self.send(
                        method, url, surrogate_form.format(field), "multipart/form-data; boundary=x; charset=utf-7"
                    )
                    self.assertLess(response.status_code, 500)

    def test_identifiers_too_large_for_the_database_are_missing_rows(self):
        huge = 10**40
        for name in ("member", "event", "announcement", "feedback"):
            self.get(SUPERUSER, f"admin-api-{name}-detail", args=(huge,), status=404)
        for name in ("application-approve", "application-reject", "feedback-respond"):
            self.call(SUPERUSER, "post", f"admin-api-{name}", {}, args=(huge,), status=404)

    def test_browsable_and_metadata_requests_work(self):
        for name in LISTS:
            url = reverse(name)
            with self.subTest(name=name):
                self.assertEqual(self.superuser.get(url, HTTP_ACCEPT="text/html").status_code, 200)
                self.assertEqual(self.superuser.options(url).status_code, 200)
                self.assertEqual(self.superuser.head(url).status_code, 200)


class AdminApiQueryCountTests(AdminApiTestCase):
    def grow(self, count):
        for _ in range(count):
            for association in (self.alpha, self.beta):
                member = self.make_member("Grown")
                membership = Membership.objects.create(member=member, association=association)
                if association == self.alpha:
                    Membership.objects.create(member=member, association=self.beta)
                self.make_event(association)
                self.make_announcement(association, posted_by=self.users[SUPERUSER])
                self.make_feedback(association, member, responded_by=self.users[SUPERUSER])
                self.make_application(
                    member, association, status="active", membership=membership, reviewed_by=self.users[SUPERUSER]
                )
                charge = self.make_charge(membership, "50.00")
                self.make_charge(membership, "5.00")
                Payment.objects.create(
                    charge=charge,
                    membership=membership,
                    amount_paid=Decimal("20.00"),
                    recorded_by=self.users[SUPERUSER],
                )

    def query_counts(self):
        counts = {}
        for role in (SUPERUSER, ASSOCIATION_ADMIN):
            for name, allowed in {**LISTS, "admin-api-dashboard": EVERYONE}.items():
                if role in allowed:
                    client = self.client_for(role)
                    with CaptureQueriesContext(connection) as queries:
                        body = client.get(reverse(name), {"page_size": 100}).json()
                    counts[role, name] = len(queries)
                    self.assertTrue(PAGE_KEYS <= set(body) or "counts" in body)
        return counts

    def test_query_counts_do_not_grow_with_rows(self):
        self.grow(1)
        before = self.query_counts()
        self.grow(4)
        self.assertEqual(self.query_counts(), before)
        self.assertLessEqual(max(before.values()), 16)
