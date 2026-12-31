from django.urls import include, path

urlpatterns = [
    path("auth/", include("campus_nexus.api.admin.auth.urls")),
    path("dashboard/", include("campus_nexus.api.admin.dashboard.urls")),
    path("associations/", include("campus_nexus.api.admin.associations.urls")),
    path("members/", include("campus_nexus.api.admin.members.urls")),
    path("applications/", include("campus_nexus.api.admin.applications.urls")),
    path("events/", include("campus_nexus.api.admin.events.urls")),
    path("announcements/", include("campus_nexus.api.admin.announcements.urls")),
    path("feedback/", include("campus_nexus.api.admin.feedback.urls")),
    path("", include("campus_nexus.api.admin.payments.urls")),
]
