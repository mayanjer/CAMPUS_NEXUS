from django.urls import path

from campus_nexus.api.admin.dashboard.views import AdminDashboardView

urlpatterns = [
    path("", AdminDashboardView.as_view(), name="admin-api-dashboard"),
]
