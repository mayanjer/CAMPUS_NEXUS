"""Who may use the admin API, and with which permission keys and scope."""

from dataclasses import dataclass

from campus_nexus.models import Association, AssociationAdmin, Dean, Guild

ROLE_SUPERUSER = "superuser"
ROLE_DEAN = "dean"
ROLE_GUILD = "guild"
ROLE_ASSOCIATION_ADMIN = "association_admin"

ALL_PERMISSIONS = (
    "dashboard.view",
    "associations.view",
    "members.view",
    "applications.view",
    "applications.review",
    "events.view",
    "events.manage",
    "payments.view",
    "payments.record",
    "announcements.view",
    "announcements.manage",
    "feedback.view",
    "feedback.respond",
)

_DEAN_PERMISSIONS = tuple(key for key in ALL_PERMISSIONS if key.endswith(".view") and key != "payments.view")
_GUILD_WRITE_PERMISSIONS = ("applications.review", "events.manage", "announcements.manage", "feedback.respond")

# The only place roles are mapped to permission keys.
ROLE_PERMISSIONS = {
    ROLE_SUPERUSER: ALL_PERMISSIONS,
    ROLE_DEAN: _DEAN_PERMISSIONS,
    ROLE_GUILD: tuple(key for key in ALL_PERMISSIONS if key in _DEAN_PERMISSIONS + _GUILD_WRITE_PERMISSIONS),
    ROLE_ASSOCIATION_ADMIN: tuple(key for key in ALL_PERMISSIONS if key != "associations.view"),
}


@dataclass(frozen=True)
class AdminAccess:
    role: str
    permissions: tuple[str, ...]
    association: Association | None = None

    @property
    def association_id(self) -> int | None:
        """The association this user is limited to; None means global scope."""
        return self.association.pk if self.association is not None else None

    def has(self, key: str) -> bool:
        return key in self.permissions


def resolve_admin_access(user) -> AdminAccess | None:
    """Return the user's admin access, or None when they have none.

    Roles are queried rather than read from the user's cached relations, so a
    role change is never hidden by a reused user object.
    """
    if not (user and user.is_authenticated and user.is_active and user.is_staff):
        return None
    if user.is_superuser:
        return AdminAccess(ROLE_SUPERUSER, ROLE_PERMISSIONS[ROLE_SUPERUSER])
    if Dean.objects.filter(user_id=user.pk).exists():
        return AdminAccess(ROLE_DEAN, ROLE_PERMISSIONS[ROLE_DEAN])
    if Guild.objects.filter(user_id=user.pk).exists():
        return AdminAccess(ROLE_GUILD, ROLE_PERMISSIONS[ROLE_GUILD])
    assignment = AssociationAdmin.objects.select_related("association").filter(user_id=user.pk).first()
    if assignment is not None:
        return AdminAccess(
            ROLE_ASSOCIATION_ADMIN,
            ROLE_PERMISSIONS[ROLE_ASSOCIATION_ADMIN],
            association=assignment.association,
        )
    return None


def get_admin_access(request) -> AdminAccess | None:
    """Resolve the request user's access once per request."""
    if not hasattr(request, "_admin_access"):
        request._admin_access = resolve_admin_access(request.user)
    return request._admin_access
