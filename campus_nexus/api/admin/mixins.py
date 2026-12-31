from campus_nexus.api.admin.access import AdminAccess, get_admin_access
from campus_nexus.api.admin.filters import AdminOrderingFilter, AdminSearchFilter
from campus_nexus.api.admin.pagination import AdminPagination
from campus_nexus.api.admin.parsers import ADMIN_PARSER_CLASSES


class AdminAPIMixin:
    """Base for every role-protected view; views set their own permission_classes."""

    lookup_url_kwarg = "identifier"
    parser_classes = ADMIN_PARSER_CLASSES

    @property
    def access(self) -> AdminAccess:
        return get_admin_access(self.request)


class AdminListMixin(AdminAPIMixin):
    """Pagination, search and ordering for list views only.

    Detail views must not use it: get_object() also runs the filter backends.
    """

    pagination_class = AdminPagination
    filter_backends = (AdminSearchFilter, AdminOrderingFilter)
    ordering_fields = ()
