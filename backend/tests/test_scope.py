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
