# WareSoft (DevNexus)

**Software Delivery Operating System** — Unified Enterprise Services & Lifecycle Management Platform

WareSoft consolidates 25 backend delivery modules and 8 frontend workspaces (`app.py` + `backend/`) using Flask, SQLAlchemy, Flask-Migrate, MySQL 8.0 (primary), and isolated SQLite (local dev & Pytest).

## 8 Unified Frontend Workspaces
1. **Public Showcase (`/`)** — Hero with Three.js topology fabric, hairline stat strip, interactive 4-phase lifecycle switcher, and architecture brief form.
2. **Identity Portal (`/auth`)** — Unified Sign In, Organization Registration, and Password Recovery.
3. **Command & Analytics Center (`/admin`)** — Executive overview, Clients & RBAC directory, and Sprint Velocity analytics.
4. **Client & Commercial (`/client`)** — Active sprint summary, Requirements ledger, RFP submission, Quotations & digital sign-off, and MSA compliance.
5. **Projects & Delivery Studio (`/projects`)** — Projects Directory, Sprint Kanban board, Milestones & Escrow, Task Backlog, and Team Bandwidth.
6. **Engineering & QA Cockpit (`/developer`)** — Sprint tasks, GitHub PR & commit tracker, Defect tracker, and Test suite coverage.
7. **Cloud Ops, SLA & Billing hub (`/operations`)** — CI/CD deployment console, Release history, SLA support tickets, and Invoices/payments.
8. **Account & Alerts (`/account`)** — User preferences, 2FA security, and real-time notification stream.

*(All legacy deep links route cleanly to their corresponding workspace tab via `active_tab`.)*

## Backend Architecture & Documentation
- [ER Diagram & Database Schema (33 Tables)](docs/ER_DIAGRAM_AND_SCHEMA.md)
- [REST API Specification (`/api/v1/*`)](docs/API_SPECIFICATION.md)
- [Role-Permission Matrix (7 Roles)](docs/ROLE_PERMISSION_MATRIX.md)

## Running Locally & Database Migrations
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

# Configure environment without committing .env
cp backend/.env.example backend/.env

# Apply Alembic/Flask-Migrate schema & seed RBAC roles/permissions
flask --app backend/run.py db upgrade
flask --app backend/run.py seed-rbac

# Start unified web + API server
python app.py
```

## Docker Production Deployment (App + MySQL 8.0)
```bash
docker compose -f backend/docker-compose.yml up --build
```

## Verifying Test Suites
```bash
# Backend automated test suite covering all 25 backend modules
.venv/bin/pytest backend/tests -c backend/pytest.ini -v

# Frontend workspace & API compatibility tests
.venv/bin/python -m unittest frontend/tests/test_routes.py -v
```
