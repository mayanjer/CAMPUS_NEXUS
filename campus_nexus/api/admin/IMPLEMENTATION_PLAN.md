# Admin API implementation plan

Source of truth: "Campus Nexus Admin UI documentation" (cited as "doc §n"), then the existing models, services and `admin.py`.
Mounted at `/api/v1/admin/`. Claims marked **[probed]** were run against in-memory SQLite.

**Migrations: none.** Settings, models, services and signals are not edited.

---

## 1. File layout and ownership

One owner per file. W2 = shared layer and auth, W3 = domains, W4 = tests, O = orchestrator.

```
campus_nexus/api/admin/
  __init__.py                 W2  (docstring only, like v1)
  urls.py                     W2  includes every package below (section 5.8)
  access.py                   W2  role -> permission keys, AdminAccess
  permissions.py              W2  permission classes
  scoping.py                  W2  association scoping, query-param filters
  filters.py                  W2  AdminOrderingFilter, AdminSearchFilter
  pagination.py               W2  AdminPagination
  exceptions.py               W2  AdminConflict, raise_validation_error
  parsers.py                  W4  ADMIN_PARSER_CLASSES: malformed bodies are 400, never 500
  mixins.py                   W2  AdminAPIMixin, AdminListMixin
  serializers.py              W2  shared refs, PinnedAssociationMixin
  auth/        __init__ urls views serializers throttles djoser_views djoser_urls   W2
  dashboard/   __init__ urls views services                 W3
  associations/__init__ urls views serializers              W3
  members/     __init__ urls views serializers              W3
  applications/__init__ urls views serializers              W3
  events/      __init__ urls views serializers              W3
  payments/    __init__ urls views serializers services     W3  (also the memberships picker)
  announcements/ __init__ urls views serializers            W3
  feedback/    __init__ urls views serializers              W3
campus_nexus/tests/test_admin_api_*.py                      W4  (including test_admin_api_auth.py)
campus_nexus/api/v1/urls.py                                 O   path("admin/", include("campus_nexus.api.admin.urls"))
```

W3 must not add to W2's files. A helper needed by a single domain lives in that domain's package.

---

## 2. Endpoint inventory

Paths are relative to `/api/v1/admin/`; all end in `/`. Identifiers are `<int:identifier>`.

| Method | Path | URL name | Purpose | Key |
|---|---|---|---|---|
| POST | `auth/login/` | `admin-api-login` | Sign in | public, throttled |
| POST | `auth/refresh/` | `admin-api-refresh` | Rotate tokens | public (refresh token) |
| POST | `auth/logout/` | `admin-api-logout` | Blacklist refresh token | public (refresh token) |
| GET | `auth/me/` | `admin-api-me` | Current admin user | any admin role |
| GET | `dashboard/` | `admin-api-dashboard` | Overview | `dashboard.view` |
| GET | `associations/` | `admin-api-associations` | Table and dropdown | `associations.view` |
| GET | `members/` | `admin-api-members` | List | `members.view` |
| GET | `members/<id>/` | `admin-api-member-detail` | Detail card | `members.view` |
| GET | `applications/` | `admin-api-applications` | List | `applications.view` |
| POST | `applications/<id>/approve/` | `admin-api-application-approve` | Approve | `applications.review` |
| POST | `applications/<id>/reject/` | `admin-api-application-reject` | Reject with reason | `applications.review` |
| GET, POST | `events/` | `admin-api-events` | List, create | `events.view`, `events.manage` |
| GET, PUT, PATCH, DELETE | `events/<id>/` | `admin-api-event-detail` | Detail, edit, delete | `events.view`, `events.manage` |
| GET, POST | `payments/` | `admin-api-payments` | List, record | `payments.view`, `payments.record` |
| GET | `memberships/` | `admin-api-memberships` | Payment member picker | `payments.record` |
| GET, POST | `announcements/` | `admin-api-announcements` | List, create | `announcements.view`, `announcements.manage` |
| GET, PUT, PATCH, DELETE | `announcements/<id>/` | `admin-api-announcement-detail` | Detail, edit, delete | `announcements.view`, `announcements.manage` |
| GET | `feedback/` | `admin-api-feedback` | List | `feedback.view` |
| GET | `feedback/<id>/` | `admin-api-feedback-detail` | Detail | `feedback.view` |
| POST | `feedback/<id>/respond/` | `admin-api-feedback-respond` | Reply and/or set status | `feedback.respond` |

Only when `apps.is_installed("djoser")`:

| Method | Path | URL name | Purpose | Access |
|---|---|---|---|---|
| POST | `auth/djoser/jwt/create/` | `admin-api-djoser-jwt-create` | Same as login | public, throttled |
| POST | `auth/djoser/jwt/refresh/` | `admin-api-djoser-jwt-refresh` | Same as refresh | refresh token |
| POST | `auth/djoser/jwt/verify/` | `admin-api-djoser-jwt-verify` | Verify a token | public |
| GET | `auth/djoser/users/me/` | `admin-api-djoser-me` | djoser current user | any admin role |
| POST | `auth/djoser/users/set_password/` | `admin-api-djoser-set-password` | Change own password | any admin role |

