# Admin API: frontend handoff

For the developer connecting the Campus Nexus Admin UI to the real backend. The JSON examples were captured from the running code with fictional data; tokens and long lists are shortened.

**Read these first**

1. **Field names need checking against `types.ts`.** `CONTRACT.md` and `types.ts` were not available when this was built, so JSON names follow the backend's model fields. Where they differ, change the types first, as the UI documentation (section 14) advises.
2. **A 201 from "record payment" always means the money is recorded**, even with `email_sent: false`. Never resubmit it.
3. **There is a fourth role, `superuser`**, which the UI documentation does not list. It holds every permission.

---

## 1. Overview

| | |
|---|---|
| Base URL | `{VITE_API_BASE_URL}/api/v1/admin/` |
| Version | `v1`, in the path |
| Authentication | JWT: `Authorization: Bearer <access>` |
| Body | JSON, with `Content-Type: application/json` |
| Trailing slash | Required on every path |
| Token lifetime | Access 15 minutes, refresh 7 days (server defaults) |
| CORS | `http://localhost:5173` and `http://127.0.0.1:5173` are allowed in development. The production origin must be added to `CORS_ALLOWED_ORIGINS` |

### Roles and permissions

Check `user.permissions`, not the role name. The server enforces both the permission and the data scope on every call.

| Permission | superuser | guild | dean | association_admin |
|---|:-:|:-:|:-:|:-:|
| `dashboard.view` | yes | yes | yes | yes |
| `associations.view` | yes | yes | yes | no |
| `members.view` | yes | yes | yes | yes |
| `applications.view` | yes | yes | yes | yes |
| `applications.review` | yes | yes | no | yes |
| `events.view` | yes | yes | yes | yes |
| `events.manage` | yes | yes | no | yes |
| `payments.view` | yes | no | no | yes |
| `payments.record` | yes | no | no | yes |
| `announcements.view` | yes | yes | published only | yes |
| `announcements.manage` | yes | yes | no | yes |
| `feedback.view` | yes | yes | yes | yes |
| `feedback.respond` | yes | yes | no | yes |

An association admin sees and changes only their own association's data. Any `association` they send, as a filter or in a body, is ignored.

---

## 2. Endpoint reference

Paths are relative to `/api/v1/admin/`. Every protected endpoint can also return 401, and 403 when the permission is missing; those are not repeated.

### Authentication

#### POST `auth/login/`

Public. Request:

```json
{"username": "coders.admin", "password": "Example-Pass-2027"}
```

200:

```json
{
  "access": "eyJhbGciOiJI...<jwt>",
  "refresh": "eyJhbGciOiJI...<jwt>",
  "user": {
    "id": 4,
    "username": "coders.admin",
    "full_name": "Casey Coder",
    "email": "coders.admin@example.com",
    "role": "association_admin",
    "association": {"id": 1, "name": "Coders Club"},
    "permissions": [
      "dashboard.view",
      "members.view",
      "applications.view",
      "applications.review",
      "events.view",
      "events.manage",
      "payments.view",
      "payments.record",
      "announcements.view",
      "announcements.manage",
      "feedback.view",
      "feedback.respond"
    ]
  }
}
```

`association` is `null` for every role except `association_admin`.

Errors: 400 missing field; 401 wrong credentials or disabled account; 403 valid credentials without an admin role (for example a member); 429 too many attempts.

#### POST `auth/refresh/`

Public. Send the refresh token:

```json
{"refresh": "eyJhbGciOiJI...<jwt>"}
```

200. **Store both tokens**; the old refresh token stops working:

```json
{"access": "eyJhbGciOiJI...<jwt>", "refresh": "eyJhbGciOiJI...<jwt>"}
```

Errors: 400 missing; 401 invalid, expired or already used, or the user no longer has an admin role.

#### POST `auth/logout/`

Send `{"refresh": "<refresh token>"}`. No access token is needed. 204, no body. Errors: 400 missing, invalid or already used token.

#### GET `auth/me/`

200, the same `user` object as login:

```json
{
  "id": 3,
  "username": "guild.example",
  "full_name": "Gale Guild",
  "email": "guild.example@example.com",
  "role": "guild",
  "association": null,
  "permissions": [
    "dashboard.view",
    "associations.view",
    "members.view",
    "applications.view",
    "applications.review",
    "events.view",
    "events.manage",
    "announcements.view",
    "announcements.manage",
    "feedback.view",
    "feedback.respond"
  ]
}
```

