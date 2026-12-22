"""Idempotent environment seeding for WareSot software delivery & SaaS platform."""

from datetime import date, timedelta

from backend.app.extensions import db
from backend.app.models.auth import Role, User, UserRole
from backend.app.models.base import utcnow
from backend.app.models.clients import Client, ClientRequirement
from backend.app.models.commercial import Proposal, ProposalApproval, Quotation, QuotationItem
from backend.app.models.delivery import (
    Milestone,
    Project,
    ProjectMember,
    Sprint,
    Task,
    TaskAssignment,
    Team,
    TeamMember,
)
from backend.app.models.engineering import Bug, Commit, PullRequest, Repository, TestCase
from backend.app.models.finance_alerts import Invoice, InvoiceItem, Notification, Payment
from backend.app.models.operations import Deployment, ReleaseVersion, SupportTicket
from backend.app.services.rbac_service import seed_rbac
from backend.app.utils.security import hash_password

DEFAULT_USERS = [
    ("ariprakash32@gmail.com", "Ari Prakash", "WareSot", "Frontend Lead", "AP", ["admin", "developer"]),
    ("datcha@waresot.dev", "Dhatchanamoorthi A", "WareSot", "Backend Lead", "DA", ["admin", "developer"]),
    ("pm@waresot.dev", "Project Manager", "WareSot", "Delivery Manager", "PM", ["project_manager"]),
    ("qa@waresot.dev", "QA Lead", "WareSot", "QA Engineer", "QA", ["qa_engineer"]),
    ("devops@waresot.dev", "DevOps Engineer", "WareSot", "SRE Lead", "DO", ["devops"]),
    ("finance@waresot.dev", "Finance Controller", "WareSot", "Finance Lead", "FC", ["finance"]),
    ("client@waresot.dev", "Elena Rostova", "FinTech Global Inc.", "VP Engineering", "ER", ["client"]),
]


def _ensure_user(
    email: str,
    full_name: str,
    org: str,
    job_title: str,
    initials: str,
    roles: list[str],
    password: str = "password123",
) -> User:
    user = User.query.filter_by(email=email.lower()).first()
    if user is None:
        user = User(
            email=email.lower(),
            password_hash=hash_password(password),
            full_name=full_name,
            organization_name=org,
            job_title=job_title,
            avatar_initials=initials,
            is_active=True,
        )
        db.session.add(user)
        db.session.flush()
    existing_roles = set(user.role_names)
    for role_name in roles:
        if role_name not in existing_roles:
            role = Role.query.filter_by(name=role_name).first()
            if role:
                db.session.add(UserRole(user_id=user.id, role_id=role.id, assigned_by=user.id))
    return user