---

## 3. Conventions for every endpoint

### Roles and keys

| Role value | Keys | Scope |
|---|---|---|
| `superuser` | all | global |
| `dean` | every `*.view` except `payments.view` | global, read only, published announcements only |
| `guild` | the Dean's keys plus `applications.review`, `events.manage`, `announcements.manage`, `feedback.respond` | global |
| `association_admin` | all except `associations.view` | own association |

Full key list, in this order: `dashboard.view, associations.view, members.view, applications.view, applications.review, events.view, events.manage, payments.view, payments.record, announcements.view, announcements.manage, feedback.view, feedback.respond`.

Precedence when several apply: superuser, dean, guild, association_admin. Access also requires `is_active` and `is_staff`, which the role models' `clean()` and the Django admin already demand, so clearing `is_staff` revokes API access.

### Errors

| Status | When | Body |
|---|---|---|
| 400 | Validation | `{"field": ["..."]}` or `{"non_field_errors": ["..."]}` |
| 401 | No, expired or invalid token; inactive user | `{"detail": "..."}`, for bad tokens also `code` and `messages` |
| 403 | No admin role, or missing key | `{"detail": "..."}` |
| 404 | Unknown or out-of-scope row; page out of range | `{"detail": "..."}` |
| 405 | Unsupported method | `{"detail": "..."}` |
| 409 | State conflict | `{"detail": "...", "code": "..."}` |
| 429 | Login throttle | `{"detail": "..."}` plus `Retry-After` |

401, 403 and 405 apply everywhere and are not repeated below. An out-of-scope id **in a request body** is a 400 field error with the same text as a non-existent id, so it reveals nothing. For actions the check order is permission (403), row (404), body (400), state (409).

### Lists

- Envelope `{count, next, previous, results}`. `page`; `page_size` default 20, max 100 (an invalid or larger `page_size` falls back to the default or the cap; an invalid `page` is 404).
- `search`: DRF `SearchFilter`. Whitespace-separated terms are ANDed; each may match any search field (`icontains`). Only the first 20 terms are used.
- `ordering`: comma-separated whitelist, `-` for descending. Unlisted fields are ignored. A `pk` tie-break is always appended.
- `association=<id>`: honoured for global roles, ignored for association admins. Non-integer gives an empty result.
- Choice filters: empty or `all` means no filter; an unknown value gives an empty result (existing v1 convention).
- Unknown query params are ignored.

### Values

- Money: string with two decimals, via `campus_nexus.services.member_portal_finance.decimal_string`.
- Datetimes: ISO 8601, UTC (`TIME_ZONE="UTC"`). Naive input is read as UTC.
- **Naming rule:** a field backed by a model column uses the model's name (`amount_paid`, `event_date`, `submitted_at`). The doc's own error example is `{amount_paid: [...]}` (§8.2), which supports this. Choice fields also have `<field>_display`.
- Nullable strings are `null` only where stated; blank text columns are `""`.

Shared nested objects:

```
AssociationRef {id: int, name: str}
StaffRef       {id: int, full_name: str}           # get_full_name() or username
MemberRef      {id: int, full_name: str, registration_number: str|null, email: str}
NamedRef       {id: int, name: str}                # faculty, course
```

---

## 4. Endpoint specifications

### 4.1 Auth (W2)

**AdminUser**

| Field | Type | Source |
|---|---|---|
| `id` | int | `user.pk` |
| `username` | str | `user.username` |
| `full_name` | str | `get_full_name()` or `username` |
| `email` | str | `user.email`, may be `""` |
| `role` | str | role value above |
| `association` | AssociationRef or null | association admins only |
| `permissions` | str[] | keys above, in that order |

**POST `auth/login/`** `{username, password}`, both required. 200 `{access, refresh, user: AdminUser}`. 400 missing fields; 401 wrong credentials or inactive; 403 valid credentials without an admin role; 429.
- `AdminTokenObtainPairSerializer(TokenObtainPairSerializer)`. In `validate`, call `TokenObtainSerializer.validate(self, attrs)` (authenticates, raises 401), resolve the role, raise DRF `PermissionDenied` if none, **then** create the token and call `update_last_login`. No token may be issued before the role check. `is_valid` catches only `ValidationError`, so `PermissionDenied` becomes 403.
- Throttles in `throttles.py`, subclasses of `SimpleRateThrottle` with their own `rate` attribute, which bypasses `DEFAULT_THROTTLE_RATES`:
  - `AdminLoginThrottle`: scope `admin_api_login`, `5/min`, keyed on client address + lower-cased username.
  - `AdminLoginUsernameThrottle`: scope `admin_api_login_username`, `60/hour`, keyed on username only. `get_ident` trusts `X-Forwarded-For` while `NUM_PROXIES` is unset, so the first key alone can be evaded by changing that header.
  - Hash the key material with SHA-256. Handle a non-dict body and non-string username. All attempts count, including successful ones.

