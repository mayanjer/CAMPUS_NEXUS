from rest_framework.permissions import SAFE_METHODS, BasePermission

from campus_nexus.api.admin.access import ALL_PERMISSIONS, get_admin_access


class HasAdminRole(BasePermission):
    """Allow any user holding an admin role."""

    message = "This account does not have access to the admin API."

    def has_permission(self, request, view):
        return get_admin_access(request) is not None


def admin_permission(view_key: str, write_key: str | None = None) -> type[BasePermission]:
    """Build a permission class for the given keys.

    Safe methods need view_key; other methods need write_key, or view_key when
    write_key is omitted.
    """
    write_key = write_key or view_key
    unknown = {view_key, write_key}.difference(ALL_PERMISSIONS)
    if unknown:
        raise ValueError(f"Unknown admin permission keys: {', '.join(sorted(unknown))}")

    class AdminPermission(BasePermission):
        message = "Your account does not have permission to perform this action."

        def has_permission(self, request, view):
            access = get_admin_access(request)
            key = view_key if request.method in SAFE_METHODS else write_key
            return access is not None and access.has(key)

    return AdminPermission
