"""Release versioning, CI/CD deployment trigger, and rollback management services."""

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.base import utcnow
from backend.app.models.delivery import Project
from backend.app.models.operations import Deployment, ReleaseVersion
from backend.app.services.project_service import resolve_project_or_404
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str, normalize_enum, paginate_query

RELEASE_STATUSES = {"draft", "ready", "released", "deprecated"}
DEPLOY_ENVS = {"local", "staging", "production"}
DEPLOY_STATUSES = {"building", "healthy", "failed", "rolled_back"}


def _next_deploy_code() -> str:
    last = Deployment.query.order_by(Deployment.id.desc()).first()
    num = 8801 if last is None else 8801 + last.id
    candidate = f"dep-{num}"
    while Deployment.query.filter_by(deploy_code=candidate).first() is not None:
        num += 1
        candidate = f"dep-{num}"
    return candidate


def resolve_deployment_or_404(ident: int | str) -> Deployment:
    raw = str(ident).strip()
    dep = (
        db.session.get(Deployment, int(raw))
        if raw.isdigit()
        else Deployment.query.filter(Deployment.deploy_code.ilike(raw)).first()
    )
    if dep is None:
        raise ValidationError("Deployment record not found", status=404)
    return dep


def list_releases(*, project_id: int | None = None, status: str = "", page: int = 1, per_page: int = 20):
    query = ReleaseVersion.query
    if project_id is not None:
        query = query.filter(ReleaseVersion.project_id == project_id)
    if status:
        query = query.filter(ReleaseVersion.status == status.strip().lower())
    query = query.order_by(ReleaseVersion.id.desc())
    return paginate_query(query, page, per_page, lambda r: r.to_dict())


def create_release(data: dict, actor: User) -> ReleaseVersion:
    project_id = data.get("project_id")
    if project_id is None:
        raise ValidationError("project_id is required", status=422)
    proj = resolve_project_or_404(int(project_id), actor=None)

    version_tag = clean_str(data.get("version_tag"), 64)
    commit_sha = clean_str(data.get("commit_sha"), 64)
    if not version_tag or not commit_sha:
        raise ValidationError("version_tag and commit_sha are required", status=422)
    if ReleaseVersion.query.filter(ReleaseVersion.version_tag.ilike(version_tag)).first() is not None:
        raise ValidationError(f"Release tag '{version_tag}' already exists", status=409)

    rel = ReleaseVersion(
        project_id=proj.id,
        version_tag=version_tag,
        commit_sha=commit_sha,
        changelog=str(data.get("changelog") or "").strip(),
        created_by=actor.id,
        status=normalize_enum(data.get("status"), RELEASE_STATUSES, "status", default="ready"),
    )
    db.session.add(rel)
    db.session.flush()
    record_audit_log("release.created", "release_version", rel.id, actor_id=actor.id, details={"version_tag": version_tag})
    db.session.commit()
    return rel


def list_deployments(
    *,
    project_id: int | None = None,
    environment: str = "",
    status: str = "",
    page: int = 1,
    per_page: int = 20,
):
    query = Deployment.query
    if project_id is not None:
        query = query.filter(Deployment.project_id == project_id)
    if environment:
        query = query.filter(Deployment.environment == environment.strip().lower())
    if status:
        query = query.filter(Deployment.status == status.strip().lower())
    query = query.order_by(Deployment.id.desc())
    return paginate_query(query, page, per_page, lambda d: d.to_dict())


def trigger_deployment(data: dict, actor: User) -> Deployment:
    project_id = data.get("project_id")
    if project_id is None:
        raise ValidationError("project_id is required", status=422)
    proj = resolve_project_or_404(int(project_id), actor=None)

    environment = normalize_enum(data.get("environment"), DEPLOY_ENVS, "environment", default="staging")
    release_id = data.get("release_id")
    commit_sha = clean_str(data.get("commit_sha"), 64)
    if release_id is not None:
        rel = db.session.get(ReleaseVersion, int(release_id))
        if rel is None or rel.project_id != proj.id:
            raise ValidationError("release_id does not belong to target project", status=422)
        release_id = rel.id
        commit_sha = commit_sha or rel.commit_sha

    commit_sha = commit_sha or "9b10618"
    deploy = Deployment(
        deploy_code=_next_deploy_code(),
        project_id=proj.id,
        release_id=release_id,
        triggered_by=actor.id,
        environment=environment,
        commit_sha=commit_sha,
        status="building",
        health_check_url=clean_str(data.get("health_check_url"), 255) or None,
    )
    db.session.add(deploy)
    db.session.flush()
    record_audit_log(
        "deployment.triggered",
        "deployment",
        deploy.id,
        actor_id=actor.id,
        details={"deploy_code": deploy.deploy_code, "environment": environment, "commit_sha": commit_sha},
    )
    db.session.commit()
    return deploy


def update_deployment(ident: int | str, data: dict, actor: User, *, force_rollback: bool = False) -> Deployment:
    deploy = resolve_deployment_or_404(ident)
    if force_rollback:
        deploy.status = "rolled_back"
        deploy.finished_at = utcnow()
    else:
        if "status" in data:
            deploy.status = normalize_enum(data.get("status"), DEPLOY_STATUSES, "status", default=deploy.status)
            if deploy.status in {"healthy", "failed", "rolled_back"} and deploy.finished_at is None:
                deploy.finished_at = utcnow()
        if "health_check_url" in data:
            deploy.health_check_url = clean_str(data.get("health_check_url"), 255) or None

    if deploy.status == "healthy" and deploy.release_id:
        rel = db.session.get(ReleaseVersion, deploy.release_id)
        if rel is not None and deploy.environment == "production":
            rel.status = "released"

    record_audit_log(
        "deployment.rolled_back" if deploy.status == "rolled_back" else "deployment.updated",
        "deployment",
        deploy.id,
        actor_id=actor.id,
        details={"deploy_code": deploy.deploy_code, "status": deploy.status},
    )
    db.session.commit()
    return deploy
