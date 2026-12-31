from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken, TokenError
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from campus_nexus.api.admin.auth.serializers import (
    AdminLogoutSerializer,
    AdminTokenObtainPairSerializer,
    AdminTokenRefreshSerializer,
    AdminUserSerializer,
)
from campus_nexus.api.admin.auth.throttles import AdminLoginThrottle, AdminLoginUsernameThrottle
from campus_nexus.api.admin.mixins import AdminAPIMixin
from campus_nexus.api.admin.parsers import ADMIN_PARSER_CLASSES
from campus_nexus.api.admin.permissions import HasAdminRole


class AdminLoginView(TokenObtainPairView):
    parser_classes = ADMIN_PARSER_CLASSES
    serializer_class = AdminTokenObtainPairSerializer
    throttle_classes = (AdminLoginThrottle, AdminLoginUsernameThrottle)


class AdminRefreshView(TokenRefreshView):
    parser_classes = ADMIN_PARSER_CLASSES
    serializer_class = AdminTokenRefreshSerializer


class AdminLogoutView(APIView):
    """Blacklist a refresh token.

    Holding the token is the proof. Requiring an access token would make an
    expired one trigger the UI's refresh, leaving the rotated token alive.
    """

    parser_classes = ADMIN_PARSER_CLASSES
    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        serializer = AdminLogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            RefreshToken(serializer.validated_data["refresh"]).blacklist()
        except TokenError:
            return Response({"detail": "Invalid refresh token."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CurrentAdminView(AdminAPIMixin, APIView):
    permission_classes = (HasAdminRole,)

    def get(self, request):
        return Response(AdminUserSerializer(request.user, context={"access": self.access}).data)