def seed_environment() -> None:
    """Populate realistic software delivery data idempotently when empty."""
    seed_rbac(commit=True)

    users: dict[str, User] = {}
    for email, name, org, title, initials, role_list in DEFAULT_USERS:
        users[email] = _ensure_user(email, name, org, title, initials, role_list)
    db.session.flush()

    if Client.query.count() > 0 or Project.query.count() > 0:
        db.session.commit()
        return

    now = utcnow()
    today = date.today()
    ari = users["ariprakash32@gmail.com"]
    datcha = users["datcha@waresot.dev"]
    pm = users["pm@waresot.dev"]
    qa = users["qa@waresot.dev"]
    devops = users["devops@waresot.dev"]
    finance = users["finance@waresot.dev"]
    client_user = users["client@waresot.dev"]

    # 1. Clients
    fintech_client = Client(
        user_id=client_user.id,
        company_name="FinTech Global Inc.",
        industry="FinTech Software",
        tax_ein="US-EIN-884920194",
        billing_email="ap@fintechglobal.com",
        tier="enterprise",
        msa_signed_at=now - timedelta(days=30),
        status="active",
    )
    nexus_client = Client(
        company_name="Nexus Cloud Inc.",
        industry="Enterprise SaaS",
        tax_ein="US-EIN-661209841",
        billing_email="billing@nexuscloud.io",
        tier="growth",
        msa_signed_at=now - timedelta(days=20),
        status="active",
    )
    aegis_client = Client(
        company_name="Aegis Health Systems",
        industry="Healthcare Software",
        tax_ein="US-EIN-390218477",
        billing_email="finance@aegishealth.io",
        tier="enterprise",
        msa_signed_at=now - timedelta(days=12),
        status="active",
    )
    db.session.add_all([fintech_client, nexus_client, aegis_client])
    db.session.flush()

    # 2. Client Requirements (Software-only RFPs)
    req_fintech = ClientRequirement(
        code="RFP-1041",
        client_id=fintech_client.id,
        submitted_by=client_user.id,
        title="Cloud Native Payment Gateway Core",
        category="api_platform",
        priority="high",
        budget_band="$25k - $50k",
        overview="Build a multi-psp orchestration router with idempotent REST webhooks and settlement ledgers.",
        status="quoted",
    )
    req_saas = ClientRequirement(
        code="RFP-1040",
        client_id=nexus_client.id,
        submitted_by=pm.id,
        title="Multi-Tenant SaaS Analytics Suite",
        category="saas",
        priority="critical",
        budget_band="$50k - $100k",
        overview="Build enterprise B2B SaaS tenant isolation, subscription usage metering, and reporting dashboards.",
        status="approved",
    )
    req_health = ClientRequirement(
        code="RFP-1042",
        client_id=aegis_client.id,
        submitted_by=pm.id,
        title="HIPAA Telehealth Patient Web Portal",
        category="web_app",
        priority="high",
        budget_band="$25k - $50k",
        overview="Develop encrypted clinical consultation portal with appointment scheduling and RBAC audit trails.",
        status="approved",
    )
    db.session.add_all([req_fintech, req_saas, req_health])
    db.session.flush()

    # 3. Quotations & Proposals
    qt_pending = Quotation(
        quote_number="QT-1041",
        requirement_id=req_fintech.id,
        client_id=fintech_client.id,
        created_by=finance.id,
        currency="USD",
        subtotal_cents=4500000,
        tax_cents=0,
        total_cents=4500000,
        valid_until=today + timedelta(days=30),
        status="sent",
    )
    qt_approved = Quotation(
        quote_number="QT-1040",
        requirement_id=req_saas.id,
        client_id=nexus_client.id,
        created_by=finance.id,
        currency="USD",
        subtotal_cents=7800000,
        tax_cents=0,
        total_cents=7800000,
        valid_until=today + timedelta(days=15),
        status="approved",
    )
    db.session.add_all([qt_pending, qt_approved])
    db.session.flush()

    db.session.add_all(
        [
            QuotationItem(
                quotation_id=qt_pending.id,
                phase_name="Phase 1: API Schema & Ledger",
                sprint_estimate="Sprint 1",
                description="Core REST contracts, double-entry SQL models, and OpenAPI schema.",
                quantity=1,
                unit_price_cents=1000000,
                line_total_cents=1000000,
            ),
            QuotationItem(
                quotation_id=qt_pending.id,
                phase_name="Phase 2: Payment Connectors & Webhooks",
                sprint_estimate="Sprint 2-3",
                description="Idempotent PSP routing, webhook signature verification, and retries.",
                quantity=1,
                unit_price_cents=2200000,
                line_total_cents=2200000,
            ),
            QuotationItem(
                quotation_id=qt_pending.id,
                phase_name="Phase 3: Automated QA & Cloud Release",
                sprint_estimate="Sprint 4",
                description="Pytest E2E harness, OWASP hardening, and production deployment.",
                quantity=1,
                unit_price_cents=1300000,
                line_total_cents=1300000,
            ),
            QuotationItem(
                quotation_id=qt_approved.id,
                phase_name="Full SaaS Platform Architecture & UI",
                sprint_estimate="Sprint 1-5",
                description="Multi-tenant RBAC workspace, usage metering engine, and analytics UI.",
                quantity=1,
                unit_price_cents=7800000,
                line_total_cents=7800000,
            ),
        ]
    )

    prop_pending = Proposal(
        proposal_code="PROP-1041",
        quotation_id=qt_pending.id,
        created_by=pm.id,
        title="FinTech Settlement Gateway Expansion",
        scope_summary="Dedicated API routing microservice with zero-downtime blue/green cloud rollout.",
        terms_text="Milestone-backed software delivery with 99.98% production SLA.",
        status="pending_approval",
    )
    prop_approved = Proposal(
        proposal_code="PROP-1040",
        quotation_id=qt_approved.id,
        created_by=pm.id,
        title="Nexus Multi-Tenant SaaS Ledger Build",
        scope_summary="End-to-end SaaS subscription management and analytics platform.",
        terms_text="Milestone-backed software engineering agreement.",
        status="approved",
    )
    db.session.add_all([prop_pending, prop_approved])
    db.session.flush()

    db.session.add(
        ProposalApproval(
            proposal_id=prop_approved.id,
            approver_id=pm.id,
            decision="approved",
            signature_text="/s/ Delivery Manager",
            comments="Approved and transitioned to active engineering sprints.",
        )
    )

    # 4. Delivery Team
    core_team = Team(
        name="Core Platform Squad",
        specialization="Cloud APIs & Full-Stack SaaS",
        lead_id=datcha.id,
        capacity_hours_week=160,
    )
    db.session.add(core_team)
    db.session.flush()

    db.session.add_all(
        [
            TeamMember(team_id=core_team.id, user_id=ari.id, role_in_team="Frontend Lead", weekly_hours=40),
            TeamMember(team_id=core_team.id, user_id=datcha.id, role_in_team="Backend Architect", weekly_hours=40),
            TeamMember(team_id=core_team.id, user_id=qa.id, role_in_team="QA Automation Lead", weekly_hours=40),
            TeamMember(team_id=core_team.id, user_id=devops.id, role_in_team="Cloud SRE", weekly_hours=40),
        ]
    )

    # 5. Pure Software Projects
    p1 = Project(
        code="NX-101",
        name="Payment Router Core",
        client_id=fintech_client.id,
        proposal_id=prop_pending.id,
        lead_id=datcha.id,
        team_id=core_team.id,
        domain="fintech",
        tech_stack="Python + Flask + Redis",
        description="High-throughput payment orchestration software with automated settlement and idempotent webhooks.",
        budget_cents=4500000,
        progress_pct=78,
        status="active",
        start_date=today - timedelta(days=42),
        target_end_date=today + timedelta(days=18),
    )
    p2 = Project(
        code="NX-104",
        name="Multi-Tenant SaaS Ledger",
        client_id=nexus_client.id,
        proposal_id=prop_approved.id,
        lead_id=ari.id,
        team_id=core_team.id,
        domain="saas",
        tech_stack="Python + React + Postgres",
        description="Enterprise B2B subscription billing software, RBAC workspaces, and real-time web analytics.",
        budget_cents=7800000,
        progress_pct=90,
        status="active",
        start_date=today - timedelta(days=56),
        target_end_date=today + timedelta(days=10),
    )
    p3 = Project(
        code="NX-109",
        name="HIPAA Telehealth Portal",
        client_id=aegis_client.id,
        lead_id=pm.id,
        team_id=core_team.id,
        domain="healthcare",
        tech_stack="Python + FastAPI + Cloud KMS",
        description="Patient consultation web platform, encrypted clinical records vault, and clinician scheduling.",
        budget_cents=3200000,
        progress_pct=45,
        status="active",
        start_date=today - timedelta(days=21),
        target_end_date=today + timedelta(days=39),
    )
    db.session.add_all([p1, p2, p3])
    db.session.flush()

    for proj in (p1, p2, p3):
        db.session.add_all(
            [
                ProjectMember(project_id=proj.id, user_id=ari.id, project_role="Frontend Lead", allocation_pct=90),
                ProjectMember(project_id=proj.id, user_id=datcha.id, project_role="Backend Architect", allocation_pct=95),
                ProjectMember(project_id=proj.id, user_id=qa.id, project_role="QA Lead", allocation_pct=80),
                ProjectMember(project_id=proj.id, user_id=pm.id, project_role="Project Manager", allocation_pct=50),
            ]
        )

    # 6. Milestones
    m1 = Milestone(
        project_id=p1.id,
        title="Milestone 1: Architecture Blueprint & SQL Schema",
        description="Database tables, Flask migrations, and OpenAPI schema verification.",
        due_date=today - timedelta(days=14),
        amount_cents=1000000,
        progress_pct=100,
        status="completed",
    )
    m2 = Milestone(
        project_id=p1.id,
        title="Milestone 2: Webhook Engine & Bank Connectors",
        description="Idempotent payment settlement engine and cryptographic signature checks.",
        due_date=today + timedelta(days=7),
        amount_cents=2200000,
        progress_pct=78,
        status="in_progress",
    )
    m3 = Milestone(
        project_id=p2.id,
        title="Milestone 1: Multi-Tenant Auth & Billing Core",
        description="Tenant isolation, JWT/CSRF guardrails, and usage-based invoicing.",
        due_date=today + timedelta(days=5),
        amount_cents=4800000,
        progress_pct=90,
        status="in_progress",
    )
    m4 = Milestone(
        project_id=p3.id,
        title="Milestone 1: HIPAA Encryption & Audit Core",
        description="Encrypted clinical storage adapters and immutable access audit trails.",
        due_date=today + timedelta(days=20),
        amount_cents=1600000,
        progress_pct=45,
        status="in_progress",
    )
    db.session.add_all([m1, m2, m3, m4])
    db.session.flush()

    # 7. Sprints (provides real analytics velocity data)
    sp1 = Sprint(
        project_id=p1.id,
        name="Sprint 1",
        goal="Database models, auth factories & RBAC baseline",
        start_date=today - timedelta(days=42),
        end_date=today - timedelta(days=29),
        committed_points=32,
        completed_points=30,
        status="completed",
    )
    sp2 = Sprint(
        project_id=p1.id,
        name="Sprint 2",
        goal="Commercial quotations, RFP intake & approvals",
        start_date=today - timedelta(days=28),
        end_date=today - timedelta(days=15),
        committed_points=36,
        completed_points=34,
        status="completed",
    )
    sp3 = Sprint(
        project_id=p1.id,
        name="Sprint 3",
        goal="PSP connectors & settlement reconciliation",
        start_date=today - timedelta(days=14),
        end_date=today - timedelta(days=1),
        committed_points=40,
        completed_points=38,
        status="completed",
    )
    sp4 = Sprint(
        project_id=p1.id,
        name="Sprint 4",
        goal="Webhook retry backoff, GitHub sync & QA gate",
        start_date=today,
        end_date=today + timedelta(days=13),
        committed_points=26,
        completed_points=8,
        status="active",
    )
    sp5 = Sprint(
        project_id=p2.id,
        name="Sprint 5",
        goal="Subscription metering & analytics APIs",
        start_date=today,
        end_date=today + timedelta(days=13),
        committed_points=24,
        completed_points=21,
        status="active",
    )
    db.session.add_all([sp1, sp2, sp3, sp4, sp5])
    db.session.flush()

    # 8. Real Engineering Tasks across Kanban columns
    tasks_seed = [
        ("T-204", p1.id, sp4.id, m2.id, "Webhook Retry Exponential Backoff", "high", 5, "backlog", 0, ari.id),
        ("T-209", p1.id, sp4.id, m2.id, "Optimize SSR Cache & Security Headers", "medium", 3, "backlog", 1, devops.id),
        ("T-198", p1.id, sp4.id, m2.id, "Implement Idempotent Stripe Settlement Webhook", "critical", 8, "in_progress", 0, datcha.id),
        ("T-201", p1.id, sp4.id, m2.id, "Live Workspace RBAC & Session Guards", "high", 5, "in_progress", 1, ari.id),
        ("T-195", p1.id, sp4.id, m2.id, "CSRF Token Enforcement Middleware", "high", 5, "code_review", 0, datcha.id),
        ("T-185", p1.id, sp3.id, m1.id, "33-Table SQL Schema & Alembic Migration", "medium", 8, "completed", 0, datcha.id),
        ("T-211", p2.id, sp5.id, m3.id, "Multi-Tenant SaaS Usage Metering Worker", "critical", 8, "in_progress", 0, datcha.id),
        ("T-212", p2.id, sp5.id, m3.id, "Executive Velocity & Finance Reporting Charts", "high", 5, "completed", 0, ari.id),
        ("T-215", p3.id, None, m4.id, "HIPAA Patient Consent & Audit Trail API", "high", 8, "backlog", 0, datcha.id),
    ]
    created_tasks = {}
    for code, pid, sid, mid, title, prio, pts, status, pos, assignee_uid in tasks_seed:
        t = Task(
            code=code,
            project_id=pid,
            sprint_id=sid,
            milestone_id=mid,
            reporter_id=pm.id,
            title=title,
            description=f"{title} — tracked inside WareSot sprint delivery pipeline.",
            priority=prio,
            story_points=pts,
            status=status,
            position=pos,
        )
        db.session.add(t)
        db.session.flush()
        db.session.add(TaskAssignment(task_id=t.id, user_id=assignee_uid, assigned_by=pm.id))
        created_tasks[code] = t

    # 9. GitHub Repositories, Pull Requests & Commits
    repo = Repository(
        project_id=p1.id,
        provider="github",
        owner_repo="ARIPRAKASH32/waresot",
        default_branch="main",
        sync_status="active",
        last_synced_at=now - timedelta(minutes=12),
    )
    db.session.add(repo)
    db.session.flush()

    pr1 = PullRequest(
        repository_id=repo.id,
        task_id=created_tasks["T-195"].id,
        pr_number=72,
        title="Enforce CSRF tokens & session-synced UI auth across workspaces",
        branch_name="feat/real-auth-and-workspaces",
        author_handle="ARIPRAKASH32",
        additions=420,
        deletions=145,
        status="open",
    )
    pr2 = PullRequest(
        repository_id=repo.id,
        task_id=created_tasks["T-185"].id,
        pr_number=71,
        title="Add 25-module backend services, migrations, and pytest suite",
        branch_name="feat/backend-ops",
        author_handle="dhatcha2006-arch",
        additions=1280,
        deletions=40,
        status="merged",
        merged_at=now - timedelta(days=1),
    )
    db.session.add_all([pr1, pr2])
    db.session.flush()

    db.session.add_all(
        [
            Commit(
                repository_id=repo.id,
                pull_request_id=pr1.id,
                sha="9b10618f4a21c8e3d900a1b2c3d4e5f678901234",
                author_name="Ari Prakash",
                message="Wire live workspace SSR queries and scrypt session auth",
                committed_at=now - timedelta(minutes=25),
            ),
            Commit(
                repository_id=repo.id,
                pull_request_id=pr2.id,
                sha="70bfb85c3199e71a2b4c5d6e7f890123456789ab",
                author_name="Dhatchanamoorthi A",
                message="Finalize 33-table schema, Docker packaging, and 39 pytest cases",
                committed_at=now - timedelta(days=1),
            ),
        ]
    )

    # 10. QA Test Cases & Bugs
    tc1 = TestCase(
        case_code="TC-101",
        project_id=p1.id,
        author_id=qa.id,
        suite_name="Payment Webhook & Settlement Suite",
        title="Payment Webhook Idempotency & Signature Check",
        preconditions="Active FinTech project NX-101 with webhook secret configured",
        steps="Send signed duplicate webhook event -> Verify single settlement entry",
        expected_result="Second delivery returns 200 idempotent without duplicate ledger debit",
        execution_status="passed",
        last_run_at=now - timedelta(hours=2),
    )
    tc2 = TestCase(
        case_code="TC-102",
        project_id=p1.id,
        author_id=qa.id,
        suite_name="Security & RBAC Suite",
        title="CSRF Token, Cross-Origin & Role Permission Matrix",
        preconditions="Authenticated cookie session",
        steps="Submit PATCH without X-CSRF-Token -> Expect 403; retry with token -> Expect 200",
        expected_result="100% of restricted endpoints reject unauthorized mutations",
        execution_status="passed",
        last_run_at=now - timedelta(hours=1),
    )
    tc3 = TestCase(
        case_code="TC-103",
        project_id=p2.id,
        author_id=qa.id,
        suite_name="SaaS Multi-Tenancy Suite",
        title="Cross-Tenant Project & Requirement Isolation",
        preconditions="Two distinct client organizations",
        steps="Client A requests Client B RFP/Project ID",
        expected_result="Server returns HTTP 403 Forbidden",
        execution_status="pending",
    )
    db.session.add_all([tc1, tc2, tc3])
    db.session.flush()

    bug1 = Bug(
        bug_code="BUG-409",
        project_id=p1.id,
        test_case_id=tc1.id,
        linked_task_id=created_tasks["T-198"].id,
        reporter_id=qa.id,
        assignee_id=datcha.id,
        title="Concurrent webhook retry race on duplicate Stripe settlement event",
        severity="critical",
        environment="staging",
        steps_to_reproduce="Dispatch two concurrent POST webhook requests within 10ms.",
        status="open",
    )
    bug2 = Bug(
        bug_code="BUG-406",
        project_id=p2.id,
        reporter_id=qa.id,
        assignee_id=ari.id,
        title="Analytics CSV export UTC offset formatting in client portal",
        severity="high",
        environment="staging",
        steps_to_reproduce="Export monthly usage CSV while browser timezone is IST.",
        status="resolved",
    )
    db.session.add_all([bug1, bug2])

    # 11. Releases & Deployments
    rel242 = ReleaseVersion(
        project_id=p1.id,
        version_tag="v2.4.2",
        commit_sha="70bfb85",
        changelog="Full 25-module backend services, real-time RBAC workspaces, and pure software portfolio.",
        created_by=devops.id,
        status="released",
    )
    rel241 = ReleaseVersion(
        project_id=p2.id,
        version_tag="v2.4.1",
        commit_sha="9b10618",
        changelog="Multi-tenant usage metering APIs and automated escrow milestone settlement.",
        created_by=devops.id,
        status="ready",
    )
    db.session.add_all([rel242, rel241])
    db.session.flush()

    dep1 = Deployment(
        deploy_code="DEP-8840",
        project_id=p1.id,
        release_id=rel242.id,
        triggered_by=devops.id,
        environment="production",
        commit_sha="70bfb85",
        status="healthy",
        health_check_url="http://127.0.0.1:5050/api/v1/health",
        started_at=now - timedelta(hours=3),
        finished_at=now - timedelta(hours=3) + timedelta(minutes=2),
    )
    dep2 = Deployment(
        deploy_code="DEP-8839",
        project_id=p2.id,
        release_id=rel241.id,
        triggered_by=devops.id,
        environment="staging",
        commit_sha="9b10618",
        status="healthy",
        health_check_url="http://127.0.0.1:5050/api/v1/health",
        started_at=now - timedelta(hours=6),
        finished_at=now - timedelta(hours=6) + timedelta(minutes=2),
    )
    db.session.add_all([dep1, dep2])

    # 12. Support Tickets
    tkt1 = SupportTicket(
        ticket_code="INC-3041",
        project_id=p1.id,
        client_id=fintech_client.id,
        requester_id=client_user.id,
        assignee_id=datcha.id,
        subject="FinTech Global • Webhook Timeout on APAC Settlement API",
        description="Upstream bank callback exceeded 5s timeout window during settlement batch.",
        priority="P1",
        sla_target_hours=4,
        sla_due_at=now + timedelta(hours=2),
        first_responded_at=now - timedelta(minutes=30),
        sla_breached=False,
        status="in_progress",
    )
    tkt2 = SupportTicket(
        ticket_code="INC-3038",
        project_id=p2.id,
        client_id=nexus_client.id,
        requester_id=pm.id,
        assignee_id=ari.id,
        subject="Nexus Cloud • OAuth2 Token Refresh Race Condition",
        description="Concurrent API calls refresh the JWT token twice in parallel tabs.",
        priority="P2",
        sla_target_hours=8,
        sla_due_at=now + timedelta(hours=6),
        first_responded_at=now - timedelta(hours=1),
        sla_breached=False,
        status="triaged",
    )
    db.session.add_all([tkt1, tkt2])

    # 13. Invoices & Payments
    inv_due = Invoice(
        invoice_number="INV-2048",
        project_id=p1.id,
        client_id=fintech_client.id,
        milestone_id=m2.id,
        issue_date=today - timedelta(days=5),
        due_date=today + timedelta(days=10),
        subtotal_cents=2200000,
        tax_cents=0,
        total_cents=2200000,
        status="issued",
    )
    inv_paid = Invoice(
        invoice_number="INV-2041",
        project_id=p1.id,
        client_id=fintech_client.id,
        milestone_id=m1.id,
        issue_date=today - timedelta(days=20),
        due_date=today - timedelta(days=5),
        subtotal_cents=1000000,
        tax_cents=0,
        total_cents=1000000,
        status="paid",
    )
    db.session.add_all([inv_due, inv_paid])
    db.session.flush()

    db.session.add_all(
        [
            InvoiceItem(
                invoice_id=inv_due.id,
                description="FinTech Global • Milestone 2 Webhook Core",
                quantity=1,
                unit_price_cents=2200000,
                line_total_cents=2200000,
            ),
            InvoiceItem(
                invoice_id=inv_paid.id,
                description="FinTech Global • Milestone 1 Architecture Blueprint",
                quantity=1,
                unit_price_cents=1000000,
                line_total_cents=1000000,
            ),
            Payment(
                payment_ref="PAY-9001",
                invoice_id=inv_paid.id,
                recorded_by=finance.id,
                amount_cents=1000000,
                method="ach",
                transaction_ref="TXN-ACH-204100",
                status="succeeded",
                paid_at=now - timedelta(days=6),
            ),
        ]
    )

    # 14. Notifications for signed-in users
    for target_user in (ari, datcha, pm, qa, devops, finance, client_user):
        db.session.add_all(
            [
                Notification(
                    user_id=target_user.id,
                    category="release",
                    title="Production release v2.4.2 deployed cleanly",
                    message="Release v2.4.2 (DEP-8840) passed health probes across all core endpoints.",
                    link_url="/operations?tab=deployments",
                    is_read=False,
                ),
                Notification(
                    user_id=target_user.id,
                    category="sprint",
                    title="Sprint 4 active on NX-101 Payment Router Core",
                    message="4 tasks scheduled across backlog, active dev, and code review.",
                    link_url="/projects?tab=kanban",
                    is_read=False,
                ),
            ]
        )

    db.session.commit()
