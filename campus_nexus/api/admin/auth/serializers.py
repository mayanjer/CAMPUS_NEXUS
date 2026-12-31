from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework_simplejwt.serializers import (
    TokenObtainPairSerializer,
    TokenObtainSerializer,
    TokenRefreshSerializer,
)
from rest_framework_simplejwt.settings import api_settings

from campus_nexus.api.admin.access import resolve_admin_access
from campus_nexus.api.admin.permissions import HasAdminRole
from campus_nexus.api.admin.serializers import AssociationRefSerializer


class AdminUserSerializer(serializers.Serializer):
    """The signed-in admin. Needs the user's AdminAccess in context["access"]."""

    id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)
    full_name = serializers.SerializerMethodField()
    email = serializers.EmailField(read_only=True)
    role = serializers.SerializerMethodField()
    association = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()

    def get_full_name(self, obj) -> str:
        return obj.get_full_name() or obj.get_username()

    def get_role(self, obj) -> str:
        return self.context["access"].role

    def get_association(self, obj):
        association = self.context["access"].association
        return AssociationRefSerializer(association).data if association is not None else None

    def get_permissions(self, obj) -> list[str]:
        return list(self.context["access"].permissions)


class AdminTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Issue tokens to admin users only."""

    def validate(self, attrs):
        # Skip the parent's validate(): it creates tokens before the role is known.
        TokenObtainSerializer.validate(self, attrs)
        access = resolve_admin_access(self.user)
        if access is None:
            raise PermissionDenied(HasAdminRole.message)

        refresh = self.get_token(self.user)
        if api_settings.UPDATE_LAST_LOGIN:
            update_last_login(None, self.user)
        return {
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "user": AdminUserSerializer(self.user, context={"access": access}).data,
        }


class AdminTokenRefreshSerializer(TokenRefreshSerializer):
    """Rotate tokens only while the user still has admin access."""

    def validate(self, attrs):
        refresh = self.token_class(attrs["refresh"])
        user_id = refresh.payload.get(api_settings.USER_ID_CLAIM)
        user = get_user_model().objects.filter(**{api_settings.USER_ID_FIELD: user_id}).first()
        if resolve_admin_access(user) is None:
            raise AuthenticationFailed(self.error_messages["no_active_account"], "no_active_account")
        return super().validate(attrs)


class AdminLogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(
        error_messages={
            "required": "Refresh token is required.",
            "null": "Refresh token is required.",
            "blank": "Refresh token is required.",
        }
    )
