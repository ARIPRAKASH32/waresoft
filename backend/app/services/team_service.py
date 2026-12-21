"""Engineering team squad management and weekly capacity computation services."""

from sqlalchemy import or_

from backend.app.extensions import db
from backend.app.models.auth import User
from backend.app.models.delivery import Team, TeamMember
from backend.app.utils.security import record_audit_log
from backend.app.utils.validation import ValidationError, clean_str, paginate_query


def serialize_team(team: Team) -> dict:
    """Serialize team metadata alongside weekly capacity utilization and member details."""
    allocated_hours = sum(m.weekly_hours for m in team.members)
    capacity = max(1, int(team.capacity_hours_week or 1))
    member_list = []
    for member in team.members:
        entry = member.to_dict()
        user = db.session.get(User, member.user_id)
        if user is not None:
            entry["full_name"] = user.full_name
            entry["email"] = user.email
            entry["avatar_initials"] = user.avatar_initials
        member_list.append(entry)

    payload = team.to_dict()
    payload["members"] = member_list
    payload["member_count"] = len(member_list)
    payload["allocated_hours_week"] = allocated_hours
    payload["utilization_pct"] = round((allocated_hours / capacity) * 100, 1)
    return payload


def list_teams(*, search: str = "", page: int = 1, per_page: int = 20) -> tuple[list[dict], dict]:
    query = Team.query
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(or_(Team.name.ilike(pattern), Team.specialization.ilike(pattern)))
    query = query.order_by(Team.id.asc())
    return paginate_query(query, page, per_page, serialize_team)


def get_team_or_404(team_id: int) -> Team:
    team = db.session.get(Team, team_id)
    if team is None:
        raise ValidationError("Team not found", status=404)
    return team


def create_team(data: dict, actor: User) -> Team:
    name = clean_str(data.get("name"), 120)
    if not name:
        raise ValidationError("Team name is required", status=422)
    if Team.query.filter(Team.name.ilike(name)).first() is not None:
        raise ValidationError(f"Team '{name}' already exists", status=409)

    lead_id = data.get("lead_id")
    if lead_id is not None:
        if db.session.get(User, int(lead_id)) is None:
            raise ValidationError("Referenced lead_id does not exist", status=404)
        lead_id = int(lead_id)

    capacity = int(data.get("capacity_hours_week", 160))
    if capacity <= 0 or capacity > 5000:
        raise ValidationError("capacity_hours_week must be between 1 and 5000", status=422)

    team = Team(
        name=name,
        specialization=clean_str(data.get("specialization"), 120) or "Full-Stack Engineering",
        lead_id=lead_id,
        capacity_hours_week=capacity,
    )
    db.session.add(team)
    db.session.flush()
    record_audit_log("team.created", "team", team.id, actor_id=actor.id, details={"name": name})
    db.session.commit()
    return team


def update_team(team_id: int, data: dict, actor: User) -> Team:
    team = get_team_or_404(team_id)
    if "name" in data:
        name = clean_str(data.get("name"), 120)
        if not name:
            raise ValidationError("name cannot be blank", status=422)
        conflict = Team.query.filter(Team.name.ilike(name), Team.id != team.id).first()
        if conflict is not None:
            raise ValidationError(f"Team '{name}' already exists", status=409)
        team.name = name
    if "specialization" in data:
        team.specialization = clean_str(data.get("specialization"), 120) or team.specialization
    if "lead_id" in data:
        if data["lead_id"] is None:
            team.lead_id = None
        else:
            if db.session.get(User, int(data["lead_id"])) is None:
                raise ValidationError("Referenced lead_id does not exist", status=404)
            team.lead_id = int(data["lead_id"])
    if "capacity_hours_week" in data:
        cap = int(data["capacity_hours_week"])
        if cap <= 0 or cap > 5000:
            raise ValidationError("capacity_hours_week must be between 1 and 5000", status=422)
        team.capacity_hours_week = cap

    record_audit_log("team.updated", "team", team.id, actor_id=actor.id)
    db.session.commit()
    return team


def add_team_member(team_id: int, data: dict, actor: User) -> TeamMember:
    team = get_team_or_404(team_id)
    user_id = int(data["user_id"])
    user = User.query.filter_by(id=user_id, is_active=True).first()
    if user is None:
        raise ValidationError("Active user not found", status=404)

    existing = TeamMember.query.filter_by(team_id=team.id, user_id=user.id).first()
    if existing is not None:
        raise ValidationError("User is already a member of this team", status=409)

    weekly_hours = int(data.get("weekly_hours", 40))
    if weekly_hours < 1 or weekly_hours > 80:
        raise ValidationError("weekly_hours must be between 1 and 80", status=422)

    member = TeamMember(
        team_id=team.id,
        user_id=user.id,
        role_in_team=clean_str(data.get("role_in_team"), 80) or "Engineer",
        weekly_hours=weekly_hours,
    )
    db.session.add(member)
    db.session.flush()
    record_audit_log(
        "team.member_added",
        "team",
        team.id,
        actor_id=actor.id,
        details={"member_user_id": user.id, "weekly_hours": weekly_hours},
    )
    db.session.commit()
    return member


def remove_team_member(team_id: int, user_id: int, actor: User) -> None:
    team = get_team_or_404(team_id)
    member = TeamMember.query.filter_by(team_id=team.id, user_id=user_id).first()
    if member is None:
        raise ValidationError("Team membership record not found", status=404)
    db.session.delete(member)
    record_audit_log(
        "team.member_removed",
        "team",
        team.id,
        actor_id=actor.id,
        details={"member_user_id": user_id},
    )
    db.session.commit()
