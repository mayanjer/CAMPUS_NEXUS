from campus_nexus.models import Announcement, AuditLog, Notification
from campus_nexus.tests.admin_api_base import (
    ASSOCIATION_ADMIN,
    DEAN,
    GUILD,
    REF_KEYS,
    STAFF_KEYS,
    SUPERUSER,
    AdminApiTestCase,
)

ANNOUNCEMENT_KEYS = {
    "id",
    "title",
    "message",
    "audience",
    "audience_display",
    "association",
    "faculty",
    "is_published",
    "created_at",
    "posted_by",
}


class AdminAnnouncementVisibilityTests(AdminApiTestCase):
    def setUp(self):
        self.own = self.make_announcement(self.alpha, title="Own", posted_by=self.users[GUILD])
        self.draft = self.make_announcement(self.alpha, title="Draft", is_published=False)
        self.other = self.make_announcement(self.beta, title="Other")
        self.everyone = self.make_announcement(audience="all", title="Everyone", message="Welcome back")
        # A guild-wide row may carry an association; that must not expose it.
        self.guild_wide = self.make_announcement(self.alpha, audience="guild", title="Guild")

    def test_visibility_per_role(self):
        everything = {self.own.pk, self.draft.pk, self.other.pk, self.everyone.pk, self.guild_wide.pk}
        expected = {
            SUPERUSER: everything,
            GUILD: everything,
            DEAN: everything - {self.draft.pk},
            ASSOCIATION_ADMIN: {self.own.pk, self.draft.pk},
        }
        for role, visible in expected.items():
            self.assertEqual(set(self.ids(role, "admin-api-announcements")), visible)
            for pk in everything:
                with self.subTest(role=role, pk=pk):
                    status = 200 if pk in visible else 404
                    self.get(role, "admin-api-announcement-detail", args=(pk,), status=status)

    def test_association_admin_cannot_write_wider_announcements(self):
        for announcement in (self.other, self.everyone, self.guild_wide):
            for method in ("patch", "put", "delete"):
                self.call(
                    ASSOCIATION_ADMIN, method, "admin-api-announcement-detail", {}, args=(announcement.pk,), status=404
                )

    def test_row_shape_search_and_ordering(self):
        rows = {row["title"]: row for row in self.results(DEAN, "admin-api-announcements")}
        self.assertEqual(set(rows["Own"]), ANNOUNCEMENT_KEYS)
        self.assertEqual(set(rows["Own"]["association"]), REF_KEYS)
        self.assertEqual(set(rows["Own"]["posted_by"]), STAFF_KEYS)
        self.assertEqual(rows["Own"]["audience_display"], "Specific Association")
        self.assertEqual((rows["Everyone"]["association"], rows["Everyone"]["posted_by"]), (None, None))
        self.assertEqual(self.ids(DEAN, "admin-api-announcements", search="welcome"), [self.everyone.pk])
        self.assertEqual(self.ids(DEAN, "admin-api-announcements", search="draft"), [])
        titles = [row["title"] for row in self.results(GUILD, "admin-api-announcements", ordering="title")]
        self.assertEqual(titles, sorted(titles))