#### Djoser routes

Available only where the `djoser` package is enabled: development now, not production (see section 5). **Use the endpoints above for the UI's own sign-in.** `set_password` is the only one that adds something, for a future account page.

| Method and path | Request | Success |
|---|---|---|
| POST `auth/djoser/jwt/create/` | as login | 200, as login |
| POST `auth/djoser/jwt/refresh/` | as refresh | 200, as refresh |
| POST `auth/djoser/jwt/verify/` | `{"token": "<token>"}` | 200 `{}`; 401 if invalid |
| GET `auth/djoser/users/me/` | none | 200 `{"email": "dean.example@example.com", "id": 2, "username": "dean.example"}` |
| POST `auth/djoser/users/set_password/` | `{"current_password": "...", "new_password": "..."}` | 204; 400 on either field |

Djoser's registration, user management and password-reset routes are deliberately not available. Changing a password does not sign out existing sessions.

### Overview page

#### GET `dashboard/` (`dashboard.view`)

No parameters. 200 (lists shortened):

```json
{
  "counts": {
    "members": 5,
    "active_memberships": 4,
    "applications_to_review": 1,
    "upcoming_events": 2,
    "open_feedback": 1
  },
  "recent_applications": [
    {
      "id": 3,
      "member": {
        "id": 5,
        "full_name": "Eden Trial",
        "registration_number": "EX/2027/005",
        "email": "eden.trial@example.com"
      },
      "association": {"id": 2, "name": "Debate Society"},
      "status": "pending_approval",
      "status_display": "Pending Approval",
      "applied_at": "2026-12-30T15:34:18.805765Z",
      "reviewed_at": null,
      "reviewed_by": null,
      "rejection_reason": ""
    }
  ],
  "upcoming_events": [
    {
      "id": 1,
      "title": "Intro to Git",
      "description": "Hands-on session.",
      "event_date": "2027-01-06T15:34:18.805989Z",
      "venue": "Lab 2",
      "association": {"id": 1, "name": "Coders Club"},
      "created_at": "2026-12-30T15:34:18.806264Z"
    }
  ],
  "memberships_by_association": [
    {"association": {"id": 1, "name": "Coders Club"}, "memberships": 2, "active_memberships": 2},
    {"association": {"id": 2, "name": "Debate Society"}, "memberships": 2, "active_memberships": 2}
  ],
  "finance": {"total_collected": "20000.00", "total_outstanding": "0.00"}
}
```

- `recent_applications` holds up to 5 items, `upcoming_events` up to 4.
- `finance` is `null` without `payments.view`. Any other section or count is `null` without its view permission.
- For an association admin, `memberships_by_association` has one entry, and `counts.members` counts memberships in their association.

### Associations

#### GET `associations/` (`associations.view`)

Search: name, faculty. `ordering`: `name` (default), `member_count`, `upcoming_event_count`, `created_at`. 200:

```json
{
  "count": 2,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 2,
      "name": "Debate Society",
      "association_type": "non_academic",
      "faculty": null,
      "member_count": 2,
      "upcoming_event_count": 1,
      "membership_fee": "10000.00"
    }
  ]
}
```

`association_type` is `academic` or `non_academic`. `membership_fee` is `null` when none is set. For dropdowns, request `?page_size=100`.

### Members

#### GET `members/` (`members.view`)

