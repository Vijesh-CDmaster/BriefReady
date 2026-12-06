"""Centralized requirement review transition rules.

AI classification, evidence verification and human review decisions are kept
distinct: this module only validates human review actions. It never performs
an AI classification and never turns an unverified suggestion into a
commitment.
"""

from __future__ import annotations

from app.core.errors import AppError, ErrorCode
from app.models.analysis import Requirement
from app.models.enums import RequirementStatus

REVIEW_ACTIONS: frozenset[str] = frozenset(
    {
        "approve",
        "reject",
        "mark_unclear",
        "mark_conflicting",
        "mark_missing",
        "accept_assumption",
        "reject_assumption",
        "reconsider_assumption",
    }
)

_ACTION_TO_STATUS: dict[str, str] = {
    "approve": RequirementStatus.APPROVED.value,
    "reject": RequirementStatus.REJECTED.value,
    "mark_unclear": RequirementStatus.UNCLEAR.value,
    "mark_conflicting": RequirementStatus.CONFLICTING.value,
    "mark_missing": RequirementStatus.MISSING.value,
    "accept_assumption": RequirementStatus.ASSUMPTION.value,
    "reject_assumption": RequirementStatus.REJECTED.value,
    "reconsider_assumption": RequirementStatus.ASSUMPTION.value,
}


def validate_review_transition(
    requirement: Requirement, action: str, *, has_verified_evidence: bool
) -> str:
    """Return the new status for ``action`` or raise a meaningful AppError."""
    if action not in REVIEW_ACTIONS:
        raise AppError(ErrorCode.INVALID_INPUT, "Unknown review action.", 422)

    current = requirement.status
    new_status = _ACTION_TO_STATUS[action]

    if action == "approve":
        if current == RequirementStatus.CONFLICTING.value:
            raise AppError(
                ErrorCode.INVALID_INPUT,
                "A conflicting requirement cannot be approved until the conflict is resolved.",
                409,
            )
        if not has_verified_evidence:
            raise AppError(
                ErrorCode.UNVERIFIED_REQUIREMENT,
                "Verified evidence is required to approve a requirement.",
                409,
            )
        if current == RequirementStatus.APPROVED.value:
            raise AppError(
                ErrorCode.INVALID_INPUT, "Requirement is already approved.", 409
            )

    if action == "reject_assumption":
        if current != RequirementStatus.ASSUMPTION.value:
            raise AppError(
                ErrorCode.INVALID_INPUT,
                "Only an assumption can be rejected as an assumption.",
                409,
            )

    if action == "accept_assumption":
        if current == RequirementStatus.ASSUMPTION.value:
            raise AppError(
                ErrorCode.INVALID_INPUT, "Requirement is already an assumption.", 409
            )

    if action == "reconsider_assumption":
        if current != RequirementStatus.REJECTED.value:
            raise AppError(
                ErrorCode.INVALID_INPUT,
                "Only a rejected assumption can be reconsidered.",
                409,
            )

    if new_status == current:
        raise AppError(
            ErrorCode.INVALID_INPUT,
            "This review action does not change the requirement status.",
            409,
        )

    return new_status