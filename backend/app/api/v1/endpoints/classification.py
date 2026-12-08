"""Project type classification endpoint (Phase 0: rules only).

This endpoint is read-only. It authorises the caller against the project's
workspace, runs the existing deterministic detector, and returns the proposal.
It performs no writes, creates no records, and never touches ``client_requests``
evidence or any audit trail.

It is deliberately separate from ``app.api.v1.endpoints.analysis``: that router
runs and persists requirement analysis, while this one only classifies text.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.ai import CLASSIFIER_UNAVAILABLE_REASON, ML_CLASSIFIER_AVAILABLE
from app.ai.classifier import classify_with_rules
from app.api.v1.deps import CurrentUser, DbSession, require_project_permission
from app.modules.workspaces.permissions import Permission
from app.schemas.classification import AnalyzeRequest, ClassificationResponse

router = APIRouter(tags=["classification"])


@router.post(
    "/projects/{project_id}/classification",
    response_model=ClassificationResponse,
    summary="Propose a project type (rules only, ML classifier unavailable)",
)
def classify_project(
    project_id: uuid.UUID,
    payload: AnalyzeRequest,
    db: DbSession,
    user: CurrentUser,
) -> ClassificationResponse:
    """Return a rules-only type proposal for the project.

    ``PROJECT_READ`` scopes the call to the caller's own workspace membership;
    a project the user cannot see returns the same 404 as a missing project.
    """
    # The project is loaded for authorisation only. Phase 0 performs no
    # writes: no rows are created, updated or soft-deleted by this route.
    require_project_permission(db, project_id, user, Permission.PROJECT_READ)

    result = classify_with_rules(payload.text)

    return ClassificationResponse(
        ml_available=ML_CLASSIFIER_AVAILABLE,
        classifier_unavailable_reason=(
            None if ML_CLASSIFIER_AVAILABLE else CLASSIFIER_UNAVAILABLE_REASON
        ),
        result=result,
        requires_approval=True,
    )


__all__ = ["router"]
