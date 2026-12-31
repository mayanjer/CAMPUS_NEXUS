"""Login throttles with their own rates, so no settings entry is needed."""

import hashlib
import unicodedata
from collections.abc import Mapping

from rest_framework.throttling import SimpleRateThrottle


def submitted_username(request) -> str:
    """Return the username in a canonical form.

    The database may treat case, accent and surrounding-space variants as the
    same account, so they must share one counter.
    """
    data = request.data
    value = data.get("username") if isinstance(data, Mapping) else None
    if not isinstance(value, (str, int, float)):
        return ""
    decomposed = unicodedata.normalize("NFKD", str(value))
    visible = "".join(char for char in decomposed if unicodedata.category(char)[0] not in "MC")
    return visible.strip().casefold()


class AdminLoginThrottle(SimpleRateThrottle):
    """Limit attempts per client address and username."""

    scope = "admin_api_login"
    rate = "5/min"

    def get_key_material(self, request) -> str:
        return f"{self.get_ident(request)}\n{submitted_username(request)}"

    def get_cache_key(self, request, view):
        ident = hashlib.sha256(self.get_key_material(request).encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": ident}


class AdminLoginUsernameThrottle(AdminLoginThrottle):
    """Limit attempts per username, whatever address the client claims."""

    scope = "admin_api_login_username"
    rate = "60/hour"

    def get_cache_key(self, request, view):
        # Without a username there is no account to protect, only one shared counter.
        return super().get_cache_key(request, view) if submitted_username(request) else None

    def get_key_material(self, request) -> str:
        return submitted_username(request)
