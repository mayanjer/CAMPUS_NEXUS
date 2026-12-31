"""Imported only from djoser_urls, which is included only when djoser is installed."""

from djoser.views import UserViewSet

from campus_nexus.api.admin.parsers import ADMIN_PARSER_CLASSES
from campus_nexus.api.admin.permissions import HasAdminRole


class AdminDjoserUserViewSet(UserViewSet):
    """Self-service subset of djoser's viewset; only mapped actions are reachable."""

    parser_classes = ADMIN_PARSER_CLASSES
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        return [HasAdminRole()]

    def me(self, request, *args, **kwargs):
        # djoser's version returns nothing for HEAD, which is a server error.
        self.get_object = self.get_instance
        return self.retrieve(request, *args, **kwargs)
