"""Pagination helper bounds and per-request transaction behaviour."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.pagination import MAX_LIMIT, clamp_pagination, paginate
from app.db.session import transaction_scope
from app.models import Project
from tests.factories import make_project, make_user, make_workspace


def _seed(db: Session, count: int = 5) -> list[Project]:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    projects = [
        make_project(db, workspace, owner, name=f"Project {index}")
        for index in range(count)
    ]
    db.commit()
    return projects


def test_clamp_pagination() -> None:
    assert clamp_pagination(10, 0) == (10, 0)
    assert clamp_pagination(0, -5) == (1, 0)
    assert clamp_pagination(10_000, 20) == (MAX_LIMIT, 20)


def test_paginate_reports_has_more_and_orders_stably(db: Session) -> None:
    _seed(db, 5)
    statement = select(Project).order_by(Project.name, Project.id)

    first = paginate(db, statement, limit=2, offset=0)
    second = paginate(db, statement, limit=2, offset=2)
    last = paginate(db, statement, limit=2, offset=4)

    assert [project.name for project in first.items] == ["Project 0", "Project 1"]
    assert first.has_more is True
    assert [project.name for project in second.items] == ["Project 2", "Project 3"]
    assert second.has_more is True
    assert [project.name for project in last.items] == ["Project 4"]
    assert last.has_more is False


def test_transaction_scope_commits(db: Session) -> None:
    owner = make_user(db)
    db.commit()

    with transaction_scope(db):
        owner.display_name = "Committed"

    assert db.get(type(owner), owner.id).display_name == "Committed"


def test_transaction_scope_rolls_back_all_related_writes(db: Session) -> None:
    owner = make_user(db)
    workspace = make_workspace(db, owner)
    db.commit()

    with pytest.raises(RuntimeError):
        with transaction_scope(db):
            make_project(db, workspace, owner, name="Half-written")
            owner.display_name = "Discarded"
            raise RuntimeError("operation failed")

    assert db.scalar(select(Project).where(Project.name == "Half-written")) is None
    assert db.get(type(owner), owner.id).display_name == "Owner"
