from django.db.models import Count, Q, Sum
from django.utils import timezone

from campus_nexus.api.admin.applications.serializers import ApplicationRowSerializer
from campus_nexus.api.admin.applications.views import applications_queryset
from campus_nexus.api.admin.events.serializers import EventRowSerializer
from campus_nexus.api.admin.events.views import events_queryset
from campus_nexus.api.admin.payments.services import open_charges
from campus_nexus.api.admin.scoping import scope_to_association
from campus_nexus.api.admin.serializers import AssociationRefSerializer
from campus_nexus.models import Association, Feedback, Member, Membership, MembershipApplication
from campus_nexus.services.member_portal_finance import decimal_string, total_recorded_payments


def _memberships_by_association(access):
    associations = (
        scope_to_association(Association.objects.all(), access, field="pk")
        .annotate(
            membership_total=Count("memberships"),
            active_membership_total=Count("memberships", filter=Q(memberships__status="active")),
        )
        .order_by("-membership_total", "name", "pk")
    )
    return [
        {
            "association": AssociationRefSerializer(association).data,
            "memberships": association.membership_total,
            "active_memberships": association.active_membership_total,
        }
        for association in associations
    ]


def _finance_totals(access):
    memberships = scope_to_association(Membership.objects.all(), access)
    outstanding = (
        scope_to_association(open_charges(), access, field="membership__association_id")
        .order_by()
        .aggregate(total=Sum("open_balance"))["total"]
    )
    return {
        "total_collected": decimal_string(total_recorded_payments(memberships)),
        "total_outstanding": decimal_string(outstanding),
    }


def build_admin_dashboard(access, request):
    counts = {
        "members": None,
        "active_memberships": None,
        "applications_to_review": None,
        "upcoming_events": None,
        "open_feedback": None,
    }
    dashboard = {
        "counts": counts,
        "recent_applications": None,
        "upcoming_events": None,
        "memberships_by_association": None,
        "finance": None,
    }
    context = {"request": request}

    if access.has("members.view"):
        memberships = scope_to_association(Membership.objects.all(), access)
        counts["members"] = Member.objects.count() if access.association_id is None else memberships.count()
        counts["active_memberships"] = memberships.filter(status="active").count()
        dashboard["memberships_by_association"] = _memberships_by_association(access)

    if access.has("applications.view"):
        applications = scope_to_association(applications_queryset(), access)
        counts["applications_to_review"] = applications.filter(
            status=MembershipApplication.STATUS_PENDING_APPROVAL
        ).count()
        dashboard["recent_applications"] = ApplicationRowSerializer(
            applications.order_by("-applied_at", "-pk")[:5], many=True, context=context
        ).data

    if access.has("events.view"):
        events = scope_to_association(events_queryset(), access).filter(event_date__gte=timezone.now())
        counts["upcoming_events"] = events.count()
        dashboard["upcoming_events"] = EventRowSerializer(
            events.order_by("event_date", "pk")[:4], many=True, context=context
        ).data

    if access.has("feedback.view"):
        counts["open_feedback"] = (
            scope_to_association(Feedback.objects.all(), access).filter(status=Feedback.STATUS_OPEN).count()
        )

    if access.has("payments.view"):
        dashboard["finance"] = _finance_totals(access)

    return dashboard
