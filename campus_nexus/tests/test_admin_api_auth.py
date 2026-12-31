import importlib.util
import sys
from unittest import skipUnless
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.urls import NoReverseMatch, reverse
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from campus_nexus.api.admin.access import ROLE_PERMISSIONS
from campus_nexus.api.admin.auth import urls as auth_urls
from campus_nexus.models import AssociationAdmin
from campus_nexus.tests.admin_api_base import (
    ASSOCIATION_ADMIN,
    DEAN,
    GUILD,
    OUTSIDERS,
    ROLES,
    SUPERUSER,
    AdminApiTestCase,
)

PASSWORD = "Str0ng-Test-Pass!"
USER_KEYS = {"id", "username", "full_name", "email", "role", "association", "permissions"}
DJOSER_INSTALLED = apps.is_installed("djoser")
# Counters in their own memory cache: tests never clear or fill a shared cache.
LOCAL_CACHE = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "admin-api-auth-tests"}
}


@override_settings(CACHES=LOCAL_CACHE, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AdminAuthTestCase(AdminApiTestCase):
    def setUp(self):
        cache.clear()

    def set_password(self, *roles):
        for role in roles:
            self.users[role].set_password(PASSWORD)
            self.users[role].save()

    def login(self, username, password=PASSWORD, name="admin-api-login", **extra):
        return self.client.post(reverse(name), {"username": username, "password": password}, format="json", **extra)

    def refresh(self, token, name="admin-api-refresh"):
        return self.client.post(reverse(name), {"refresh": str(token)}, format="json")

    def logout(self, token):
        return self.client.post(reverse("admin-api-logout"), {"refresh": str(token)}, format="json")


class AdminLoginTests(AdminAuthTestCase):
    def test_login_returns_tokens_and_the_user(self):
        self.set_password(ASSOCIATION_ADMIN)
        response = self.login("alpha.admin")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {"access", "refresh", "user"})
        self.assertEqual(
            body["user"],
            {
                "id": self.users[ASSOCIATION_ADMIN].pk,
                "username": "alpha.admin",
                "full_name": "alpha.admin",
                "email": "alpha.admin@example.com",
                "role": "association_admin",
                "association": {"id": self.alpha.pk, "name": "Alpha"},
                "permissions": list(ROLE_PERMISSIONS[ASSOCIATION_ADMIN]),
            },
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {body['access']}")
        self.assertEqual(self.client.get(reverse("admin-api-me")).json(), body["user"])
        self.users[ASSOCIATION_ADMIN].refresh_from_db()
        self.assertIsNotNone(self.users[ASSOCIATION_ADMIN].last_login)

    def test_accounts_without_an_admin_role_get_403_and_no_token(self):
        self.set_password(*OUTSIDERS)
        for role in OUTSIDERS:
            with self.subTest(role=role):
                response = self.login(self.users[role].username)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(set(response.json()), {"detail"})
                self.users[role].refresh_from_db()
                self.assertIsNone(self.users[role].last_login)
        self.assertEqual(OutstandingToken.objects.count(), 0)

    def test_wrong_password_unknown_user_and_inactive_user_are_indistinguishable(self):
        self.set_password(SUPERUSER, DEAN)
        get_user_model().objects.filter(pk=self.users[DEAN].pk).update(is_active=False)
        bodies = []
        for username, password in (("root", "wrong"), ("nobody", PASSWORD), ("dean", PASSWORD)):
            response = self.login(username, password)
            self.assertEqual(response.status_code, 401)
            bodies.append(response.json())
        self.assertEqual(bodies[0], bodies[1])
        self.assertEqual(bodies[0], bodies[2])

    def test_missing_credentials(self):
        response = self.client.post(reverse("admin-api-login"), {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()), {"username", "password"})

    def test_malformed_bodies_are_client_errors(self):
        for name in ("admin-api-login", "admin-api-refresh", "admin-api-logout"):
            for body in ("", "[]", "null", "{", '"x"', "[" * 200000, '{"username": 1e999}', '{"username": "\\ud800"}'):
                with self.subTest(name=name, body=body[:30]):
                    cache.clear()
                    response = self.client.generic("POST", reverse(name), body, content_type="application/json")
                    self.assertEqual(response.status_code, 400)

    def test_me_for_every_role(self):
        for role in ROLES:
            with self.subTest(role=role):
                body = self.get(role, "admin-api-me")
                self.assertEqual(set(body), USER_KEYS)
                self.assertEqual(body["role"], role)
                self.assertEqual(body["permissions"], list(ROLE_PERMISSIONS[role]))
                self.assertEqual(body["association"] is None, role != ASSOCIATION_ADMIN)
        self.assertEqual(self.get(GUILD, "admin-api-me")["full_name"], "Grace Guild")

    def test_bad_access_tokens(self):
        refresh = RefreshToken.for_user(self.users[SUPERUSER])
        for header in ("Bearer x", "Bearer", "Bearer a b", f"Bearer {refresh}", "Basic eDp5"):
            with self.subTest(header=header[:12]):
                response = self.client.get(reverse("admin-api-me"), HTTP_AUTHORIZATION=header)
                self.assertEqual(response.status_code, 401)
                self.assertIn("detail", response.json())


class AdminLoginThrottleTests(AdminAuthTestCase):
    def test_sixth_attempt_in_a_minute_is_blocked_even_with_the_right_password(self):
        self.set_password(SUPERUSER)
        for _ in range(5):
            self.assertEqual(self.login("root", "wrong").status_code, 401)
        response = self.login("root")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(set(response.json()), {"detail"})
        self.assertGreater(int(response["Retry-After"]), 0)

    def test_username_variants_share_a_counter(self):
        for username in ("root", "ROOT", " root ", "r\u00f3ot", "Root"):
            self.assertEqual(self.login(username, "wrong").status_code, 401)
        self.assertEqual(self.login("rooT", "wrong").status_code, 429)
        self.assertEqual(self.login("someone.else", "wrong").status_code, 401)

    def test_changing_the_forwarded_address_does_not_evade_the_username_limit(self):
        limit = "campus_nexus.api.admin.auth.throttles.AdminLoginUsernameThrottle.rate"
        with patch(limit, "7/hour"):
            statuses = [
                self.login("nobody", "wrong", HTTP_X_FORWARDED_FOR=f"10.0.0.{number}").status_code
                for number in range(8)
            ]
        self.assertEqual(statuses, [401] * 7 + [429])

    def test_other_endpoints_are_not_throttled(self):
        for _ in range(8):
            self.assertEqual(self.refresh("x").status_code, 401)


class AdminTokenLifecycleTests(AdminAuthTestCase):
    def test_refresh_rotates_and_blacklists(self):
        old = RefreshToken.for_user(self.users[GUILD])
        response = self.refresh(old)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"access", "refresh"})
        self.assertNotEqual(response.json()["refresh"], str(old))
        self.assertEqual(self.refresh(old).status_code, 401)
        self.assertEqual(self.refresh(response.json()["refresh"]).status_code, 200)

    def test_refresh_rejects_users_who_lost_access(self):
        user_model = get_user_model()
        inactive = RefreshToken.for_user(self.users[DEAN])
        user_model.objects.filter(pk=self.users[DEAN].pk).update(is_active=False)
        demoted = RefreshToken.for_user(self.users[ASSOCIATION_ADMIN])
        AssociationAdmin.objects.all().delete()
        doomed = user_model.objects.create_user("doomed", is_staff=True, is_superuser=True)
        deleted = RefreshToken.for_user(doomed)
        doomed.delete()
        member = RefreshToken.for_user(self.users["member"])
        for token in (inactive, demoted, deleted, member):
            response = self.refresh(token)
            self.assertEqual(response.status_code, 401)
            self.assertIn("detail", response.json())

    def test_refresh_rejects_access_tokens_and_garbage(self):
        for token in (AccessToken.for_user(self.users[GUILD]), "x", "a.b.c", "\u00e9"):
            self.assertEqual(self.refresh(token).status_code, 401)

    def test_logout_blacklists_without_an_access_token(self):
        token = RefreshToken.for_user(self.users[GUILD])
        response = self.logout(token)
        self.assertEqual((response.status_code, response.content), (204, b""))
        self.assertEqual(self.refresh(token).status_code, 401)
        again = self.logout(token)
        self.assertEqual((again.status_code, again.json()), (400, {"detail": "Invalid refresh token."}))

    def test_logout_ignores_an_expired_access_token(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer expired")
        self.assertEqual(self.logout(RefreshToken.for_user(self.users[GUILD])).status_code, 204)

    def test_logout_requires_a_token(self):
        for body in ({}, {"refresh": ""}, {"refresh": None}):
            response = self.client.post(reverse("admin-api-logout"), body, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json(), {"refresh": ["Refresh token is required."]})


class AdminDjoserAbsentTests(AdminAuthTestCase):
    def test_urlconf_imports_and_has_no_djoser_routes_when_the_app_is_absent(self):
        """Run auth/urls.py as a separate module, with djoser neither installed nor importable."""
        spec = importlib.util.spec_from_file_location("admin_auth_urls_without_djoser", auth_urls.__file__)
        module = importlib.util.module_from_spec(spec)
        blocked = {name: None for name in ("djoser", "djoser.views", "campus_nexus.api.admin.auth.djoser_urls")}
        with patch.dict(sys.modules, blocked), patch.object(apps, "is_installed", return_value=False) as installed:
            spec.loader.exec_module(module)
        installed.assert_called_with("djoser")
        self.assertEqual([str(route.pattern) for route in module.urlpatterns], ["login/", "refresh/", "logout/", "me/"])

    @skipUnless(not DJOSER_INSTALLED, "djoser is installed")
    def test_djoser_routes_do_not_exist(self):
        with self.assertRaises(NoReverseMatch):
            reverse("admin-api-djoser-me")
        self.assertEqual(self.client.get("/api/v1/admin/auth/djoser/users/me/").status_code, 404)


@skipUnless(DJOSER_INSTALLED, "djoser is not installed")
class AdminDjoserTests(AdminAuthTestCase):
    prefix = "/api/v1/admin/auth/djoser/"

    def test_jwt_create_is_the_same_restricted_and_throttled_login(self):
        self.set_password(SUPERUSER, "member")
        name = "admin-api-djoser-jwt-create"
        self.assertEqual(self.login("member", name=name).status_code, 403)
        response = self.login("root", name=name)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"access", "refresh", "user"})
        for _ in range(4):
            self.login("root", "wrong")
        self.assertEqual(self.login("root", name=name).status_code, 429)

    def test_jwt_refresh_and_verify(self):
        token = RefreshToken.for_user(self.users[DEAN])
        body = self.refresh(token, "admin-api-djoser-jwt-refresh").json()
        self.assertEqual(set(body), {"access", "refresh"})
        self.assertEqual(
            self.refresh(RefreshToken.for_user(self.users["member"]), "admin-api-djoser-jwt-refresh").status_code, 401
        )
        verify = reverse("admin-api-djoser-jwt-verify")
        response = self.client.post(verify, {"token": body["access"]}, format="json")
        self.assertEqual((response.status_code, response.json()), (200, {}))
        self.assertEqual(self.client.post(verify, {"token": "x"}, format="json").status_code, 401)
        self.assertEqual(self.client.post(verify, {}, format="json").status_code, 400)
        deep = self.client.generic("POST", verify, "[" * 200000, content_type="application/json")
        self.assertEqual(deep.status_code, 400)

    def test_me_is_read_only_and_for_admins(self):
        self.call(None, "get", "admin-api-djoser-me", status=401)
        for role in OUTSIDERS:
            self.call(role, "get", "admin-api-djoser-me", status=403)
        for role in ROLES:
            body = self.get(role, "admin-api-djoser-me")
            user = self.users[role]
            self.assertEqual(body, {"id": user.pk, "username": user.username, "email": user.email})
        self.call(DEAN, "head", "admin-api-djoser-me")
        for method in ("put", "patch", "delete", "post"):
            self.call(SUPERUSER, method, "admin-api-djoser-me", {"email": "x@example.com"}, status=405)
        self.assertTrue(get_user_model().objects.filter(pk=self.users[SUPERUSER].pk, email="root@example.com").exists())

    def test_set_password_changes_only_the_callers_password(self):
        self.set_password(DEAN, GUILD)
        name = "admin-api-djoser-set-password"
        body = {"current_password": PASSWORD, "new_password": "An0ther-Pass!9", "id": self.users[GUILD].pk}
        self.call(None, "post", name, body, status=401)
        for role in OUTSIDERS:
            self.call(role, "post", name, body, status=403)
        self.assertEqual(
            set(self.call(DEAN, "post", name, {**body, "current_password": "wrong"}, status=400)), {"current_password"}
        )
        weak = self.call(DEAN, "post", name, {**body, "new_password": "123"}, status=400)
        self.assertEqual(set(weak), {"new_password"})
        self.assertIsNone(self.call(DEAN, "post", name, body, status=204))
        self.users[DEAN].refresh_from_db()
        self.users[GUILD].refresh_from_db()
        self.assertTrue(self.users[DEAN].check_password("An0ther-Pass!9"))
        self.assertTrue(self.users[GUILD].check_password(PASSWORD))

    def test_nothing_else_from_djoser_is_reachable(self):
        client = self.client_for(SUPERUSER)
        paths = (
            "users/",
            f"users/{self.users[GUILD].pk}/",
            "users/set_username/",
            "users/reset_password/",
            "users/reset_password_confirm/",
            "users/activation/",
            "users/resend_activation/",
            "jwt/createx/",
            "jwt/create",
            "token/login/",
        )
        for path in paths:
            for method in ("GET", "POST", "PUT", "DELETE"):
                with self.subTest(path=path, method=method):
                    response = client.generic(method, self.prefix + path, "{}", content_type="application/json")
                    if path == "jwt/create":
                        # APPEND_SLASH sends it to the restricted view; djoser's own pattern is not mounted.
                        self.assertEqual(response["Location"], f"{self.prefix}jwt/create/")
                    else:
                        self.assertEqual(response.status_code, 404)
        self.assertEqual(get_user_model().objects.count(), len(self.users))
