"""Scope-intelligence tests: deterministic detection, no invented facts."""

from __future__ import annotations

from app.modules.analysis.scope import (
    build_report,
    detect_ambiguities,
    detect_conflicts,
    detect_gaps,
    schema_key,
)

TEXT = "Build a modern website quickly. Delivery by 12/03/2026 or 20/03/2026."


def test_ambiguities_quote_the_source_verbatim() -> None:
    findings = detect_ambiguities(TEXT)

    assert findings, "vague wording must be flagged"
    for finding in findings:
        assert finding.quote in TEXT
        assert finding.char_start is not None and finding.char_end is not None
        assert TEXT[finding.char_start : finding.char_end] == finding.quote


def test_deadline_words_are_blockers() -> None:
    by_phrase = {item.phrase: item for item in detect_ambiguities(TEXT)}

    assert "quickly" in by_phrase
    assert by_phrase["quickly"].priority == "blocker"
    assert by_phrase["quickly"].decision_required == "deadline"
    assert by_phrase["modern"].priority == "medium"


def test_ambiguity_suggestions_ask_rather_than_invent() -> None:
    for finding in detect_ambiguities(TEXT):
        assert finding.suggestion.strip().endswith("?")
        assert "modern style" not in finding.suggestion.lower()


def test_gaps_use_the_project_schema() -> None:
    gaps = {item.key for item in detect_gaps("We need a website.", "website", [])}

    assert {"pages", "content_ownership", "hosting", "integrations", "acceptance"} <= gaps
    assert schema_key("Website") == "website"
    assert schema_key("AI / ML / Chatbot") == "ai_ml"


def test_gap_disappears_when_the_text_covers_it() -> None:
    covered = "We need a website with five pages and content_ownership agreed."

    gaps = {item.key for item in detect_gaps(covered, "website", [])}
    assert "pages" not in gaps
    assert "content_ownership" not in gaps


def test_missing_deadline_and_budget_are_always_reported() -> None:
    gaps = {item.key for item in detect_gaps("Make a logo.", "brand", [])}

    assert "deadline" in gaps
    assert "budget" in gaps
    for gap in detect_gaps("Make a logo.", "brand", []):
        assert gap.why_it_matters.strip()


def test_mode_schemas_include_actionable_questions() -> None:
    project_types = (
        "website",
        "landing_page",
        "mobile_app",
        "saas",
        "ecommerce",
        "api",
        "automation",
        "book",
        "brand",
        "ai_ml",
        "general",
    )
    for project_type in project_types:
        gaps = detect_gaps("A new project.", project_type, [])
        assert gaps
        assert all(gap.why_it_matters.strip() for gap in gaps)
        assert all(gap.question and gap.question.endswith("?") for gap in gaps)

    book_gaps = {gap.key for gap in detect_gaps("A new project.", "book", [])}
    assert {"readers", "reader_outcome", "genre", "research", "distribution"} <= book_gaps

    brand_gaps = {gap.key for gap in detect_gaps("A new project.", "brand", [])}
    assert {"brand_personality", "logo_type", "colour_palette", "typography", "usage"} <= brand_gaps

    ai_gaps = {gap.key for gap in detect_gaps("A new project.", "ai_ml", [])}
    assert {"task", "data", "labels", "metrics", "thresholds", "privacy", "deployment"} <= ai_gaps


def test_gap_coverage_requires_specific_decision_evidence() -> None:
    logo_gaps = {gap.key for gap in detect_gaps("We need a logo.", "brand", [])}
    assert "logo_type" in logo_gaps

    wordmark_gaps = {
        gap.key for gap in detect_gaps("We need a wordmark logo.", "brand", [])
    }
    assert "logo_type" not in wordmark_gaps

    vague_ai_gaps = {gap.key for gap in detect_gaps("Build an AI model.", "ai_ml", [])}
    assert "task" in vague_ai_gaps
    defined_ai_gaps = {
        gap.key
        for gap in detect_gaps("Build an AI model for classification.", "ai_ml", [])
    }
    assert "task" not in defined_ai_gaps

    undecided_payment_gaps = {
        gap.key
        for gap in detect_gaps(
            "We have not selected a payment provider.", "ecommerce", []
        )
    }
    assert "payments" in undecided_payment_gaps


def test_asap_is_not_a_concrete_deadline_and_budget_needs_an_amount() -> None:
    vague = {gap.key for gap in detect_gaps("Launch ASAP; discuss the budget later.", "general", [])}
    assert {"deadline", "budget"} <= vague

    specified = {
        gap.key
        for gap in detect_gaps(
            "Launch within 3 weeks. The budget is $5,000.", "general", []
        )
    }
    assert "deadline" not in specified
    assert "budget" not in specified


def test_conflicting_dates_are_preserved_not_resolved() -> None:
    conflicts = detect_conflicts(TEXT)

    assert len(conflicts) == 1
    payload = conflicts[0].payload
    dates = [item["date"] for item in payload["statements"]]  # type: ignore[index]
    assert set(dates) == {"12/03/2026", "20/03/2026"}
    assert payload["question"] == "Which delivery date is the agreed one?"


def test_no_conflict_with_a_single_date() -> None:
    assert detect_conflicts("Delivery by 12/03/2026.") == []


def test_report_is_deterministic() -> None:
    first = build_report(TEXT, "website", [])
    second = build_report(TEXT, "website", [])

    assert [item.phrase for item in first.ambiguities] == [
        item.phrase for item in second.ambiguities
    ]
    assert [item.key for item in first.gaps] == [item.key for item in second.gaps]
    assert first.blocker_count == 1


def test_empty_source_yields_no_findings_and_no_crash() -> None:
    report = build_report("", "general", [])

    assert report.ambiguities == []
    assert report.conflicts == []
    assert {item.key for item in report.gaps} >= {"deliverables", "deadline", "budget"}