**POST `auth/refresh/`** `{refresh}`. 200 `{access, refresh}` (rotation and blacklisting are on). 400 missing; 401 invalid, expired, blacklisted, user deleted or inactive, or no admin role any more.
- `AdminTokenRefreshSerializer(TokenRefreshSerializer).validate`: decode with `self.token_class(attrs["refresh"])`, load the user with `.filter(...).first()`, raise `AuthenticationFailed` if missing or without access, then `super().validate(attrs)`. The pre-check matters: simplejwt 5.5.0 uses `.get()`, so a deleted user would be a 500.

**POST `auth/logout/`** `{refresh}`. 204. 400 `{"refresh": ["Refresh token is required."]}` or `{"detail": "Invalid refresh token."}`.
- `authentication_classes = ()`, `permission_classes = (AllowAny,)`: holding the refresh token is the proof. If it required a valid access token, an expired one would trigger the UI's refresh-and-retry, which replays the *old* refresh token and leaves the new one live.

**GET `auth/me/`** 200 AdminUser. `permission_classes = (HasAdminRole,)`.

**djoser** (`djoser_urls.py`, `djoser_views.py`)
- **Do not include `djoser.urls` or `djoser.urls.jwt`.** The latter's patterns have no end anchor (`^jwt/create/?`), so a restricted view placed before it is bypassed by `jwt/create` or `jwt/createx`, reaching the unrestricted, unthrottled token view. Declare explicit `path()`s: create uses `AdminLoginView`, refresh uses `AdminRefreshView`, verify uses simplejwt `TokenVerifyView`.
- `AdminDjoserUserViewSet(djoser.views.UserViewSet)`: `http_method_names = ["get", "post", "head", "options"]`; `get_permissions` returns `[HasAdminRole()]`. Map only `as_view({"get": "me"})` and `as_view({"post": "set_password"})`. **[probed]**: DELETE and PATCH on `me` return 405.
- `users/me/` returns `{email, id, username}`. `users/set_password/` takes `{current_password, new_password}`, returns 204, or 400 on either field.
- `djoser_views` is imported only from `djoser_urls`, which is included only when the app is installed.

### 4.2 Dashboard (W3)

**GET `dashboard/`** 200. No params.

| Field | Type | Definition (within scope) |
|---|---|---|
| `counts.members` | int or null | Global: `Member` count. Association admin: `Membership` count of the association, any status |
| `counts.active_memberships` | int or null | `status="active"` |
| `counts.applications_to_review` | int or null | `status="pending_approval"` |
| `counts.upcoming_events` | int or null | `event_date >= now` |
| `counts.open_feedback` | int or null | `status="open"` |
| `recent_applications` | ApplicationRow[] or null | newest 5 by `applied_at` |
| `upcoming_events` | EventRow[] or null | next 4 by `event_date` |
| `memberships_by_association` | `[{association: AssociationRef, memberships: int, active_memberships: int}]` or null | includes zero rows; ordered `-memberships, name` |
| `finance` | `{total_collected: money, total_outstanding: money}` or null | needs `payments.view` |

A value is null when the caller lacks the matching view key (`members.view` for members, active memberships and the breakdown).

`services.build_admin_dashboard(access, request) -> dict`. Reuse the applications and events row serializers and querysets. The breakdown queries `Association` with two `Count("memberships", ...)` over the one join, which does not inflate. `total_collected` = `total_recorded_payments(memberships)`; `total_outstanding` = sum of `open_balance` over `open_charges()` (4.6), so it agrees with the picker.

### 4.3 Associations (W3)

**GET `associations/`** Search `name`, `faculty__name`. Ordering `name` (default), `member_count`, `upcoming_event_count`, `created_at`.

Row: `id`, `name`, `association_type` (`academic` or `non_academic`, from `association_membership_category`), `faculty` NamedRef or null, `member_count` int (all statuses, as v1), `upcoming_event_count` int, `membership_fee` money or null.

Queryset: `select_related("faculty")`; both counts as correlated subqueries wrapped in `Coalesce(..., 0)` (two joined Counts would multiply rows); fee as `Subquery(Fee membership, order_by("-created_at").values("amount")[:1])`, the same rule as `get_required_membership_fee`. A dropdown should request `page_size=100`.

### 4.4 Members (W3)

**GET `members/`** Filters `association`. Search `first_name, last_name, registration_number, email, phone`. Ordering `first_name`, `last_name`, `registration_number`, `created_at`; default `first_name, last_name`.

Row: `id`, `first_name`, `last_name`, `full_name`, `email`, `registration_number` str or null, `member_type`, `member_type_display`, `course` NamedRef or null, `faculty` NamedRef or null (`member.faculty`, else `course.faculty`), `memberships: [{id, association: AssociationRef, status, status_display}]`.

**GET `members/<id>/`** adds `phone`, `nationality` (`""` if unset), `photo` absolute URL or null, `created_at`; each membership adds `joined_at`. 404 out of scope.

