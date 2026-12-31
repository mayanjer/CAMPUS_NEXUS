"""Explicit djoser routes.

djoser.urls and djoser.urls.jwt must not be included: they expose user
management and unrestricted, unthrottled token creation.
"""

from django.urls import path
from rest_framework_simplejwt.views import TokenVerifyView

from campus_nexus.api.admin.auth.djoser_views import AdminDjoserUserViewSet
from campus_nexus.api.admin.auth.views import AdminLoginView, AdminRefreshView
from campus_nexus.api.admin.parsers import ADMIN_PARSER_CLASSES

urlpatterns = [
    path("jwt/create/", AdminLoginView.as_view(), name="admin-api-djoser-jwt-create"),
    path("jwt/refresh/", AdminRefreshView.as_view(), name="admin-api-djoser-jwt-refresh"),
    path(
        "jwt/verify/",
        TokenVerifyView.as_view(parser_classes=ADMIN_PARSER_CLASSES),
        name="admin-api-djoser-jwt-verify",
    ),
    path("users/me/", AdminDjoserUserViewSet.as_view({"get": "me"}), name="admin-api-djoser-me"),
    path(
        "users/set_password/",
        AdminDjoserUserViewSet.as_view({"post": "set_password"}),
        name="admin-api-djoser-set-password",
    ),
]
