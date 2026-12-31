from django.urls import path

from campus_nexus.api.admin.members.views import AdminMemberDetailView, AdminMemberListView

urlpatterns = [
    path("", AdminMemberListView.as_view(), name="admin-api-members"),
    path("<int:identifier>/", AdminMemberDetailView.as_view(), name="admin-api-member-detail"),
]
