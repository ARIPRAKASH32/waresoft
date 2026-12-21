"""Deployment artifact verification and API documentation consistency tests."""

import os

from backend.app.config import REPO_ROOT


def test_docker_and_documentation_artifacts_exist():
    dockerfile = os.path.join(REPO_ROOT, "backend", "Dockerfile")
    compose = os.path.join(REPO_ROOT, "backend", "docker-compose.yml")
    api_doc = os.path.join(REPO_ROOT, "docs", "API_SPECIFICATION.md")
    rbac_doc = os.path.join(REPO_ROOT, "docs", "ROLE_PERMISSION_MATRIX.md")
    er_doc = os.path.join(REPO_ROOT, "docs", "ER_DIAGRAM_AND_SCHEMA.md")

    for path in (dockerfile, compose, api_doc, rbac_doc, er_doc):
        assert os.path.isfile(path), f"Missing deliverable artifact: {path}"

    with open(dockerfile, encoding="utf-8") as fh:
        df_text = fh.read()
        assert "USER waresoft" in df_text
        assert "gunicorn" in df_text
        assert "HEALTHCHECK" in df_text

    with open(compose, encoding="utf-8") as fh:
        comp_text = fh.read()
        assert "mysql:8.0" in comp_text
        assert "db upgrade" in comp_text
        assert "seed-rbac" in comp_text


def test_core_v1_blueprints_registered_in_url_map(app):
    rules = {rule.rule for rule in app.url_map.iter_rules()}
    expected_routes = [
        "/api/v1/health",
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/csrf-token",
        "/api/v1/roles",
        "/api/v1/users",
        "/api/v1/clients",
        "/api/v1/requirements",
        "/api/v1/quotations",
        "/api/v1/proposals",
        "/api/v1/projects",
        "/api/v1/tasks",
        "/api/v1/tasks/kanban",
        "/api/v1/teams",
        "/api/v1/github/webhook",
        "/api/v1/repositories",
        "/api/v1/qa/bugs",
        "/api/v1/qa/test-cases",
        "/api/v1/releases",
        "/api/v1/deployments",
        "/api/v1/tickets",
        "/api/v1/sla/metrics",
        "/api/v1/invoices",
        "/api/v1/payments",
        "/api/v1/notifications",
        "/api/v1/analytics/overview",
        "/api/v1/audit-logs",
    ]
    for route in expected_routes:
        assert route in rules, f"Expected API route {route} missing from app.url_map"
