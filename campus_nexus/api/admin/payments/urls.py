from django.urls import path

from campus_nexus.api.admin.payments.views import AdminMembershipPickerView, AdminPaymentListCreateView

urlpatterns = [
    path("payments/", AdminPaymentListCreateView.as_view(), name="admin-api-payments"),
    path("memberships/", AdminMembershipPickerView.as_view(), name="admin-api-memberships"),
]
