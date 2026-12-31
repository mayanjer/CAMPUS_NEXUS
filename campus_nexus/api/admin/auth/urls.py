from django.apps import apps
from django.urls import include, path

from campus_nexus.api.admin.auth.views import (
    AdminLoginView,
    AdminLogoutView,
    AdminRefreshView,
    CurrentAdminView,
)

urlpatterns = [
    path("login/", AdminLoginView.as_view(), name="admin-api-login"),
    path("refresh/", AdminRefreshView.as_view(), name="admin-api-refresh"),
    path("logout/", AdminLogoutView.as_view(), name="admin-api-logout"),
    path("me/", CurrentAdminView.as_view(), name="admin-api-me"),
]

# djoser is optional: it is not installed in every environment.
if apps.is_installed("djoser"):
    urlpatterns.append(path("djoser/", include("campus_nexus.api.admin.auth.djoser_urls")))