Filter: `association`. Search: name, registration number, email, phone. `ordering`: `first_name`, `last_name`, `registration_number`, `created_at`. 200:

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "first_name": "Alex",
      "last_name": "Sample",
      "full_name": "Alex Sample",
      "email": "alex.sample@example.com",
      "registration_number": "EX/2027/001",
      "member_type": "student",
      "member_type_display": "Student",
      "course": {"id": 1, "name": "BSc Computer Science"},
      "faculty": {"id": 1, "name": "Faculty of Science"},
      "memberships": [
        {
          "id": 1,
          "association": {"id": 1, "name": "Coders Club"},
          "status": "active",
          "status_display": "Active"
        },
        {
          "id": 2,
          "association": {"id": 2, "name": "Debate Society"},
          "status": "active",
          "status_display": "Active"
        }
      ]
    }
  ]
}
```

`registration_number`, `course` and `faculty` can be `null`. `member_type`: `student`, `alumni`, `external`.

#### GET `members/{id}/` (`members.view`)

The row above plus contact details, and `joined_at` on each membership. 200:

```json
{
  "id": 1,
  "first_name": "Alex",
  "last_name": "Sample",
  "full_name": "Alex Sample",
  "email": "alex.sample@example.com",
  "registration_number": "EX/2027/001",
  "member_type": "student",
  "member_type_display": "Student",
  "course": {"id": 1, "name": "BSc Computer Science"},
  "faculty": {"id": 1, "name": "Faculty of Science"},
  "memberships": [
    {
      "id": 1,
      "association": {"id": 1, "name": "Coders Club"},
      "status": "active",
      "status_display": "Active",
      "joined_at": "2026-12-30T15:34:18.801690Z"
    },
    {
      "id": 2,
      "association": {"id": 2, "name": "Debate Society"},
      "status": "active",
      "status_display": "Active",
      "joined_at": "2026-12-30T15:34:18.803146Z"
    }
  ],
  "phone": "+256700000001",
  "nationality": "",
  "photo": null,
  "created_at": "2026-12-30T15:34:18.794637Z"
}
```

`photo` is a full URL or `null`. Errors: 404.

### Applications

#### GET `applications/` (`applications.view`)

Filters: `status`, `association`. Search: member name, registration number, email, association. `ordering`: `applied_at`, `reviewed_at`; default `-applied_at`. 200 for `?status=pending_approval` (shortened):

```json
{
  "count": 3,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 3,
      "member": {
        "id": 5,
        "full_name": "Eden Trial",
        "registration_number": "EX/2027/005",
        "email": "eden.trial@example.com"
      },
      "association": {"id": 2, "name": "Debate Society"},
      "status": "pending_approval",
      "status_display": "Pending Approval",
      "applied_at": "2026-12-30T15:34:18.805765Z",
      "reviewed_at": null,
      "reviewed_by": null,
      "rejection_reason": ""
    }
  ]
}
```

| Tab | `status` |
|---|---|
| To review | `pending_approval` |
| Awaiting payment | `approved_pending_payment` |
| Active | `active` |
| Rejected | `rejected` |
| All | omit, or `all` |

`cancelled` also exists (withdrawn by the member) and appears under All.

#### POST `applications/{id}/approve/` (`applications.review`)

No body. 200, the updated row:

```json
{
  "id": 1,
  "member": {
    "id": 2,
    "full_name": "Blair Demo",
    "registration_number": "EX/2027/002",
    "email": "blair.demo@example.com"
  },
  "association": {"id": 1, "name": "Coders Club"},
  "status": "approved_pending_payment",
  "status_display": "Approved - Pending Payment",
  "applied_at": "2026-12-30T15:34:18.804408Z",
  "reviewed_at": "2026-12-30T15:34:19.037738Z",
  "reviewed_by": {"id": 3, "full_name": "Gale Guild"},
  "rejection_reason": ""
}
```

Errors: 404; 409, with these `code` values:

| `code` | Meaning |
|---|---|
| `invalid_application_transition` | No longer pending; reload the list |
| `membership_fee_not_configured` | The association has no membership fee set |
| `membership_already_exists`, `application_already_pending` | Duplicate for this association |
| `academic_faculty_mismatch` | Member belongs to a different faculty |
| `academic_membership_limit_reached`, `academic_application_limit_reached` | Only one academic association is allowed |
| `membership_creation_failed` | The membership could not be prepared |

Some of the 409 `detail` texts are worded for the member ("You already belong to..."), so consider mapping `code` to your own wording.

#### POST `applications/{id}/reject/` (`applications.review`)

The member sees the reason. Request:

```json
{"reason": "Registration number could not be verified."}
```

200, the updated row, with `status: "rejected"` and `rejection_reason` filled in:

```json
{
  "id": 2,
  "member": {
    "id": 3,
    "full_name": "Charlie Mock",
    "registration_number": "EX/2027/003",
    "email": "charlie.mock@example.com"
  },
  "association": {"id": 1, "name": "Coders Club"},
  "status": "rejected",
  "status_display": "Rejected",
  "applied_at": "2026-12-30T15:34:18.805245Z",
  "reviewed_at": "2026-12-30T15:34:19.056909Z",
  "reviewed_by": {"id": 4, "full_name": "Casey Coder"},
  "rejection_reason": "Registration number could not be verified."
}
```

Errors: 400 on `reason`; 404; 409 `invalid_application_transition`.

### Events

#### GET `events/` (`events.view`)

Filters: `when` (`upcoming`, `past`, `all`), `association`. Search: title, venue, description. `ordering`: `event_date`, `created_at`, `title`. Upcoming lists the soonest first; the others list the latest first. 200 (shortened):

```json
{
  "count": 2,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "title": "Intro to Git",
      "description": "Hands-on session.",
      "event_date": "2027-01-06T15:34:18.805989Z",
      "venue": "Lab 2",
      "association": {"id": 1, "name": "Coders Club"},
      "created_at": "2026-12-30T15:34:18.806264Z"
    }
  ]
}
```

#### GET `events/{id}/` (`events.view`)

200, one event:

```json
{
  "id": 1,
  "title": "Intro to Git",
  "description": "Hands-on session.",
  "event_date": "2027-01-06T15:34:18.805989Z",
  "venue": "Lab 2",
  "association": {"id": 1, "name": "Coders Club"},
  "created_at": "2026-12-30T15:34:18.806264Z"
}
```

Errors: 404.

#### POST `events/` (`events.manage`)

```json
{
  "title": "Hackathon",
  "description": "Bring a laptop.",
  "event_date": "2027-05-01T09:00:00Z",
  "venue": "Lab 1",
  "association": 1
}
```

All fields are required, except that `association` is ignored for association admins. Limits: `title` 200 characters, `venue` 150. Past dates are accepted. 201:

```json
{
  "id": 3,
  "title": "Hackathon",
  "description": "Bring a laptop.",
  "event_date": "2027-05-01T09:00:00Z",
  "venue": "Lab 1",
  "association": {"id": 1, "name": "Coders Club"},
  "created_at": "2026-12-30T15:34:19.393714Z"
}
```

Errors: 400.

#### PUT or PATCH `events/{id}/` (`events.manage`)

PUT takes the full body above; PATCH takes only the changes, for example:

```json
{"title": "Hackathon 2027"}
```

200:

```json
{
  "id": 3,
  "title": "Hackathon 2027",
  "description": "Bring a laptop.",
  "event_date": "2027-05-01T09:00:00Z",
  "venue": "Lab 3",
  "association": {"id": 1, "name": "Coders Club"},
  "created_at": "2026-12-30T15:34:19.393714Z"
}
```

Errors: 400, including when moving an event that a member posted to another association; 404.

#### DELETE `events/{id}/` (`events.manage`)

204, no body. This also deletes the event's registrations. Errors: 404.

### Payments

#### GET `memberships/` (`payments.record`)

The member picker for the payment form. Returns **8 per page** by default. Filter: `association`. Search: name, registration number, email. 200 for `?search=blair`:

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 4,
      "member": {
        "id": 2,
        "full_name": "Blair Demo",
        "registration_number": "EX/2027/002",
        "email": "blair.demo@example.com"
      },
      "association": {"id": 1, "name": "Coders Club"},
      "status": "inactive",
      "status_display": "Inactive",
      "outstanding_balance": "20000.00",
      "next_charge": {
        "id": 1,
        "title": "Membership",
        "purpose": "membership_fee",
        "purpose_display": "Membership Fee",
        "balance": "20000.00",
        "due_date": "2026-12-30"
      }
    }
  ]
}
```

