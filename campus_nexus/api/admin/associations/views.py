from django.db.models import Count, IntegerField, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import generics

from campus_nexus.api.admin.associations.serializers import AssociationRowSerializer
from campus_nexus.api.admin.mixins import AdminListMixin
from campus_nexus.api.admin.permissions import admin_permission
from campus_nexus.api.admin.scoping import scope_to_association
from campus_nexus.models import Association, Event, Fee, Membership


def _count_per_association(queryset):
    counts = (
        queryset.filter(association=OuterRef("pk"))
        .order_by()
        .values("association")
        .annotate(total=Count("pk"))
        .values("total")
    )
    return Coalesce(Subquery(counts, output_field=IntegerField()), Value(0))


class AdminAssociationListView(AdminListMixin, generics.ListAPIView):
    serializer_class = AssociationRowSerializer
    permission_classes = (admin_permission("associations.view"),)
    search_fields = ("name", "faculty__name")
    ordering_fields = ("name", "member_count", "upcoming_event_count", "created_at")
    ordering = ("name",)

    def get_queryset(self):
        membership_fee = (
            Fee.objects.filter(association=OuterRef("pk"), fee_type="membership")
            .order_by("-created_at")
            .values("amount")[:1]
        )
        return (
            scope_to_association(Association.objects.all(), self.access, field="pk")
            .select_related("faculty")
            .annotate(
                member_count=_count_per_association(Membership.objects.all()),
                upcoming_event_count=_count_per_association(Event.objects.filter(event_date__gte=timezone.now())),
                membership_fee=Subquery(membership_fee),
            )
        )