- Scope field `memberships__association_id`. The unique (member, association) constraint means one join adds no duplicates.
- `select_related("faculty", "course__faculty")`, and `Prefetch("memberships", queryset=Membership...select_related("association").order_by("association__name"))`. **For an association admin the prefetch queryset must also be scoped**, or other associations' memberships leak.
- `national_id_number` is deliberately excluded (sensitive, not requested by the doc).

### 4.5 Applications (W3)

**GET `applications/`** Filters `status` (`pending_approval, approved_pending_payment, active, rejected, cancelled`), `association`. Search `member__first_name, member__last_name, member__registration_number, member__email, association__name`. Ordering `applied_at`, `reviewed_at`; default `-applied_at`. No status param returns all; the UI's default tab sends `pending_approval`.

ApplicationRow: `id`, `member` MemberRef, `association` AssociationRef, `status`, `status_display`, `applied_at`, `reviewed_at` or null, `reviewed_by` StaffRef or null, `rejection_reason` str. No fee data: Guild and Dean lack `payments.view`. `select_related("member", "association", "reviewed_by")`.

**POST `applications/<id>/approve/`** Empty body. 200 ApplicationRow. 404; 409.

```python
with transaction.atomic():
    application = get_object_or_404(
        scope_to_association(MembershipApplication.objects.select_for_update(), access), pk=identifier)
    if application.status != MembershipApplication.STATUS_PENDING_APPROVAL:
        raise AdminConflict("Only pending applications can be approved.", "invalid_application_transition")
    approve_membership_application(application=application, reviewed_by=request.user)
```

The service silently returns for already approved or active rows, so the status check under the lock is what yields the 409. Do not add `select_related` to the locking query. Convert **every** `MembershipApplicationError` to `AdminConflict(exc.message, exc.code)` outside the `atomic` block. Codes: `membership_fee_not_configured`, `membership_already_exists`, `application_already_pending`, `academic_faculty_mismatch`, `academic_membership_limit_reached`, `academic_application_limit_reached`, `membership_creation_failed`. Re-read through the list queryset before serializing. No email is sent on approval (the membership is created inactive).

**POST `applications/<id>/reject/`** `{reason: str}`, required, trimmed, non-blank. 200 ApplicationRow. 400 `{"reason": [...]}`; 404; 409 `invalid_application_transition`. Resolve the row (404), validate, then call `reject_membership_application`, which locks and re-checks itself. The services write the audit entries and member notifications.

### 4.6 Payments and member picker (W3)

**GET `payments/`** Filters `association`. Search `membership__member__first_name, ...last_name, ...registration_number, ...email, reference_code`. Ordering `paid_at`, `recorded_at`, `amount_paid`; default `-paid_at, -recorded_at`.

PaymentRow:

| Field | Type | Source |
|---|---|---|
| `id` | int | |
| `reference_code` | str | |
| `amount_paid` | money | |
| `payment_method`, `payment_method_display` | str | `cash, momo, bank, other` |
| `status`, `status_display` | str | `recorded, reversed` |
| `paid_at`, `recorded_at` | datetime | |
| `recorded_by` | StaffRef or null | |
| `note` | str | |
| `member` | MemberRef | `membership.member` |
| `membership` | `{id, status, status_display}` | |
| `association` | AssociationRef | `membership.association` |
| `charge` | `{id, title, purpose, purpose_display, status}` or null | null for legacy rows |

`select_related("membership__member", "membership__association", "charge", "recorded_by")`; scope field `membership__association_id`.

**GET `memberships/`** Same envelope with **`page_size` default 8** (doc §11), via an `AdminPagination` subclass in `payments/views.py`. Filters `association`. Search: the member fields. Default ordering `member__first_name, member__last_name`; no `ordering` whitelist.

Row: `id` (membership id, sent as `membership` when recording), `member` MemberRef, `association` AssociationRef, `status`, `status_display`, `outstanding_balance` money (`"0.00"` if nothing is owed), `next_charge` `{id, title, purpose, purpose_display, balance: money, due_date: date|null}` or null.

`next_charge` is the charge the next payment will be applied to. `title` falls back to `purpose_display` when blank.

**Who is payable.** The doc says "active memberships", but an approved applicant's membership stays *inactive* until the fee is paid, and §12.5 requires recording exactly that payment. So payable means:

```python
Q(status="active") | Q(status="inactive", application__status="approved_pending_payment")
```

Suspended and other inactive memberships are not payable. The picker and the POST share this condition: `payable_memberships(access)` in `payments/services.py`.

**Open charges** (`payments/services.py`), shared by picker, POST and dashboard **[probed]**:

```python
MONEY = DecimalField(max_digits=14, decimal_places=2)

def open_charges():
    paid = (Payment.objects.filter(charge=OuterRef("pk"), status="recorded")
            .order_by().values("charge").annotate(total=Sum("amount_paid")).values("total"))
    return (
        Charge.objects.exclude(status="cancelled")
        .exclude(bill_membership__status__in=("waived", "cancelled"))
        .annotate(
            paid_total=Coalesce(Subquery(paid, output_field=MONEY), Value(Decimal("0.00")), output_field=MONEY),
            waived_total=Coalesce(F("bill_membership__amount_waived"), Value(Decimal("0.00")), output_field=MONEY),
        )
        .annotate(open_balance=ExpressionWrapper(
            F("amount_due") - F("paid_total") - F("waived_total"), output_field=MONEY))
        .filter(open_balance__gt=0)
        .order_by(F("due_date").asc(nulls_last=True), "created_at", "pk")
    )
```