- It lists active memberships **and** approved applicants waiting to pay, whose membership is still `inactive`.
- `outstanding_balance` is everything owed. `next_charge` is the one charge the next payment goes to, so **limit the amount to `next_charge.balance`**, not `outstanding_balance`.
- `next_charge` is `null` when nothing is owed. Disable selection then, because the payment would be refused.

#### POST `payments/` (`payments.record`)

```json
{
  "membership": 4,
  "amount_paid": "15000.00",
  "payment_method": "momo",
  "reference_code": "MM-EXAMPLE-1",
  "paid_at": "2027-01-05",
  "note": "Paid at the front desk"
}
```

| Field | Rule |
|---|---|
| `membership` | Required. The integer `id` from the picker |
| `amount_paid` | Required. Greater than 0, up to 2 decimals, at most `next_charge.balance` |
| `payment_method` | `cash` (default), `momo`, `bank`, `other` |
| `reference_code` | Optional, up to 120 characters, unique. Generated when blank |
| `paid_at` | Optional datetime, or `YYYY-MM-DD`. Default: now |
| `note` | Optional |

201. Here the payment settles the fee, so the membership becomes active:

```json
{
  "id": 2,
  "reference_code": "MM-EXAMPLE-1",
  "amount_paid": "15000.00",
  "payment_method": "momo",
  "payment_method_display": "Mobile Money",
  "status": "recorded",
  "status_display": "Recorded",
  "paid_at": "2027-01-05T00:00:00Z",
  "recorded_at": "2026-12-30T15:34:19.215465Z",
  "recorded_by": {"id": 4, "full_name": "Casey Coder"},
  "note": "Paid at the front desk",
  "member": {
    "id": 2,
    "full_name": "Blair Demo",
    "registration_number": "EX/2027/002",
    "email": "blair.demo@example.com"
  },
  "membership": {"id": 4, "status": "active", "status_display": "Active"},
  "association": {"id": 1, "name": "Coders Club"},
  "charge": {
    "id": 1,
    "title": "Membership",
    "purpose": "membership_fee",
    "purpose_display": "Membership Fee",
    "status": "paid"
  },
  "email_sent": true
}
```

