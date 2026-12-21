# WareSoft / DevNexus REST API Specification

Base Prefix: `/api/v1` (plus root compatibility aliases under `/api/*` for Ari's DevNexus frontend).

## Authentication & Security Model
- **Bearer JWT:** Include `Authorization: Bearer <jwt>` (issued on `/api/v1/auth/register` and `/api/v1/auth/login`).
- **Session Cookie + CSRF:** Login sets `HttpOnly`, `SameSite=Lax` cookie `waresoft_session`. Non-testing session cookie mutations outside auth endpoints require same-origin headers and `X-CSRF-Token` fetched from `GET /api/v1/auth/csrf-token`.
- **Standard Response Envelopes:**
  - Success: `{"success": true, "data": {...}, "meta": {...}, "message": "..."}`
  - Error: `{"success": false, "message": "...", "error": {"code": "...", "message": "...", "details": {...}}}`
- **Pagination Query Params:** `?page=1&per_page=20` (max `100`).

---

## Endpoint Inventory

### Health & Authentication
| Method | Path | Auth / Permission | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Public | Application + DB (`mysql`/`sqlite`) liveness probe |
| `GET` | `/api/v1/auth/csrf-token` | Public | Issue session CSRF token |
| `POST` | `/api/v1/auth/register` | Public | Register account (`scrypt` hash + default/requested role + JWT) |
| `POST` | `/api/v1/auth/login` | Public | Authenticate credentials (`email`, `password`) -> JWT + session |
| `POST` | `/api/auth/login` | Public | Frontend compatibility login (`ALLOW_LEGACY_DEMO_LOGIN` or full password) |
| `POST` | `/api/v1/auth/logout`, `/api/auth/logout` | Session/Public | Clear session & log logout event |
| `GET` | `/api/v1/auth/me` | Authenticated | Return user profile + effective permission codes |
| `POST` | `/api/v1/auth/forgot-password` | Public | Trigger timed password reset token (`1h` TTL) |
| `POST` | `/api/v1/auth/reset-password` | Public | Complete password recovery with signed token |

### RBAC & Users
| Method | Path | Permission | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/roles` | `rbac:read` | List roles & bound permissions |
| `POST` | `/api/v1/roles` | `rbac:manage` | Create custom role |
| `GET` | `/api/v1/permissions` | `rbac:read` | List full permission catalog |
| `PUT` | `/api/v1/roles/<id>/permissions` | `rbac:manage` | Replace role permissions |
| `GET` | `/api/v1/users` | `users:read` | Search/filter user directory (`q`, `role`, `is_active`) |
| `POST` | `/api/v1/users` | `users:manage` | Admin-provision user with role list |
| `GET` | `/api/v1/users/<id>` | Self or `users:read` | Get user details |
| `PATCH` | `/api/v1/users/me` | Authenticated | Update own profile / password |
| `PATCH` | `/api/v1/users/<id>` | `users:manage` | Admin update user & active flags |
| `DELETE` | `/api/v1/users/<id>` | `users:manage` | Soft-deactivate user account |
| `POST` | `/api/v1/users/<id>/roles` | `users:manage` | Assign additional role to user |
| `DELETE` | `/api/v1/users/<id>/roles/<role>` | `users:manage` | Revoke role from user |

### Clients, Requirements & Uploads
| Method | Path | Permission | Purpose |
| :--- | :--- | :--- | :--- |
| `GET`, `POST` | `/api/v1/clients` | `clients:read` / `write` | Tenant-scoped client listing & onboarding |
| `GET`, `PATCH` | `/api/v1/clients/<id>` | `clients:read` / `write` | Retrieve / update client |
| `POST` | `/api/v1/clients/<id>/sign-msa` | `clients:write` | Sign MSA & activate onboarding client |
| `GET`, `POST` | `/api/v1/requirements` | `requirements:read` / `write` | List/filter (`q`, `status`, `priority`, `category`) & submit `RFP-XXXX` |
| `GET`, `PATCH`, `DELETE` | `/api/v1/requirements/<ident>` | `requirements:read` / `write` / `delete` | Manage requirement by ID or code |
| `GET`, `POST` | `/api/v1/requirements/<ident>/documents` | `documents:read` / `write` | List / magic-byte verified multipart file upload (`SHA-256`) |
| `GET` | `/api/v1/documents/<id>/download` | `documents:read` | Safe attachment download (`nosniff`) |
| `DELETE` | `/api/v1/documents/<id>` | `documents:delete` | Delete document record & stored blob |

### Commercial Quotations & Proposals
| Method | Path | Permission | Purpose |
| :--- | :--- | :--- | :--- |
| `GET`, `POST` | `/api/v1/quotations` | `quotations:read` / `write` | List / create `QT-XXXX` with server-side cents totals |
| `GET`, `PATCH` | `/api/v1/quotations/<ident>` | `quotations:read` / `write` | View / update quotation metadata & tax bps |
| `POST`, `DELETE` | `/api/v1/quotations/<ident>/items` | `quotations:write` | Add/remove line items & recalculate totals |
| `GET`, `POST` | `/api/v1/proposals` | `proposals:read` / `write` | List / create `PROP-XXXX` statement of work |
| `GET` | `/api/v1/proposals/<ident>` | `proposals:read` | View proposal & approval signatures |
| `POST` | `/api/v1/proposals/<ident>/approve` | `proposals:approve` | Sign approval, update quote/RFP, optional project kickoff (`PRJ-101+`) |
| `POST` | `/api/v1/proposals/<ident>/reject` | `proposals:approve` | Record formal rejection decision |

### Delivery (Projects, Milestones, Sprints, Tasks, Teams)
| Method | Path | Permission | Purpose |
| :--- | :--- | :--- | :--- |
| `GET`, `POST` | `/api/v1/projects` | `projects:read` / `manage` | Portfolio search/filter & create project |
| `GET`, `PATCH` | `/api/v1/projects/<ident>` | `projects:read` / `write` | Project detail & updates |
| `GET`, `POST`, `DELETE` | `/api/v1/projects/<ident>/members` | `projects:read` / `manage` | Project member allocation |
| `GET`, `POST` | `/api/v1/projects/<ident>/milestones` | `milestones:read` / `write` | Milestones with project progress % roll-up |
| `PATCH`, `DELETE`, `POST /complete` | `/api/v1/milestones/<id>` | `milestones:write` | Update, complete, or remove milestone |
| `GET`, `POST` | `/api/v1/projects/<ident>/sprints` | `sprints:read` / `write` | Sprint planning |
| `PATCH`, `POST /start`, `POST /complete` | `/api/v1/sprints/<id>` | `sprints:write` / `manage` | Single-active sprint enforcement & incomplete rollover |
| `GET`, `POST` | `/api/v1/tasks` | `tasks:read` / `write` | Task list & creation (`T-201+`) |
| `GET` | `/api/v1/tasks/kanban` | `tasks:read` | Grouped Kanban lanes (`backlog`, `in_progress`, `code_review`, `completed`) |
| `GET`, `PATCH`, `DELETE` | `/api/v1/tasks/<ident>` | `tasks:read` / `write` | Task detail, transition & deletion |
| `GET`, `POST`, `DELETE` | `/api/v1/tasks/<ident>/assignments` | `tasks:read` / `assign` | Assignee management + notification dispatch |
| `GET`, `POST` | `/api/v1/teams` | `teams:read` / `manage` | Squad directory & utilization metrics |
| `GET`, `PATCH`, `POST /members`, `DELETE /members/<uid>` | `/api/v1/teams/<id>` | `teams:read` / `manage` | Team metadata & weekly hour allocation |

### Engineering (GitHub, Repositories, QA)
| Method | Path | Permission | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/github/status` | `github:read` | Secret-redacted integration readiness |
| `POST` | `/api/v1/github/connect` | `github:manage` | Register project repository |
| `POST` | `/api/v1/github/webhook` | `X-Hub-Signature-256` | Signed HMAC ingestion for `ping`, `pull_request`, `push` |
| `GET`, `POST` | `/api/v1/repositories` | `repositories:read` / `write` | Repository listing & registration |
| `GET`, `POST /sync` | `/api/v1/repositories/<id>` | `repositories:read` / `write` | Repository metadata & sync summary |
| `GET`, `POST`, `PATCH` | `/api/v1/repositories/<id>/pull-requests`, `/api/v1/pull-requests/<id>` | `repositories:read` / `write` | PR lifecycle & task linking |
| `GET`, `POST` | `/api/v1/repositories/<id>/commits` | `repositories:read` / `write` | Commit history ingestion |
| `GET`, `POST`, `PATCH` | `/api/v1/qa/bugs` | `bugs:read` / `write` | Defect tracker (`BUG-501+`) |
| `GET`, `POST`, `POST /execute` | `/api/v1/qa/test-cases` | `test_cases:read` / `write` | QA suites (`TC-401+`) + auto-bug logging on failed runs |

### Operations, SLA, Billing, Notifications & Analytics
| Method | Path | Permission | Purpose |
| :--- | :--- | :--- | :--- |
| `GET`, `POST` | `/api/v1/releases` | `deployments:read` / `manage` | Semantic release tags (`vX.Y.Z`) |
| `GET`, `POST`, `PATCH`, `POST /rollback` | `/api/v1/deployments` | `deployments:read` / `trigger` / `manage` | Pipeline triggers (`dep-XXXX`), promotion, rollback |
| `GET`, `POST`, `PATCH` | `/api/v1/tickets` | `tickets:read` / `write` | Maintenance support tickets (`INC-3001+`) |
| `POST` | `/api/v1/tickets/<ident>/comments` | `tickets:write` (+`tickets:internal` if internal) | Public & internal triage notes |
| `GET`, `POST /evaluate` | `/api/v1/sla/metrics` | `sla:read` / `tickets:write` | SLA compliance % & breach sweep |
| `GET` | `/api/v1/tickets/<ident>/sla` | `sla:read` | Per-ticket live SLA state |
| `GET`, `POST`, `PATCH` | `/api/v1/invoices` | `invoices:read` / `write` | Invoices (`INV-2041+`) & server-side line totals |
| `GET`, `POST /invoices/<ident>/payments` | `/api/v1/payments` | `payments:read` / `write` | Idempotent `transaction_ref` payment reconciliation |
| `GET`, `POST /<id>/read`, `POST /read-all` | `/api/v1/notifications` | `notifications:read` | User notification inbox |
| `POST` | `/api/v1/notifications/dispatch` | `notifications:write` | Targeted alert & SMTP/sandbox email dispatch |
| `GET` | `/api/v1/analytics/overview` | `analytics:read` | Executive platform KPIs |
| `GET` | `/api/v1/analytics/velocity` | `analytics:read` | Sprint velocity series |
| `GET` | `/api/v1/analytics/finance` | `analytics:read` + `invoices:read` | Commercial & invoice collection report |
| `GET` | `/api/v1/audit-logs` | `audit:read` | Filterable immutable audit log stream |
