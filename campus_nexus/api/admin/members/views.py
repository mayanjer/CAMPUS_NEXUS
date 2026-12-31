from django.db.models import Prefetch
from rest_framework import generics

from campus_nexus.api.admin.members.serializers import MemberDetailSerializer, MemberRowSerializer
from campus_nexus.api.admin.mixins import AdminAPIMixin, AdminListMixin
from campus_nexus.api.admin.permissions import admin_permission
from campus_nexus.api.admin.scoping import filter_by_association, scope_to_association
from campus_nexus.models import Member, Membership

MEMBER_ASSOCIATION_FIELD = "memberships__association_id"


def members_queryset(access):
    memberships = (
        scope_to_association(Membership.objects.all(), access)
        .select_related("association")
        .order_by("association__name", "pk")
    )
    return Member.objects.select_related("faculty", "course__faculty").prefetch_related(
        Prefetch("memberships", queryset=memberships)
    )


class AdminMemberListView(AdminListMixin, generics.ListAPIView):
    serializer_class = MemberRowSerializer
    permission_classes = (admin_permission("members.view"),)
    search_fields = ("first_name", "last_name", "registration_number", "email", "phone")
    ordering_fields = ("first_name", "last_name", "registration_number", "created_at")
    ordering = ("first_name", "last_name")

    def get_queryset(self):
        return filter_by_association(members_queryset(self.access), self.request, field=MEMBER_ASSOCIATION_FIELD)


class AdminMemberDetailView(AdminAPIMixin, generics.RetrieveAPIView):
    serializer_class = MemberDetailSerializer
    permission_classes = (admin_permission("members.view"),)

    def get_queryset(self):
        return scope_to_association(members_queryset(self.access), self.access, field=MEMBER_ASSOCIATION_FIELD)