If `email_sent` is `false`, the payment is recorded but the member got no receipt email.

Errors: 400 on `membership`, `amount_paid`, `reference_code` or another field; 409 `academic_membership_limit_reached`, in which case nothing is recorded.

#### GET `payments/` (`payments.view`)

Filter: `association`. Search: member name, registration number, email, reference code. `ordering`: `paid_at`, `recorded_at`, `amount_paid`; default `-paid_at`. 200 for `?page_size=1`:

```json
{
  "count": 2,
  "next": "http://127.0.0.1:8000/api/v1/admin/payments/?page=2&page_size=1",
  "previous": null,
  "results": [
    {
      "id": 2,
      "reference_code": "MM-EXAMPLE-1",
      "amount_paid": "15000.00",
      "payment_method": "momo",
      "payment_method_display": "Mobile Money",
      "status": "recorded",
      "status_display": "Recorded",
      "paid_at": "2027-01-05T00:00:00Z",
      "recorded_at": "2026-12-30T15:34:19.215465Z",
      "recorded_by": {"id": 4, "full_name": "Casey Coder"},
      "note": "Paid at the front desk",
      "member": {
        "id": 2,
        "full_name": "Blair Demo",
        "registration_number": "EX/2027/002",
        "email": "blair.demo@example.com"
      },
      "membership": {"id": 4, "status": "active", "status_display": "Active"},
      "association": {"id": 1, "name": "Coders Club"},
      "charge": {
        "id": 1,
        "title": "Membership",
        "purpose": "membership_fee",
        "purpose_display": "Membership Fee",
        "status": "paid"
      }
    }
  ]
}
```

`status`: `recorded`, `reversed`. `recorded_by` and `charge` can be `null` on older records, and `charge.title` can be blank (show `purpose_display`).

### Announcements

#### GET `announcements/` (`announcements.view`)

