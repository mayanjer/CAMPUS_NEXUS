from django.urls import path

from campus_nexus.api.admin.associations.views import AdminAssociationListView

urlpatterns = [
    path("", AdminAssociationListView.as_view(), name="admin-api-associations"),
]