It computes from payments, not `charge.status`, which can be stale (step 9). Picker: `Prefetch("charges", queryset=open_charges(), to_attr="open_charges")` plus `select_related("member", "association", "application")`; sum in Python. `application` is a reverse one-to-one: read it with `getattr(membership, "application", None)`.

**POST `payments/`** 201 = PaymentRow plus `email_sent: bool`.

| Field | Rule |
|---|---|
| `membership` | required int; must be in `payable_memberships(access)` |
| `amount_paid` | required, decimal, max 12 digits / 2 places, at least 0.01 |
| `payment_method` | choice, default `cash` |
| `reference_code` | optional, max 120, blank allowed; generated when blank; unique ignoring case |
| `paid_at` | optional datetime or `YYYY-MM-DD` (midnight UTC); default now. Set `input_formats=["iso-8601", "%Y-%m-%d"]` |
| `note` | optional, blank allowed |

Any `status`, `recorded_by`, `charge` or `fee` in the body is ignored.

Algorithm, `record_payment(*, access, actor, data) -> tuple[Payment, bool]`:

1. Validate the body. An unknown, out-of-scope or non-payable membership: 400 on `membership`. Use the standard "Invalid pk" text for unknown and out-of-scope rows alike; for an in-scope but non-payable one: "Payments can only be recorded for an active membership or one awaiting its membership fee."
2. Open `transaction.atomic()`.
3. Lock in the services' order, **application, then membership, then charges**, to avoid deadlocks with `approve_membership_application` and the payment signals. Each is a plain `select_for_update()` with no joins; evaluate the charges query ordered by `pk`.
4. Re-check under the lock that the membership is still payable (400 as in step 1).
5. `charges = list(open_charges().filter(membership_id=...))`, read after the locks. If empty: 400 `{"membership": ["This membership has no outstanding charge to pay."]}`. **Never create a charge.**
6. `select_payable_charge(charges, application)`: if the application is `approved_pending_payment` and its charge is in the list, use that (paying it activates the membership). Otherwise use the first: earliest `due_date`, undated last, then oldest. One payment always goes to one charge; there is no splitting, because the UI expects one payment and reference codes are unique.
7. If `amount_paid > charge.open_balance`: 400 on `amount_paid`. With one open charge: "Payment amount exceeds the outstanding balance of UGX {balance}." With several: "This payment applies to {title}, which has UGX {balance} outstanding. Record the remainder as a separate payment."
8. Build `Payment(charge=charge, membership=membership, fee=charge.fee, recorded_by=actor, status="recorded", ...)`; `full_clean()` (400 via `raise_validation_error`, covers duplicate reference codes); then:

   ```python
   email_sent = bool(membership.member.email)
   try:
       payment.save()
   except (OSError, ValueError):   # SMTP and socket errors are OSError, an unencodable address is ValueError
       if payment.pk is None:      # not a mail error: the row was never inserted
           raise
       logger.exception("Payment %s recorded but its email could not be sent", payment.pk)
       email_sent = False
   ```

   The `post_save` receivers run in registration order: charge and application sync, notification, **email**, bill status. The row is already inserted when the email fails, so catching here *inside* the atomic block keeps the payment, with the application and membership activated **[probed]**. Do not send another email.
9. Finalise, always, idempotently: `charge.refresh_from_db()`, `charge.recompute_status()`, clear `is_overdue` if paid, save `status, is_overdue`. The signal recomputes only charges linked to an application; without this a fully paid subscription charge stays `unpaid` **[probed]**. If the email failed and `charge.bill_membership_id` is set, also call `charge.bill_membership.update_status_from_payments()`, because that receiver was skipped.
10. `record_audit_event(actor=actor, action="payment_recorded", obj=payment, metadata={"amount_paid", "status", "charge_id"})`, all strings, as `PaymentAdmin` does.
11. Commit, reload through the list queryset, return 201.

`MembershipApplicationError` raised by the signal (`academic_membership_limit_reached`) propagates out of the atomic block, rolls everything back **[probed]**, and becomes 409. It is raised before the email is sent.

`email_sent: false` with a 201 means the payment **is** recorded and must not be resubmitted.

### 4.7 Events (W3)

**GET `events/`** Filters `when` (`upcoming`: `event_date >= now`; `past`: `< now`; `all` or absent), `association`. Search `title, venue, description`. Ordering `event_date`, `created_at`, `title`; default `event_date` for `upcoming`, otherwise `-event_date`. Implement the default as an `ordering` property on the view; DRF reads it with `getattr`.

EventRow: `id`, `title`, `description`, `event_date`, `venue`, `association` AssociationRef, `created_at`. `select_related("association")`.

