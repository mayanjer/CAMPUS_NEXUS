from rest_framework.response import Response
from rest_framework.views import APIView

from campus_nexus.api.admin.dashboard.services import build_admin_dashboard
from campus_nexus.api.admin.mixins import AdminAPIMixin
from campus_nexus.api.admin.permissions import admin_permission


class AdminDashboardView(AdminAPIMixin, APIView):
    permission_classes = (admin_permission("dashboard.view"),)

    def get(self, request):
        return Response(build_admin_dashboard(self.access, request))
