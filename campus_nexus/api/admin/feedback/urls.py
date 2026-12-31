from django.urls import path

from campus_nexus.api.admin.feedback.views import (
    AdminFeedbackDetailView,
    AdminFeedbackListView,
    AdminFeedbackRespondView,
)

urlpatterns = [
    path("", AdminFeedbackListView.as_view(), name="admin-api-feedback"),
    path("<int:identifier>/", AdminFeedbackDetailView.as_view(), name="admin-api-feedback-detail"),
    path("<int:identifier>/respond/", AdminFeedbackRespondView.as_view(), name="admin-api-feedback-respond"),
]