**POST** 201 EventRow; **PUT/PATCH** 200 EventRow; **DELETE** 204.

| Field | Rule |
|---|---|
| `title` | required, max 200, non-blank |
| `description` | required, non-blank |
| `event_date` | required datetime; past dates allowed (no existing rule forbids them) |
| `venue` | required, max 150, non-blank |
| `association` | required for global roles; ignored and pinned for association admins |

- If an event has `posted_by` and its association would change: 400 on `association`, preserving the `EventAdmin` rule that both must match. `posted_by` is a `Membership`, not a user, so it stays null for API-created events; the audit log records who created them.
- Each write runs in `transaction.atomic()` with `full_clean()` and an audit event: `event_created`, `event_updated`, `event_deleted` (recorded before deletion, while the pk exists). Creation notifies active members through the existing signal. Deletion cascades to registrations.

### 4.8 Announcements (W3)

**GET `announcements/`** Filters `association`. Search `title, message`. Ordering `created_at`, `title`; default `-created_at`.

Row: `id`, `title`, `message`, `audience`, `audience_display`, `association` AssociationRef or null, `faculty` NamedRef or null, `is_published`, `created_at`, `posted_by` StaffRef or null.

Visibility, applied to every method through one `visible_announcements(access)`: superuser and Guild all; Dean `is_published=True`; association admin `audience="association"` **and** own `association_id`, drafts included. Filtering by `association_id` alone would expose guild-wide rows that carry an association.

| Write field | Rule |
|---|---|
| `title` | required, max 200, non-blank |
| `message` | required, non-blank |
| `audience` | `all, guild, association`; required on create for global roles. `faculty` is accepted only if the row already has it |
| `association` | required when the audience is `association` (400 on `association`) |
| `is_published` | bool, default true, also when missing from form data |

- Association admins: `audience` and `association` are ignored and forced to `association` / own.
- After merging, clear `association` unless the audience is `association`, and `faculty` unless it is `faculty`. Then `full_clean()` and save.
- `posted_by` is set on create only. Audit: `announcement_created`, `announcement_updated`, `announcement_deleted`. Publishing notifies members through the existing signals, once per announcement.

### 4.9 Feedback (W3)

**GET `feedback/`** Filters `status` (`open, in_review, resolved, closed`), `association`. Search `subject, message, member__first_name, member__last_name, member__registration_number, member__email`. Ordering `submitted_at`, `updated_at`; default `-submitted_at`.

Row and detail are identical: `id`, `category`, `category_display`, `subject`, `message`, `status`, `status_display`, `association` AssociationRef or null, `member` MemberRef or null, `admin_response` (`""` if none), `responded_by` StaffRef or null, `responded_at` or null, `submitted_at`, `updated_at`. `select_related("association", "member", "responded_by")`.

**POST `feedback/<id>/respond/`** `{status?, admin_response?}`, at least one required (400 `non_field_errors`). `admin_response` is trimmed; blank is allowed and clears the reply, as in the Django admin. Any status may follow any other. 200 row; 400; 404.

Inside `atomic()`: lock the scoped row (no joins), capture `old_status` and `old_response`, assign the supplied fields, call `apply_admin_feedback_update(feedback=..., actor=request.user, old_status=..., old_response=...)`. It saves, audits, notifies, and sets `responded_by/at` only when a non-blank reply changed.

---

## 5. Shared layer contract (W2)

### 5.1 `access.py`

```python
ROLE_SUPERUSER, ROLE_DEAN, ROLE_GUILD, ROLE_ASSOCIATION_ADMIN = "superuser", "dean", "guild", "association_admin"
ALL_PERMISSIONS: tuple[str, ...]                    # section 3 order
ROLE_PERMISSIONS: dict[str, tuple[str, ...]]        # the only place roles map to keys

@dataclass(frozen=True)
class AdminAccess:
    role: str
    permissions: tuple[str, ...]
    association: Association | None = None          # set only for association admins

    @property
    def association_id(self) -> int | None: ...     # None means global scope
    def has(self, key: str) -> bool: ...

def resolve_admin_access(user) -> AdminAccess | None    # None: no admin access
def get_admin_access(request) -> AdminAccess | None     # cached on the DRF request
```

Cache on the request, not the user: tests reuse one user object across requests.

### 5.2 `permissions.py`

```python
class HasAdminRole(BasePermission): ...                 # any admin role

def admin_permission(view_key: str, write_key: str | None = None) -> type[BasePermission]
```

`admin_permission`: safe methods need `view_key`; other methods need `write_key`, or `view_key` when it is None.

```python
permission_classes = (admin_permission("events.view", "events.manage"),)
permission_classes = (admin_permission("applications.review"),)
```

### 5.3 `scoping.py`

```python
def scope_to_association(queryset, access: AdminAccess, field: str = "association_id") -> QuerySet
    # own association only for association admins; unchanged for global roles
def filter_by_association(queryset, request, field: str = "association_id") -> QuerySet
    # scope_to_association, plus ?association= for global roles
def filter_by_choice(queryset, request, param: str, choices, field: str | None = None) -> QuerySet
    # choices = model (value, label) pairs; field defaults to param
```