class AdminAnnouncementWriteTests(AdminApiTestCase):
    def create(self, role=GUILD, status=201, **extra):
        data = {"title": "Notice", "message": "Read this", **extra}
        return self.call(role, "post", "admin-api-announcements", data, status=status)

    def change(self, role, method, pk, data=None, status=200, **extra):
        return self.call(role, method, "admin-api-announcement-detail", data, args=(pk,), status=status, **extra)

    def test_create_for_everyone(self):
        with self.captureOnCommitCallbacks(execute=True):
            row = self.create(audience="all", association=self.alpha.pk, posted_by=self.users[DEAN].pk)
        self.assertEqual(set(row), ANNOUNCEMENT_KEYS)
        self.assertEqual((row["audience"], row["association"], row["is_published"]), ("all", None, True))
        self.assertEqual(row["posted_by"], {"id": self.users[GUILD].pk, "full_name": "Grace Guild"})
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(AuditLog.objects.get(action="announcement_created").object_id, str(row["id"]))

    def test_validation(self):
        self.assertEqual(self.create(status=400), {"audience": ["This field is required."]})
        self.assertEqual(
            self.create(status=400, audience="association"),
            {"association": ["Select an association for this audience."]},
        )
        for field, value in (
            ("audience", "faculty"),
            ("audience", "nobody"),
            ("audience", None),
            ("title", ""),
            ("title", "x" * 201),
            ("message", "  "),
            ("is_published", "maybe"),
            ("is_published", None),
            ("association", 987654321),
        ):
            with self.subTest(field=field, value=value):
                self.assertEqual(set(self.create(status=400, **{"audience": "all", field: value})), {field})
        self.assertEqual(Announcement.objects.count(), 0)

    def test_association_admin_is_pinned(self):
        for audience, association in (("all", self.beta.pk), ("bogus", "junk"), (None, None)):
            row = self.create(ASSOCIATION_ADMIN, audience=audience, association=association)
            self.assertEqual((row["audience"], row["association"]["id"]), ("association", self.alpha.pk))
            row = self.change(
                ASSOCIATION_ADMIN, "patch", row["id"], {"audience": "all", "association": self.beta.pk, "title": "New"}
            )
            self.assertEqual(
                (row["audience"], row["association"]["id"], row["title"]), ("association", self.alpha.pk, "New")
            )

    def test_publishing_a_draft_notifies_once(self):
        with self.captureOnCommitCallbacks(execute=True):
            row = self.create(ASSOCIATION_ADMIN, is_published=False)
        self.assertEqual((row["is_published"], Notification.objects.count()), (False, 0))
        for data in ({"is_published": True}, {"is_published": False}, {"is_published": True}):
            with self.captureOnCommitCallbacks(execute=True):
                self.change(ASSOCIATION_ADMIN, "patch", row["id"], data)
        self.assertEqual(Notification.objects.count(), 1)

    def test_put_without_is_published_keeps_the_state(self):
        for published in (True, False):
            announcement = self.make_announcement(self.alpha, is_published=published)
            row = self.change(ASSOCIATION_ADMIN, "put", announcement.pk, {"title": "T", "message": "M"})
            self.assertIs(row["is_published"], published)

    def test_form_encoded_bodies_do_not_unpublish(self):
        """DRF reads a boolean missing from form data as False; here it must mean "not supplied"."""
        data = {"title": "T", "message": "M", "audience": "all"}
        row = self.call(GUILD, "post", "admin-api-announcements", data, status=201, format="multipart")
        self.assertIs(row["is_published"], True)
        row = self.change(GUILD, "put", row["id"], data, format="multipart")
        self.assertIs(row["is_published"], True)
        row = self.change(GUILD, "patch", row["id"], {"is_published": "false"}, format="multipart")
        self.assertIs(row["is_published"], False)

    def test_changing_the_audience_clears_the_old_target(self):
        row = self.create(audience="association", association=self.alpha.pk)
        row = self.change(GUILD, "patch", row["id"], {"audience": "guild"})
        self.assertIsNone(row["association"])
        self.assertEqual(set(self.change(GUILD, "patch", row["id"], {"audience": "association"}, 400)), {"association"})
        row = self.change(GUILD, "patch", row["id"], {"audience": "association", "association": self.beta.pk})
        self.assertEqual(row["association"]["id"], self.beta.pk)
        self.assertEqual(
            set(self.change(GUILD, "patch", row["id"], {"association": None}, 400)), {"association"}
        )

    def test_an_existing_faculty_audience_can_be_kept_but_not_chosen(self):
        announcement = self.make_announcement(audience="faculty", faculty=self.science)
        row = self.change(GUILD, "patch", announcement.pk, {"title": "Edited", "audience": "faculty"})
        self.assertEqual(row["faculty"], {"id": self.science.pk, "name": "Science"})
        self.assertIsNone(self.change(GUILD, "patch", announcement.pk, {"audience": "all"})["faculty"])
        self.assertEqual(set(self.change(GUILD, "patch", announcement.pk, {"audience": "faculty"}, 400)), {"audience"})

    def test_editing_keeps_the_author(self):
        announcement = self.make_announcement(self.alpha, posted_by=self.users[SUPERUSER])
        row = self.change(ASSOCIATION_ADMIN, "patch", announcement.pk, {"title": "Edited", "posted_by": None})
        self.assertEqual(row["posted_by"]["id"], self.users[SUPERUSER].pk)
        self.assertEqual(AuditLog.objects.get(action="announcement_updated").actor, self.users[ASSOCIATION_ADMIN])

    def test_delete(self):
        announcement = self.make_announcement(self.alpha)
        self.assertIsNone(self.change(ASSOCIATION_ADMIN, "delete", announcement.pk, status=204))
        self.assertFalse(Announcement.objects.exists())
        self.assertEqual(AuditLog.objects.get(action="announcement_deleted").object_id, str(announcement.pk))
