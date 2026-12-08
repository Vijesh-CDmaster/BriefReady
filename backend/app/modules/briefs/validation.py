"""Brief quality validation (C6).

The validator answers one question honestly: *how much of this brief is actually
supported by the project's evidence?* It never upgrades a suggestion to a fact
and it never reports a brief as complete while required information is missing.

The report is a JSON-serialisable dict persisted on the brief, so the same
structure drives the API response, the approval review and the frontend warning
panel.
"""

from __future__ import annotations

from typing import Any, Iterable

from app.models.analysis import Requirement
from app.models.scope import ScopeFinding
from app.modules.briefs.intelligence import (
    ASSUMPTION,
    CLIENT_STATEMENT,
    FACTUAL_SECTIONS,
    REQUIRED_SECTIONS,
    SUGGESTION,
    VERIFIED_FACT,
)

#: Score penalties, applied to a 100-point base.
PENALTY_MISSING_REQUIRED_SECTION = 12
PENALTY_UNRESOLVED_CONFLICT = 10
PENALTY_UNRESOLVED_AMBIGUITY = 3
PENALTY_UNSUPPORTED_STATEMENT = 4
PENALTY_MISSING_EVIDENCE = 3
PENALTY_DUPLICATE_GROUP = 2

CONFIRMED_STATUSES = {"confirmed", "approved"}