Lists use `filter_by_association`; detail, write and action lookups use `scope_to_association`.

### 5.4 `pagination.py`, `filters.py`

```python
class AdminPagination(PageNumberPagination)      # 20, "page_size", max 100
class AdminSearchFilter(SearchFilter)            # first 20 terms only
class AdminOrderingFilter(OrderingFilter)        # appends "-pk" unless pk/id is already ordered
```

### 5.5 `exceptions.py`

```python
class AdminConflict(APIException):               # 409, body {"detail": ..., "code": ...}
    def __init__(self, detail: str, code: str = "conflict"): ...

def raise_validation_error(exc: django.core.exceptions.ValidationError) -> NoReturn
    # raises DRF ValidationError; "__all__" becomes "non_field_errors"
```

DRF does not rename `__all__` itself. Set `self.detail` to the two-key dict; the default handler then returns it as is.

### 5.6 `mixins.py`

```python
class AdminAPIMixin:                             # every view with a role
    lookup_url_kwarg = "identifier"
    parser_classes = ADMIN_PARSER_CLASSES        # the auth views set it too
    @property
    def access(self) -> AdminAccess: ...

class AdminListMixin(AdminAPIMixin):             # list views only
    pagination_class = AdminPagination
    filter_backends = (AdminSearchFilter, AdminOrderingFilter)
    ordering_fields = ()                         # views override; empty means none allowed
```

Every view sets its own `permission_classes`. Detail views use `AdminAPIMixin`: DRF's `get_object` also runs filter backends, so `?search=` would affect them.

### 5.7 `serializers.py`

`AssociationRefSerializer`, `NamedRefSerializer`, `StaffRefSerializer`, `MemberRefSerializer` (read-only, section 3 shapes), and:

```python
class PinnedAssociationMixin:
    pinned_fields = ("association",)             # announcements: ("audience", "association")
    # __init__: pops pinned_fields when get_admin_access(self.context["request"]).association_id is set
```

Popping makes the values truly ignored, even invalid ones. The write serializer then sets the pinned association itself. Global association input is `PrimaryKeyRelatedField(queryset=Association.objects.all())`.

### 5.8 `urls.py`

```python
urlpatterns = [
    path("auth/", include("campus_nexus.api.admin.auth.urls")),
    path("dashboard/", include("campus_nexus.api.admin.dashboard.urls")),
    path("associations/", include("campus_nexus.api.admin.associations.urls")),
    path("members/", include("campus_nexus.api.admin.members.urls")),
    path("applications/", include("campus_nexus.api.admin.applications.urls")),
    path("events/", include("campus_nexus.api.admin.events.urls")),
    path("announcements/", include("campus_nexus.api.admin.announcements.urls")),
    path("feedback/", include("campus_nexus.api.admin.feedback.urls")),
    path("", include("campus_nexus.api.admin.payments.urls")),   # payments/ and memberships/
]
```

`auth/urls.py` appends `path("djoser/", include("campus_nexus.api.admin.auth.djoser_urls"))` only if `apps.is_installed("djoser")`.

### 5.9 Names W3 shares between its own packages

`applications.serializers.ApplicationRowSerializer`, `applications.views.applications_queryset()`, `events.serializers.EventRowSerializer`, `events.views.events_queryset()`, `payments.services.{open_charges, payable_memberships, select_payable_charge, record_payment}`.

---

## 6. Edge cases (W4 checklist)

- Every endpoint: 401 anonymous, 403 for a member, 403 for staff without a role; each role against each key.
- Multi-role precedence; `is_staff=False` or `is_active=False` on a role holder.
- Association admin: `?association=<other>` ignored; other association's row 404 on detail, edit, delete, approve, reject, respond; body association ignored; another association's memberships absent from member rows; picker and payment limited to own.
- Dean sees no drafts, including by id. Association admin does not see `all`/`guild` announcements, even ones carrying their association.
- Approve twice, approve rejected, approve without a configured fee, approve an ineligible member: 409. Reject blank reason: 400.
- Payments: full fee activates the membership; partial does not; above balance 400; second payment above the remainder 400; nothing owed 400 and **no charge created**; reversed payments do not count; two open charges use the ordering and message above; suspended membership 400; duplicate reference in another case 400; subscription charge ends `paid`; signal conflict 409 with no payment row; Guild and Dean 403.
- Email failure: patch `campus_nexus.signals.send_mail` with `SMTPException` and `ConnectionRefusedError`. Expect 201, `email_sent: false`, one payment row, membership active, bill status updated.
- Money values are strings; counts are not inflated when an association has several members, events and fees.
- Lists run a constant number of queries as rows grow (`assertNumQueries`).
- Login throttle: clear the cache in `setUp`, since repeated logins with one username otherwise hit 429. Prefer `force_authenticate` outside the auth tests.
- URLconf imports with djoser absent. `jwt/createx/`, `users/`, and `users/<id>/` under `auth/djoser/` are 404.
- Notifications use `on_commit`: wrap in `captureOnCommitCallbacks(execute=True)`.
- SQLite ignores row locks, so true concurrency is not covered by the test suite.
- `MembershipApplicationError` is a frozen dataclass. Do not let it cross a generator-based `@contextmanager`, which assigns `__traceback__` and can raise `FrozenInstanceError`. `transaction.atomic` is safe.

