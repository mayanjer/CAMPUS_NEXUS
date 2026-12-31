from django.urls import path

from campus_nexus.api.admin.applications.views import (
    AdminApplicationApproveView,
    AdminApplicationListView,
    AdminApplicationRejectView,
)

urlpatterns = [
    path("", AdminApplicationListView.as_view(), name="admin-api-applications"),
    path(
        "<int:identifier>/approve/",
        AdminApplicationApproveView.as_view(),
        name="admin-api-application-approve",
    ),
    path(
        "<int:identifier>/reject/",
        AdminApplicationRejectView.as_view(),
        name="admin-api-application-reject",
    ),
]
