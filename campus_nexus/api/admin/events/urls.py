from django.urls import path

from campus_nexus.api.admin.events.views import AdminEventDetailView, AdminEventListCreateView

urlpatterns = [
    path("", AdminEventListCreateView.as_view(), name="admin-api-events"),
    path("<int:identifier>/", AdminEventDetailView.as_view(), name="admin-api-event-detail"),
]