---

## 7. Requirement traceability

| Doc | Requirement | Where |
|---|---|---|
| §5 | login, me, refresh, logout; member gets 403 | 4.1 |
| §6 | permission keys and role table | 3, 5.1 |
| §6, §14.2 | server refuses and scopes on every endpoint | 5.2, 5.3 |
| §8.1 | decimal strings, ISO dates, `Page<T>` | 3 |
| §8.2 | parsable errors, 204 | 3 |
| §8.3 | missing key 403, out of scope 404, association filter pinned | 3 |
| §9 | 20 per page, search on every list | 3 |
| §11 Overview | five counts, 5 applications, 4 events, bars, money panel | 4.2 |
| §11 Associations | type, members, upcoming events, fee | 4.3 |
| §11 Members | list, association filter, detail | 4.4 |
| §11, §12 Applications | tabs, approve, reject with reason, then payment | 4.5, 4.6 |
| §11 Events | tabs, CRUD, forced association | 4.7 |
| §11 Payments | list, picker of 8 with amount owed, record | 4.6 |
| §11 Announcements | audiences, drafts, CRUD | 4.8 |
| §11 Feedback | tabs, read, reply and status | 4.9 |
| User request | djoser auth URLs | 4.1 |

---

## 8. Gaps, conflicts and assumptions

**Unconfirmed contract**
1. `CONTRACT.md` and `types.ts` are not in the workspace (the frontend folder is empty). Paths, field names, param names (`when`, `search`, `page_size`), nesting, and the `respond` path are ours; the frontend adapts (doc §14.6).
2. `role: "superuser"` is not in the doc's role table; the UI's role badge may not know it. Feedback `closed`, application `cancelled` and audience `faculty` also have no UI tab or option.

**Doc overrides existing Django admin rules** (reversible in `ROLE_PERMISSIONS` or the named queryset)

3. Guild may review applications and answer feedback; `admin.py` forbids both.
4. Association admins may list their members; `MemberAdmin` and `test_admin_privacy.py` forbid it in the Django admin.
5. Association admins may edit and delete any announcement addressed to their association, not only their own posts; deletion is superuser-only in `admin.py`. They no longer see `all` announcements here.
6. Association admins see only their own events; the Django admin shows all.

**Payments**

7. **Subscription charges are created lazily, only by the legacy admin (Charges page, reminders, fee payments, import).** Nothing in this API creates them, so an active member may show `0.00` owed and be unpayable for the new cycle until staff open the legacy Charges page. The same applies to memberships added directly in the Django admin, which have no fee charge, and to bills, which have no charge until one is made.
8. No charge picker in the form means oldest-due-first allocation. An optional `charge` field would be the natural follow-up.
9. Reference codes have no database constraint, so two simultaneous payments with the same code on different memberships could both pass. Fixing it needs a migration.
10. No idempotency key: a double-submitted *partial* payment without a reference code is recorded twice if the balance allows.
11. The email is sent inside the transaction with rows locked, and `EMAIL_TIMEOUT` is unset, so a hanging mail server blocks the request.
12. Existing signal text says "A cash payment of ..." for every payment method.
13. `Fee.allow_installments` is enforced nowhere today and is not enforced here.
14. Outstanding totals exclude waived amounts, as `BillMembership.balance` does; the member portal's totals include them. If one bill ever had several charges, the waiver would be deducted from each. A settled, partly waived charge keeps `status: "partial"`, because `Charge.recompute_status` ignores waivers.

**Roles**

- `CanManagePayments` denies payments to a superuser who also has a Dean or Guild record; here superuser takes precedence. Model validation already forbids that combination.

**Security and deployment**

15. **Blocker:** `/api/v2/campus_nexus/` lets any authenticated user, members included, read and write members, memberships, events, fees and feedback, bypassing all scoping here. Out of scope to fix.
16. djoser is only in development `INSTALLED_APPS` and absent from `requirements.txt`. Production needs both before `auth/djoser/` exists there. The UI's own auth endpoints do not depend on it.
17. Changing a password does not revoke issued tokens.
18. The per-username login limit lets an attacker lock a known username out of this API for up to an hour; the Django admin login is separate. `NUM_PROXIES` should be set behind a proxy. Throttle counters need a cache shared by all workers.
19. Production `CORS_ALLOWED_ORIGINS` must include the admin UI origin.
20. Creating an event or publishing an announcement writes notifications one by one in the request; large audiences will be slow.

**Deferred** (doc §16): payment reversal, charges and fees views, association editing, cabinets, membership suspension, event registrations and check-in, announcement scheduling and faculty audience, bulk actions, exports, audit log screen, forgot-password flow, session list, trend charts, OpenAPI. djoser registration, user CRUD, username change, activation and reset routes stay unmounted.
