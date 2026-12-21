# WareSoft Role-Permission Matrix

The backend enforces role-based access control via `@require_permissions(...)` and `@require_roles(...)` (`backend/app/utils/decorators.py`) backed by `roles`, `permissions`, `role_permissions`, and `user_roles` seeded by `backend/app/services/rbac_service.py` (`flask seed-rbac`).

## Canonical Roles

| Role | Scope | Description |
| :--- | :--- | :--- |
| `admin` | Global | Super-administrator with unrestricted access across all 25 backend modules |
| `project_manager` | Internal | Delivery lead managing clients, requirements, proposals, projects, sprints, teams, and analytics |
| `developer` | Internal | Engineer executing sprint tasks, pull requests, bug fixes, and internal ticket notes |
| `qa_engineer` | Internal | QA owner authoring test suites, running executions, and triaging bugs |
| `devops` | Internal | Release & SRE engineer managing GitHub webhooks, releases, deployments, and rollbacks |
| `client` | Tenant-Scoped | External customer viewing own organization, requirements, proposals, projects, tickets, and invoices |
| `finance` | Internal | Financial controller managing quotations, invoices, payments, and financial reporting |

## Permission Summary by Module

| Resource | `admin` | `project_manager` | `developer` | `qa_engineer` | `devops` | `client` (Own Tenant) | `finance` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `rbac:read` | Yes | Yes | - | - | - | - | - |
| `rbac:manage` | Yes | - | - | - | - | - | - |
| `users:read` | Yes | Yes | Yes | Yes | Yes | Self | Yes |
| `users:manage` | Yes | - | - | - | - | - | - |
| `clients:read / write` | Yes / Yes | Yes / Yes | Yes / - | - | - | Yes / Yes | Yes / - |
| `requirements:read / write / delete` | Y / Y / Y | Y / Y / Y | Y / - / - | Y / - / - | - | Y / Y / - | - |
| `documents:read / write / delete` | Y / Y / Y | Y / Y / Y | Y / Y / - | Y / - / - | - | Y / Y / - | - |
| `quotations:read / write / approve` | Y / Y / Y | Y / Y / Y | - | - | - | Y / - / - | Y / Y / Y |
| `proposals:read / write / approve` | Y / Y / Y | Y / Y / Y | - | - | - | Y / - / Y | Y / - / - |
| `projects:read / write / manage` | Y / Y / Y | Y / Y / Y | Y / - / - | Y / - / - | Y / - / - | Y / - / - | Y / - / - |
| `milestones:read / write` | Y / Y | Y / Y | Y / - | Y / - | Y / - | Y / - | Y / - |
| `sprints:read / write / manage` | Y / Y / Y | Y / Y / Y | Y / - / - | Y / - / - | Y / - / - | - | - |
| `tasks:read / write / assign` | Y / Y / Y | Y / Y / Y | Y / Y / - | Y / Y / - | Y / Y / - | - | - |
| `teams:read / manage` | Y / Y | Y / Y | Y / - | Y / - | Y / - | - | - |
| `github:read / manage` | Y / Y | Y / - | Y / - | - | Y / Y | - | - |
| `repositories:read / write` | Y / Y | Y / - | Y / Y | Y / - | Y / Y | - | - |
| `bugs:read / write` | Y / Y | Y / Y | Y / Y | Y / Y | Y / - | - | - |
| `test_cases:read / write` | Y / Y | Y / - | Y / - | Y / Y | - | - | - |
| `deployments:read / trigger / manage` | Y / Y / Y | Y / Y / - | Y / - / - | Y / - / - | Y / Y / Y | Y / - / - | - |
| `tickets:read / write / internal` | Y / Y / Y | Y / Y / Y | Y / Y / Y | Y / Y / Y | Y / Y / Y | Y / Y / - | - |
| `sla:read` | Yes | Yes | Yes | Yes | Yes | Yes | - |
| `invoices:read / write` | Y / Y | Y / - | - | - | - | Y / - | Y / Y |
| `payments:read / write` | Y / Y | Y / - | - | - | - | Y / - | Y / Y |
| `notifications:read / write` | Y / Y | Y / Y | Y / - | Y / - | Y / - | Y / - | Y / - |
| `analytics:read` | Yes | Yes | Yes | Yes | Yes | - | Yes |
| `audit:read` | Yes | Yes | - | - | - | - | - |
