"""Association scoping and query-parameter filters for admin querysets."""

from django.db.models import BigIntegerField

from campus_nexus.api.admin.access import AdminAccess, get_admin_access


def scope_to_association(queryset, access: AdminAccess, field: str = "association_id"):
    """Limit association admins to their own association; global roles see everything."""
    if access.association_id is None:
        return queryset
    return queryset.filter(**{field: access.association_id})


def filter_by_association(queryset, request, field: str = "association_id"):
    """Apply the caller's scope, plus ?association= for global roles only."""
    access = get_admin_access(request)
    queryset = scope_to_association(queryset, access, field)
    value = request.query_params.get("association", "").strip()
    if access.association_id is not None or not value:
        return queryset
    try:
        association_id = int(value)
    except ValueError:
        return queryset.none()
    # Foreign key lookups do not guard against values the database cannot hold.
    if abs(association_id) > BigIntegerField.MAX_BIGINT:
        return queryset.none()
    return queryset.filter(**{field: association_id})


def filter_by_choice(queryset, request, param: str, choices, field: str | None = None):
    """Filter by a choice parameter: blank or "all" is no filter, an unknown value matches nothing."""
    value = request.query_params.get(param, "").strip()
    if value in ("", "all"):
        return queryset
    if value not in {choice[0] for choice in choices}:
        return queryset.none()
    return queryset.filter(**{field or param: value})
