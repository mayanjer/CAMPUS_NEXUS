from campus_nexus.models import AuditLog, Event, EventRegistration, Notification
from campus_nexus.tests.admin_api_base import (
    ASSOCIATION_ADMIN,
    DEAN,
    GUILD,
    REF_KEYS,
    SUPERUSER,
    AdminApiTestCase,
)

EVENT_KEYS = {"id", "title", "description", "event_date", "venue", "association", "created_at"}


class AdminEventListTests(AdminApiTestCase):
    def setUp(self):
        self.later = self.make_event(self.alpha, "Zumba", days=9, venue="Gym")
        self.soon = self.make_event(self.beta, "Quiz", days=1, description="Trivia night")
        self.past = self.make_event(self.alpha, "Alumni day", days=-3)

    def ids_for(self, role=DEAN, **query):
        return self.ids(role, "admin-api-events", **query)

    def test_when_filter_and_default_order(self):
        newest_first = [self.later.pk, self.soon.pk, self.past.pk]
        self.assertEqual(self.ids_for(), newest_first)
        self.assertEqual(self.ids_for(when="all"), newest_first)
        self.assertEqual(self.ids_for(when=""), newest_first)
        self.assertEqual(self.ids_for(when="upcoming"), [self.soon.pk, self.later.pk])
        self.assertEqual(self.ids_for(when="past"), [self.past.pk])
        self.assertEqual(self.ids_for(when="someday"), [])

    def test_search_scope_and_ordering(self):
        self.assertEqual(self.ids_for(search="gym"), [self.later.pk])
        self.assertEqual(self.ids_for(search="trivia"), [self.soon.pk])
        self.assertEqual(self.ids_for(ordering="title"), [self.past.pk, self.soon.pk, self.later.pk])
        self.assertEqual(self.ids_for(ASSOCIATION_ADMIN, when="upcoming"), [self.later.pk])

    def test_detail_shape_and_query_parameters_do_not_affect_it(self):
        body = self.get(DEAN, "admin-api-event-detail", {"search": "nothing", "when": "past"}, args=(self.soon.pk,))
        self.assertEqual(set(body), EVENT_KEYS)
        self.assertEqual(set(body["association"]), REF_KEYS)
        self.assertEqual(self.results(DEAN, "admin-api-events", when="upcoming")[0], body)
        self.get(DEAN, "admin-api-event-detail", args=(987654321,), status=404)


class AdminEventWriteTests(AdminApiTestCase):
    def body(self, **extra):
        return {
            "title": " Hackathon ",
            "description": "Bring a laptop",
            "event_date": "2030-05-01T09:00:00",
            "venue": "Lab 2",
            **extra,
        }

    def create(self, role, status=201, **extra):
        return self.call(role, "post", "admin-api-events", self.body(**extra), status=status)

    def change(self, role, method, event, data=None, status=200):
        return self.call(role, method, "admin-api-event-detail", data, args=(event.pk,), status=status)

    def test_create_notifies_active_members_and_is_audited(self):
        with self.captureOnCommitCallbacks(execute=True):
            row = self.create(GUILD, association=self.alpha.pk)
        self.assertEqual(set(row), EVENT_KEYS)
        self.assertEqual((row["title"], row["event_date"]), ("Hackathon", "2030-05-01T09:00:00Z"))
        self.assertEqual(row["association"], {"id": self.alpha.pk, "name": "Alpha"})
        entry = AuditLog.objects.get(action="event_created")
        self.assertEqual((entry.actor, entry.object_id), (self.users[GUILD], str(row["id"])))
        self.assertEqual(Notification.objects.get().recipient, self.users["member"])
        self.assertIsNone(Event.objects.get().posted_by)

    def test_association_admin_is_pinned_to_their_association(self):
        for value in (self.beta.pk, "junk", None, 987654321):
            with self.subTest(value=value):
                row = self.create(ASSOCIATION_ADMIN, association=value)
                self.assertEqual(row["association"]["id"], self.alpha.pk)
        event = Event.objects.latest("pk")
        for method, data in (("put", self.body(association=self.beta.pk)), ("patch", {"association": self.beta.pk})):
            self.assertEqual(self.change(ASSOCIATION_ADMIN, method, event, data)["association"]["id"], self.alpha.pk)

    def test_validation(self):
        self.assertEqual(self.create(GUILD, 400), {"association": ["This field is required."]})
        self.assertEqual(set(self.create(GUILD, 400, association=987654321)), {"association"})
        self.assertEqual(set(self.create(GUILD, 400, association=None)), {"association"})
        body = self.call(GUILD, "post", "admin-api-events", {}, status=400)
        self.assertEqual(set(body), {"title", "description", "event_date", "venue", "association"})
        for field, value in (
            ("title", " "),
            ("title", "x" * 201),
            ("title", "a\x00b"),
            ("description", ""),
            ("venue", "x" * 151),
            ("venue", None),
            ("event_date", "soon"),
            ("event_date", None),
        ):
            with self.subTest(field=field, value=value):
                self.assertEqual(set(self.create(ASSOCIATION_ADMIN, 400, **{field: value})), {field})
        self.assertEqual(Event.objects.count(), 0)

    def test_protected_fields_are_ignored(self):
        row = self.create(ASSOCIATION_ADMIN, id=999, posted_by=self.bob_beta.pk, created_at="2000-01-01T00:00:00Z")
        event = Event.objects.get(pk=row["id"])
        self.assertNotEqual(event.pk, 999)
        self.assertIsNone(event.posted_by)
        self.assertNotEqual(event.created_at.year, 2000)

    def test_update(self):
        event = self.make_event(self.alpha)
        row = self.change(GUILD, "patch", event, {"title": "Renamed"})
        self.assertEqual((set(row), row["title"], row["venue"]), (EVENT_KEYS, "Renamed", "Main hall"))
        self.assertEqual(set(self.change(GUILD, "put", event, {"title": "x"}, 400)), {
            "description", "event_date", "venue", "association"
        })
        row = self.change(GUILD, "put", event, self.body(association=self.beta.pk, event_date="2020-01-01T00:00:00Z"))
        self.assertEqual((row["association"]["name"], row["event_date"]), ("Beta", "2020-01-01T00:00:00Z"))
        self.assertEqual(AuditLog.objects.filter(action="event_updated").count(), 2)

    def test_association_is_fixed_once_a_member_posted_the_event(self):
        event = self.make_event(self.alpha, posted_by=self.ann_alpha)
        self.assertEqual(set(self.change(GUILD, "patch", event, {"association": self.beta.pk}, 400)), {"association"})
        self.change(GUILD, "patch", event, {"association": self.alpha.pk, "title": "Same place"})
        event.refresh_from_db()
        self.assertEqual((event.association, event.posted_by), (self.alpha, self.ann_alpha))

    def test_delete(self):
        event = self.make_event(self.alpha)
        EventRegistration.objects.create(event=event, member=self.ann)
        self.assertIsNone(self.change(ASSOCIATION_ADMIN, "delete", event, status=204))
        self.assertFalse(EventRegistration.objects.exists())
        entry = AuditLog.objects.get(action="event_deleted")
        self.assertEqual((entry.object_id, entry.association), (str(event.pk), self.alpha))
        self.change(SUPERUSER, "delete", event, status=404)