Filter: `association`. Search: title, message. `ordering`: `created_at`, `title`; default `-created_at`. The Dean sees published ones only. An association admin sees only those addressed to their association, drafts included. 200:

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "title": "Welcome",
      "message": "Welcome back.",
      "audience": "association",
      "audience_display": "Specific Association",
      "association": {"id": 1, "name": "Coders Club"},
      "faculty": null,
      "is_published": true,
      "created_at": "2026-12-30T15:34:19.434168Z",
      "posted_by": {"id": 3, "full_name": "Gale Guild"}
    }
  ]
}
```

#### GET `announcements/{id}/` (`announcements.view`)

200, one object as in the list above. Errors: 404.

#### POST `announcements/` (`announcements.manage`)

Guild or superuser:

```json
{"title": "Welcome", "message": "Welcome back.", "audience": "association", "association": 1}
```

Association admin (`audience` and `association` are set by the server):

```json
{"title": "Draft", "message": "To be confirmed.", "is_published": false}
```

| Field | Rule |
|---|---|
| `title` | Required, up to 200 characters |
| `message` | Required |
| `audience` | `all`, `guild`, `association`. Required for Guild and superuser |
| `association` | Required when `audience` is `association` |
| `is_published` | Default `true`; `false` saves a draft |

201, for the first request:

```json
{
  "id": 1,
  "title": "Welcome",
  "message": "Welcome back.",
  "audience": "association",
  "audience_display": "Specific Association",
  "association": {"id": 1, "name": "Coders Club"},
  "faculty": null,
  "is_published": true,
  "created_at": "2026-12-30T15:34:19.434168Z",
  "posted_by": {"id": 3, "full_name": "Gale Guild"}
}
```

Errors: 400.

#### PUT or PATCH `announcements/{id}/` (`announcements.manage`)

PATCH example:

```json
{"is_published": false}
```

200:

```json
{
  "id": 1,
  "title": "Welcome",
  "message": "Welcome back, everyone.",
  "audience": "all",
  "audience_display": "Everyone",
  "association": null,
  "faculty": null,
  "is_published": false,
  "created_at": "2026-12-30T15:34:19.434168Z",
  "posted_by": {"id": 3, "full_name": "Gale Guild"}
}
```

Older announcements may have `audience: "faculty"`; it can be kept but not newly chosen. Errors: 400, 404.

#### DELETE `announcements/{id}/` (`announcements.manage`)

204, no body. Errors: 404.

### Feedback

#### GET `feedback/` (`feedback.view`)

Filters: `status`, `association`. Search: subject, message, member. `ordering`: `submitted_at`, `updated_at`; default `-submitted_at`. 200:

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "category": "membership",
      "category_display": "Membership",
      "subject": "Lost membership card",
      "message": "How do I get a new card?",
      "status": "open",
      "status_display": "Open",
      "association": {"id": 1, "name": "Coders Club"},
      "member": {
        "id": 1,
        "full_name": "Alex Sample",
        "registration_number": "EX/2027/001",
        "email": "alex.sample@example.com"
      },
      "admin_response": "",
      "responded_by": null,
      "responded_at": null,
      "submitted_at": "2026-12-30T15:34:18.809128Z",
      "updated_at": "2026-12-30T15:34:18.809143Z"
    }
  ]
}
```

`association`, `member`, `responded_by` and `responded_at` can be `null`.

#### GET `feedback/{id}/` (`feedback.view`)

200, one object, identical to a list row. Errors: 404.

#### POST `feedback/{id}/respond/` (`feedback.respond`)

Send `status`, `admin_response`, or both. A blank `admin_response` clears the reply.

```json
{"status": "resolved", "admin_response": "Please collect a new card at the office."}
```

200:

```json
{
  "id": 1,
  "category": "membership",
  "category_display": "Membership",
  "subject": "Lost membership card",
  "message": "How do I get a new card?",
  "status": "resolved",
  "status_display": "Resolved",
  "association": {"id": 1, "name": "Coders Club"},
  "member": {
    "id": 1,
    "full_name": "Alex Sample",
    "registration_number": "EX/2027/001",
    "email": "alex.sample@example.com"
  },
  "admin_response": "Please collect a new card at the office.",
  "responded_by": {"id": 4, "full_name": "Casey Coder"},
  "responded_at": "2026-12-30T15:34:19.520273Z",
  "submitted_at": "2026-12-30T15:34:18.809128Z",
  "updated_at": "2026-12-30T15:34:19.521779Z"
}
```

Errors: 400, 404.

---

## 3. Shared conventions

**Pagination.** Every list returns `{count, next, previous, results}`. Use `page` and `page_size` (default 20, maximum 100; the payment picker defaults to 8). A page past the end is a 404, so go back a page after deleting the last row on it.

**Search and filters.** `search` matches every word, ignoring case. An unknown filter value returns an empty list, not an error. `association` takes an id.

**Sorting.** `ordering=field`, or `ordering=-field` for descending. Unsupported fields are ignored.

**Values.** Money is a string with two decimals, in UGX (`"20000.00"`). Datetimes are ISO 8601 in UTC (`2027-01-05T00:00:00Z`). Datetimes sent without a timezone are read as UTC, so convert `datetime-local` values with `toISOString()` first. Ids are integers.

**Choice values.** Most choice fields come with a `*_display` label.

