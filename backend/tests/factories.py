"""Small persisted-object helpers shared by database tests."""

from __future__ import annotations

import hashlib

from sqlalchemy.orm import Session

from app.models import (
    ClientRequest,
    MembershipRole,
    Project,
    ProjectStatus,
    ProjectType,
    SourceType,
    User,
    Workspace,
    WorkspaceMember,
    mode_for_type,
)


def make_user(db: Session, email: str = "owner@example.com", name: str = "Owner") -> User:
    user = User(email=email, display_name=name, password_hash=None)
    db.add(user)
    db.flush()
    return user


def make_workspace(
    db: Session, owner: User, name: str = "Acme", slug: str = "acme"
) -> Workspace:
    workspace = Workspace(name=name, slug=slug, created_by_id=owner.id)
    db.add(workspace)
    db.flush()
    return workspace


def add_member(
    db: Session,
    workspace: Workspace,
    user: User,
    role: MembershipRole = MembershipRole.MEMBER,
) -> WorkspaceMember:
    role_value = role.value if isinstance(role, MembershipRole) else role
    member = WorkspaceMember(
        workspace_id=workspace.id, user_id=user.id, role=role_value
    )
    db.add(member)
    db.flush()
    return member


def make_project(
    db: Session,
    workspace: Workspace,
    creator: User,
    name: str = "Website refresh",
    status: ProjectStatus = ProjectStatus.DRAFT,
    project_type: ProjectType = ProjectType.GENERAL,
) -> Project:
    status_value = status.value if isinstance(status, ProjectStatus) else status
    type_value = (
        project_type.value if isinstance(project_type, ProjectType) else project_type
    )
    project = Project(
        workspace_id=workspace.id,
        name=name,
        status=status_value,
        project_type=type_value,
        project_mode=mode_for_type(type_value).value,
        created_by_id=creator.id,
    )
    db.add(project)
    db.flush()
    return project


def make_client_request(
    db: Session,
    workspace: Workspace,
    creator: User,
    project: Project | None = None,
    content: str = "We need a new marketing site by March.",
) -> ClientRequest:
    digest = hashlib.sha256(content.encode()).hexdigest()
    request = ClientRequest(
        workspace_id=workspace.id,
        project_id=project.id if project else None,
        created_by_id=creator.id,
        raw_content=content,
        content_sha256=digest,
        source=SourceType.ORIGINAL_REQUEST.value,
    )
    db.add(request)
    db.flush()
    return request
