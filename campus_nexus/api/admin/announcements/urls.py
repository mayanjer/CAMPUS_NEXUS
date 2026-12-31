from django.urls import path

from campus_nexus.api.admin.announcements.views import AdminAnnouncementDetailView, AdminAnnouncementListCreateView

urlpatterns = [
    path("", AdminAnnouncementListCreateView.as_view(), name="admin-api-announcements"),
    path("<int:identifier>/", AdminAnnouncementDetailView.as_view(), name="admin-api-announcement-detail"),
]