def _check(
    key: str,
    label: str,
    *,
    status: str,
    detail: str,
    severity: str = "medium",
    count: int = 0,
    items: Iterable[Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": key,
        "key": key,
        "label": label,
        "status": status,
        "severity": severity,
        "detail": detail,
        "count": count,
        "items": list(items or []),
    }


def _section_items(sections: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    for section in sections:
        if section.get("key") == key:
            return [item for item in section.get("items") or [] if isinstance(item, dict)]
    return []


def _all_items(sections: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    for section in sections:
        key = str(section.get("key") or "")
        for item in section.get("items") or []:
            if isinstance(item, dict):
                out.append((key, item))
    return out


def requirement_coverage(
    sections: list[dict[str, Any]], requirements: list[Requirement]
) -> dict[str, Any]:
    """Which confirmed requirements made it into the brief's sections."""
    included: set[str] = set()
    for key, item in _all_items(sections):
        if key == "evidence_references":
            continue
        requirement_id = item.get("requirement_id")
        if requirement_id:
            included.add(str(requirement_id))
    confirmed = [r for r in requirements if r.status in CONFIRMED_STATUSES]
    covered = [r for r in confirmed if str(r.id) in included]
    total = len(confirmed)
    percent = 100 if total == 0 else int(round(100 * len(covered) / total))
    missing = [r.statement for r in confirmed if str(r.id) not in included]
    return {
        "confirmed_total": total,
        "covered": len(covered),
        "percent": percent,
        "uncovered": missing,
    }


def validate_brief(
    *,
    sections: list[dict[str, Any]],
    requirements: list[Requirement],
    findings: list[ScopeFinding],
    duplicate_groups: list[dict[str, Any]] | None = None,
    generated_with_embeddings: bool | None = None,
) -> dict[str, Any]:
    """Evaluate coverage, support and completeness of one brief."""
    duplicate_groups = duplicate_groups or []
    checks: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    # 1. Missing sections.
    missing_sections = [
        {
            "key": key,
            "title": next(
                (str(s.get("title")) for s in sections if s.get("key") == key), key
            ),
        }
        for key in REQUIRED_SECTIONS
        if not _section_items(sections, key)
    ]
    checks.append(
        _check(
            "missing_sections",
            "Required sections",
            status="fail" if missing_sections else "pass",
            severity="high",
            count=len(missing_sections),
            detail=(
                "Missing required sections: "
                + ", ".join(section["title"] for section in missing_sections)
                if missing_sections
                else "Every required section has content."
            ),
            items=missing_sections,
        )
    )

    # 2. Requirement coverage.
    coverage = requirement_coverage(sections, requirements)
    if coverage["confirmed_total"] == 0:
        coverage_status = "warning"
    elif coverage["percent"] >= 100:
        coverage_status = "pass"
    else:
        coverage_status = "warning"
    checks.append(
        _check(
            "requirement_coverage",
            "Requirement coverage",
            status=coverage_status,
            severity="medium",
            count=coverage["confirmed_total"] - coverage["covered"],
            detail=(
                f"{coverage['covered']} of {coverage['confirmed_total']} confirmed "
                f"requirements appear in the brief ({coverage['percent']}%)."
                if coverage["confirmed_total"]
                else "No requirement has been confirmed yet, so scope cannot be stated as agreed."
            ),
            items=coverage["uncovered"],
        )
    )

    # 3. Unresolved ambiguities.
    open_ambiguities = [
        finding
        for finding in findings
        if finding.status == "open" and finding.kind == "ambiguity"
    ]
    checks.append(
        _check(
            "unresolved_ambiguities",
            "Unresolved ambiguities",
            status="warning" if open_ambiguities else "pass",
            severity="medium",
            count=len(open_ambiguities),
            detail=(
                f"{len(open_ambiguities)} ambiguity finding(s) are still open."
                if open_ambiguities
                else "No ambiguity finding is open."
            ),
            items=[{"id": str(f.id), "title": f.title, "detail": f.detail} for f in open_ambiguities],
        )
    )

    # 4. Unresolved conflicts.
    open_conflicts = [
        finding
        for finding in findings
        if finding.status == "open" and finding.kind == "conflict"
    ]
    checks.append(
        _check(
            "unresolved_conflicts",
            "Unresolved conflicts",
            status="fail" if open_conflicts else "pass",
            severity="high",
            count=len(open_conflicts),
            detail=(
                f"{len(open_conflicts)} conflict(s) are unresolved; the brief does not "
                "decide between them."
                if open_conflicts
                else "No conflict finding is open."
            ),
            items=[{"id": str(f.id), "title": f.title, "detail": f.detail} for f in open_conflicts],
        )
    )

    # 5. Unsupported statements in factual sections.
    unsupported: list[dict[str, Any]] = []
    for key, item in _all_items(sections):
        if key not in FACTUAL_SECTIONS:
            continue
        if item.get("provenance") == VERIFIED_FACT:
            continue
        unsupported.append(
            {
                "section": key,
                "text": item.get("text"),
                "provenance": item.get("provenance"),
            }
        )
    checks.append(
        _check(
            "unsupported_statements",
            "Unsupported statements",
            status="warning" if unsupported else "pass",
            severity="high",
            count=len(unsupported),
            detail=(
                f"{len(unsupported)} statement(s) in factual sections are suggestions, "
                "assumptions or unverified client statements rather than verified facts."
                if unsupported
                else "Every factual statement is backed by verified evidence."
            ),
            items=unsupported[:50],
        )
    )

    # 6. Missing evidence on factual statements.
    missing_evidence: list[dict[str, Any]] = []
    for key, item in _all_items(sections):
        if key not in FACTUAL_SECTIONS:
            continue
        if item.get("provenance") in (SUGGESTION, ASSUMPTION):
            # Already reported as unsupported; evidence is not expected.
            continue
        if not item.get("evidence"):
            missing_evidence.append(
                {"section": key, "text": item.get("text"), "provenance": item.get("provenance")}
            )
    checks.append(
        _check(
            "missing_evidence",
            "Missing evidence",
            status="warning" if missing_evidence else "pass",
            severity="high",
            count=len(missing_evidence),
            detail=(
                f"{len(missing_evidence)} factual statement(s) carry no source evidence."
                if missing_evidence
                else "Every factual statement carries a source reference."
            ),
            items=missing_evidence[:50],
        )
    )

    # 7. Duplicate content.
    checks.append(
        _check(
            "duplicate_content",
            "Duplicate requirements",
            status="warning" if duplicate_groups else "pass",
            severity="low",
            count=len(duplicate_groups),
            detail=(
                f"{len(duplicate_groups)} group(s) of duplicate or overlapping "
                "requirements were found."
                if duplicate_groups
                else "No duplicate requirement was detected."
            ),
            items=duplicate_groups,
        )
    )

    # 8. Acceptance criteria.
    criteria = _section_items(sections, "acceptance_criteria")
    suggested_criteria = [
        item for item in criteria if item.get("provenance") == SUGGESTION
    ]
    if not criteria:
        ac_status = "fail"
        ac_detail = "No acceptance criteria could be derived; the definition of done is missing."
        ac_severity = "high"
    elif suggested_criteria:
        ac_status = "warning"
        ac_detail = (
            f"{len(suggested_criteria)} acceptance criteria are suggestions derived from "
            "confirmed requirements and require review."
        )
        ac_severity = "medium"
    else:
        ac_status = "pass"
        ac_detail = "Acceptance criteria are confirmed requirements."
        ac_severity = "medium"
    checks.append(
        _check(
            "acceptance_criteria",
            "Acceptance criteria",
            status=ac_status,
            severity=ac_severity,
            count=len(suggested_criteria),
            detail=ac_detail,
            items=[
                {"text": item.get("text"), "requires_review": item.get("requires_review")}
                for item in criteria
            ][:50],
        )
    )

    # 9. Assumptions surfaced.
    assumptions = _section_items(sections, "assumptions")
    unacknowledged_assumptions = [
        item for item in assumptions if item.get("provenance") == ASSUMPTION
    ]
    checks.append(
        _check(
            "assumptions",
            "Assumptions",
            status="warning" if unacknowledged_assumptions else "pass",
            severity="medium",
            count=len(unacknowledged_assumptions),
            detail=(
                f"{len(unacknowledged_assumptions)} assumption(s) are stated and must be "
                "confirmed with the client before they become commitments."
                if unacknowledged_assumptions
                else "No assumption is presented in the brief."
            ),
            items=[{"text": item.get("text")} for item in unacknowledged_assumptions][:50],
        )
    )

    # Score.
    score = 100
    score -= PENALTY_MISSING_REQUIRED_SECTION * len(missing_sections)
    score -= PENALTY_UNRESOLVED_CONFLICT * len(open_conflicts)
    score -= PENALTY_UNRESOLVED_AMBIGUITY * len(open_ambiguities)
    score -= PENALTY_UNSUPPORTED_STATEMENT * min(len(unsupported), 5)
    score -= PENALTY_MISSING_EVIDENCE * min(len(missing_evidence), 5)
    score -= PENALTY_DUPLICATE_GROUP * min(len(duplicate_groups), 3)
    if criteria and suggested_criteria:
        score -= 3
    score = max(0, min(100, score))

    warnings = [check for check in checks if check["status"] != "pass"]
    if missing_sections or open_conflicts:
        status = "incomplete"
    elif warnings:
        status = "needs_review"
    else:
        status = "ready_for_review"

    return {
        "completeness_score": score,
        "status": status,
        "complete": status == "ready_for_review",
        "summary": _summary(status, score, warnings),
        "coverage": coverage,
        "checks": checks,
        "warnings": [
            {
                "id": check["id"],
                "severity": check["severity"],
                "label": check["label"],
                "detail": check["detail"],
                "count": check["count"],
            }
            for check in warnings
        ],
        "duplicates": duplicate_groups,
        "generated_with_embeddings": bool(generated_with_embeddings),
    }


def _summary(status: str, score: int, warnings: list[dict[str, Any]]) -> str:
    if status == "incomplete":
        return (
            f"This brief is incomplete (completeness {score}/100). Required information "
            f"is missing and {len(warnings)} area(s) need attention before it can be sent."
        )
    if status == "needs_review":
        return (
            f"This brief is not yet confirmed complete (completeness {score}/100). "
            f"{len(warnings)} area(s) require review; review the warnings before approval."
        )
    return f"This brief covers the available evidence (completeness {score}/100)."


def merge_acknowledgements(
    previous: dict[str, Any] | None, new_report: dict[str, Any]
) -> dict[str, Any]:
    """Carry human acknowledgements forward across re-validation."""
    if not previous:
        new_report["acknowledgements"] = []
        return new_report
    acknowledged = previous.get("acknowledgements") or []
    still_valid: list[dict[str, Any]] = []
    active_ids = {warning["id"] for warning in new_report.get("warnings", [])}
    for entry in acknowledged:
        if isinstance(entry, dict) and entry.get("warning_id") in active_ids:
            still_valid.append(entry)
    new_report["acknowledgements"] = still_valid
    return new_report


def acknowledge_warning(
    report: dict[str, Any], *, warning_id: str, reason: str, user_id: str | None
) -> dict[str, Any]:
    """Record a human acknowledgement of one active warning."""
    active_ids = {warning["id"] for warning in report.get("warnings", [])}
    if warning_id not in active_ids:
        raise ValueError("That warning is not active on this brief.")
    if len(reason.strip()) < 3:
        raise ValueError("An acknowledgement requires a reason of at least 3 characters.")
    from datetime import datetime, timezone

    entries = [entry for entry in report.get("acknowledgements") or [] if isinstance(entry, dict)]
    if any(entry.get("warning_id") == warning_id for entry in entries):
        raise ValueError("That warning has already been acknowledged.")
    entries.append(
        {
            "warning_id": warning_id,
            "reason": reason.strip(),
            "acknowledged_by": user_id,
            "acknowledged_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    report["acknowledgements"] = entries
    report["unacknowledged_warning_ids"] = [
        warning["id"]
        for warning in report.get("warnings", [])
        if warning["id"] not in {entry["warning_id"] for entry in entries}
    ]
    return report


__all__ = [
    "acknowledge_warning",
    "merge_acknowledgements",
    "requirement_coverage",
    "validate_brief",
]
