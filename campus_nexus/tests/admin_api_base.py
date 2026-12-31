"""Shared fixtures for the admin API tests (test_admin_api_*.py)."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from campus_nexus.models import (
    Announcement,
    Association,
    AssociationAdmin,
    Charge,
    Course,
    Dean,
    Event,
    Faculty,
    Fee,
    Feedback,
    Guild,
    Member,
    Membership,
    MembershipApplication,
)

SUPERUSER, DEAN, GUILD, ASSOCIATION_ADMIN = "superuser", "dean", "guild", "association_admin"
ROLES = (SUPERUSER, DEAN, GUILD, ASSOCIATION_ADMIN)
# Signed-in users without an admin role.
OUTSIDERS = ("staff", "member")

PAGE_KEYS = {"count", "next", "previous", "results"}
REF_KEYS = {"id", "name"}
STAFF_KEYS = {"id", "full_name"}
MEMBER_REF_KEYS = {"id", "full_name", "registration_number", "email"}


class AdminApiTestCase(APITestCase):
    """One user per role, two associations, and factories for everything else.

    `alpha` is academic and belongs to the association admin; `beta` is not
    academic and is out of that admin's scope.
    """

    member_total = 0

    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.science = Faculty.objects.create(name="Science")
        cls.law = Faculty.objects.create(name="Law")
        cls.course = Course.objects.create(name="Computing", faculty=cls.science, duration_years=3)
        cls.alpha = Association.objects.create(name="Alpha", faculty=cls.science)
        cls.beta = Association.objects.create(name="Beta")
        cls.alpha_fee = Fee.objects.create(association=cls.alpha, fee_type="membership", amount=Decimal("100.00"))
        cls.beta_fee = Fee.objects.create(association=cls.beta, fee_type="membership", amount=Decimal("50.00"))

        def staff(username, **extra):
            return user_model.objects.create_user(username, f"{username}@example.com", is_staff=True, **extra)

        cls.users = {
            SUPERUSER: staff("root", is_superuser=True),
            DEAN: staff("dean"),
            GUILD: staff("guild", first_name="Grace", last_name="Guild"),
            ASSOCIATION_ADMIN: staff("alpha.admin"),
            "staff": staff("staff"),
            "member": user_model.objects.create_user("member", "member@example.com"),
        }
        Dean.objects.create(user=cls.users[DEAN])
        Guild.objects.create(user=cls.users[GUILD])
        AssociationAdmin.objects.create(user=cls.users[ASSOCIATION_ADMIN], association=cls.alpha)

        # Ann belongs to both associations, Bob only to beta.
        cls.ann = cls.make_member("Ann", user=cls.users["member"])
        cls.bob = cls.make_member("Bob")
        cls.ann_alpha = Membership.objects.create(member=cls.ann, association=cls.alpha)
        cls.ann_beta = Membership.objects.create(member=cls.ann, association=cls.beta)
        cls.bob_beta = Membership.objects.create(member=cls.bob, association=cls.beta)

    @classmethod
    def make_member(cls, first_name="Member", **extra):
        AdminApiTestCase.member_total += 1
        number = AdminApiTestCase.member_total
        values = {
            "first_name": first_name,
            "last_name": "Tester",
            "email": f"member{number}@example.com",
            "phone": "+256700000000",
            "registration_number": f"REG{number:05d}",
            "member_type": "student",
            "course": cls.course,
            **extra,
        }
        return Member.objects.create(**values)

    @staticmethod
    def make_application(member, association, **extra):
        return MembershipApplication.objects.create(member=member, association=association, **extra)

    @staticmethod
    def make_charge(membership, amount, **extra):
        return Charge.objects.create(
            membership=membership, association=membership.association, amount_due=Decimal(amount), **extra
        )

    @staticmethod
    def make_event(association, title="Meetup", days=2, **extra):
        return Event.objects.create(
            association=association,
            title=title,
            description=extra.pop("description", "Details"),
            venue=extra.pop("venue", "Main hall"),
            event_date=timezone.now() + timedelta(days=days),
            **extra,
        )

    @staticmethod
    def make_announcement(association=None, audience="association", title="Notice", **extra):
        return Announcement.objects.create(
            association=association, audience=audience, title=title, message=extra.pop("message", "Text"), **extra
        )

    @staticmethod
    def make_feedback(association=None, member=None, subject="Question", **extra):
        return Feedback.objects.create(
            association=association, member=member, subject=subject, message=extra.pop("message", "Text"), **extra
        )

    def client_for(self, role=None):
        client = APIClient()
        if role is not None:
            # A fresh instance per client, so no relation cached by another request is reused.
            client.force_authenticate(get_user_model().objects.get(pk=self.users[role].pk))
        return client

    def call(self, role, method, name, data=None, *, args=(), query=None, status=200, **extra):
        """Send a JSON request as `role` (None: anonymous) and return the body after checking the status."""
        url = reverse(name, args=args)
        client = self.client_for(role)
        if method in ("get", "head"):
            response = getattr(client, method)(url, query, **extra)
        else:
            response = getattr(client, method)(url, data, format=extra.pop("format", "json"), **extra)
        body = response.json() if response.content else None
        self.assertEqual(response.status_code, status, (role, method, url, data, body))
        return body

    def get(self, role, name, query=None, *, args=(), status=200):
        return self.call(role, "get", name, args=args, query=query, status=status)

    def results(self, role, name, **query):
        page = self.get(role, name, query)
        self.assertEqual(set(page), PAGE_KEYS)
        return page["results"]

    def ids(self, role, name, **query):
        return [row["id"] for row in self.results(role, name, **query)]