| Field | Values |
|---|---|
| Application `status` | `pending_approval`, `approved_pending_payment`, `active`, `rejected`, `cancelled` |
| Membership `status` | `active`, `inactive`, `suspended` |
| Payment `status` | `recorded`, `reversed` |
| `payment_method` | `cash`, `momo`, `bank`, `other` |
| Charge `status` | `unpaid`, `partial`, `paid`, `cancelled` |
| Charge `purpose` | `membership_fee`, `subscription_fee`, `event`, `merch`, `donation`, `other` |
| `audience` | `all`, `association`, `faculty`, `guild` |
| Feedback `status` | `open`, `in_review`, `resolved`, `closed` |
| Feedback `category` | `general`, `membership`, `payment`, `event`, `technical`, `complaint`, `suggestion` |

**Errors.** All of these shapes work with the parsing described in section 8.2 of the UI documentation.

| Status | Meaning | Body |
|---|---|---|
| 400 | Invalid input | `{"amount_paid": ["Payment amount exceeds the outstanding balance of UGX 15000.00."]}`. General errors use `non_field_errors`, or `detail` for an unreadable body |
| 401 | Not signed in, or token expired | `{"detail": "Authentication credentials were not provided."}` |
| 403 | Permission missing | `{"detail": "Your account does not have permission to perform this action."}` |
| 404 | Not found, or outside the user's association | `{"detail": "..."}` |
| 409 | The record's state has changed | `{"detail": "Only pending applications can be approved.", "code": "invalid_application_transition"}` |
| 429 | Too many sign-in attempts | `{"detail": "..."}`, plus a `Retry-After` header in seconds |

---

## 4. Integration notes

**Order of calls**

1. `auth/login/`, store both tokens, then route using `user.permissions`. On reload, call `auth/me/`.
2. Load `associations/?page_size=100` for pickers only if the user has `associations.view`. Association admins get a 403 there.
3. Application to payment: approve it, find the person through `memberships/?search=`, then `POST payments/`. Once the fee is fully paid, the application and membership become active automatically.
4. Reload the list after any change. A 409 means someone else acted first, so reload then too.

**Things to handle**

- **Do not refresh on a 401 from `auth/login/`.** There it means wrong credentials, so show `detail`.
- **Disable the payment button while submitting.** There is no duplicate protection: a repeated partial payment without a reference code would be recorded twice.
- **A member with several charges** needs one payment per charge. The 400 message names the charge being paid.
- **Sign-in limits:** 5 attempts a minute per address and username, and 60 an hour per username. Successful sign-ins count too.
- **Forms:** send JSON, not form data.

**Open questions**

- Do the names, the list shape and parameters such as `when` match `types.ts`?
- Should the role badge show `superuser`? Should `closed` feedback and `cancelled` applications have their own tabs?
- An active member with no charge for the current subscription period shows `0.00` owed and cannot be paid for. Staff must first open the Charges page in the existing Django admin, which creates it. Whether this API should do so is undecided.

**Not built** (listed as future ideas in the UI documentation): reversing payments, fee and charge pages, editing associations, cabinets, suspending memberships, event registrations, scheduled announcements, bulk actions, exports, audit log, forgotten password, trend charts.

---

## 5. Verification status

| Check | Result |
|---|---|
| New admin API tests | 139 run: 138 passed, 1 skipped (it applies only without djoser) |
| Same tests without djoser | 139 run: 134 passed, 5 skipped (djoser-only) |
| Full backend suite | 341 run: 338 passed, 1 skipped, 2 errors that were there before this work |
| Django system check, migration check | No issues, no migration needed |
| Production settings, dummy values | Loads; all 20 admin routes resolve; no warnings from the admin API |

The 2 errors come from tests that import migrations deleted in the current working copy. Tests ran on SQLite. **Not tested:** MySQL, simultaneous payments, real email delivery, and the UI itself against this API.

**Before going live (backend)**

1. Close the older `/api/v2/campus_nexus/` endpoints, which let any signed-in user read and change most data.
2. Add a rate limit to the member sign-in, `/api/v1/auth/login/`. It has none, so it can be used to guess admin passwords.
3. Add the admin UI's address to `CORS_ALLOWED_ORIGINS`.
4. To use the djoser routes in production, add `djoser==2.3.5` to `requirements.txt` and `"djoser"` to `INSTALLED_APPS` in `core/settings/common.py`.
5. Use a cache shared by all server processes (`DJANGO_CACHE_BACKEND`, `DJANGO_CACHE_LOCATION`) so sign-in limits hold, and set `EMAIL_TIMEOUT` so a slow mail server cannot block payments.

No new environment variables or seed data are required. Each admin needs a staff account with a Dean, Guild or Association Admin record, created in the Django admin.
