"""Scope intelligence: ambiguities, missing decisions, conflicts and risks.

These are deterministic, rule-driven findings over the preserved client text and
the extracted requirements. Nothing here can promote a requirement to confirmed;
findings are advisory and always carry the evidence they were derived from.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from app.modules.analysis.evidence import verify_quote
from app.modules.analysis.rule_extractor import vague_terms_in

_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?;])\s+|\n+")


def _sentences(text: str) -> list[str]:
    """Split into sentences, keeping each one verbatim so quotes verify."""
    return [part.strip() for part in _SENTENCE_BOUNDARY.split(text) if part.strip()]

#: Words that are too vague to implement without a follow-up decision.
AMBIGUITY_RULES: dict[str, tuple[str, str]] = {
    "modern": ("design direction", "Which visual style, references and brand assets define 'modern'?"),
    "premium": ("quality level", "What specifically makes this premium: visual design, content depth, or performance?"),
    "simple": ("scope", "Which features are in scope, and which are explicitly out of scope?"),
    "user-friendly": ("usability criteria", "What usability standard or accessibility level must this meet?"),
    "secure": ("security requirements", "Which security controls are required: authentication, encryption, audits?"),
    "fast": ("performance target", "What load-time or response-time target must be met, on which devices?"),
    "scalable": ("capacity target", "What traffic, data volume or growth must this support?"),
    "professional": ("quality level", "Which deliverables define 'professional' for this project?"),
    "complete": ("scope", "What is the definition of done for 'complete'?"),
    "automatic": ("trigger behaviour", "What triggers the automation, and what happens on failure?"),
    "advanced": ("feature depth", "Which specific capabilities count as 'advanced'?"),
    "seamless": ("integration behaviour", "Which systems must integrate, and how are failures handled?"),
    "asap": ("deadline", "What is the actual delivery date?"),
    "soon": ("deadline", "What is the actual delivery date?"),
    "quickly": ("deadline", "What is the actual delivery date?"),
    "attractive": ("design direction", "Which visual references define 'attractive'?"),
}

#: Project-specific decision schemas (Module 10). Each gap explains why it matters.
DECISION_SCHEMAS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "website": (
        ("pages", "Page inventory", "Without a page list, effort and content scope cannot be estimated."),
        ("content_ownership", "Content ownership", "Decides whether the client supplies copy and images or the studio does."),
        ("hosting", "Hosting and domain", "Determines deployment responsibility and recurring cost."),
        ("integrations", "Integrations", "Third-party systems change the build and testing work."),
        ("acceptance", "Acceptance criteria", "Without them, 'done' is undefined and disputes are likely."),
    ),
    "landing_page": (
        ("goal", "Conversion goal", "The page is measured against one action; undefined means unmeasurable."),
        ("copy", "Copy ownership", "Decides who writes the persuasive text."),
        ("analytics", "Analytics", "Without tracking, the page's result cannot be judged."),
    ),
    "mobile_application": (
        ("platforms", "Target platforms", "iOS, Android or both changes build, testing and release work."),
        ("offline", "Offline behaviour", "Offline support is a major architectural decision."),
        ("notifications", "Notifications", "Push requires accounts, certificates and a backend."),
        ("store_release", "App-store publishing", "Publishing responsibility and review time must be agreed."),
        ("backend", "Backend", "Determines whether a server, database and API are in scope."),
    ),
    "saas": (
        ("billing", "Billing and plans", "Pricing, trials and invoicing are core scope, not polish."),
        ("roles", "User roles and permissions", "Defines the authorisation model and every screen."),
        ("data_retention", "Data retention and export", "Affects schema, privacy obligations and support."),
        ("onboarding", "Onboarding", "Decides what a new account sees first."),
    ),
    "ecommerce": (
        ("catalogue", "Catalogue size", "Number of products and variants drives import and UI decisions."),
        ("payments", "Payment providers", "Determines integration, compliance and fees."),
        ("shipping", "Shipping and tax", "Often a blocker for launch."),
        ("returns", "Returns policy", "Affects order flows and customer messaging."),
    ),
    "api_integration": (
        ("contract", "API contract", "Without a specification, both sides build against assumptions."),
        ("auth", "Authentication model", "Keys, OAuth or mTLS changes the whole integration."),
        ("rate_limits", "Rate limits and retries", "Determines resilience design."),
    ),
    "automation": (
        ("trigger", "Trigger", "An automation without a defined trigger cannot be built."),
        ("failure_handling", "Failure handling", "Determines monitoring and manual fallbacks."),
        ("volume", "Volume", "Throughput affects the chosen approach."),
    ),
    "book": (
        ("readers", "Target readers", "Reading level and examples depend entirely on the audience."),
        ("structure", "Chapter structure", "Decides the production plan and word budget."),
        ("tone", "Tone and voice", "Undefined tone means unbounded revision cycles."),
        ("publishing_format", "Publishing format", "Print, ebook or both changes layout and export work."),
        ("copyright", "Copyright and rights", "Ownership must be agreed before writing begins."),
    ),
    "brand": (
        ("audience", "Audience and positioning", "Design decisions follow positioning, not taste."),
        ("logo_type", "Logo type", "Wordmark, monogram or emblem changes the deliverable."),
        ("files", "File formats", "Print and digital need different source files."),
        ("revisions", "Revision expectations", "Unbounded revisions are the classic scope trap."),
        ("trademark", "Name and trademark check", "A name that cannot be protected wastes the identity work."),
    ),
    "ai_ml": (
        ("task", "Task type", "Classification, generation and forecasting need different designs."),
        ("data", "Data sources and ownership", "Without data, no model can be trained or evaluated."),
        ("labels", "Labels and taxonomy", "Defines what the model can actually predict."),
        ("metrics", "Evaluation metrics and thresholds", "Without them, 'working' has no meaning."),
        ("privacy", "Privacy and PII handling", "Determines lawful basis and processing limits."),
        ("human_review", "Human review", "Decides the escalation path for low-confidence output."),
        ("monitoring", "Monitoring and retraining", "Models decay; ownership of that must be agreed."),
    ),
    "general": (
        ("deliverables", "Deliverables", "A project without a deliverable list cannot be scoped."),
        ("deadline", "Deadline", "Needed to plan any schedule."),
        ("budget", "Budget", "Needed to choose an approach."),
    ),
}

_CATEGORY_ALIASES = {
    "web": "website",
    "web_app": "website",
    "website": "website",
    "landing": "landing_page",
    "web": "website",
    "web_app": "website",
    "web_application": "website",
    "webapp": "website",
    "mobile": "mobile_application",
    "app": "mobile_application",
    "mobile_app": "mobile_application",
    "mobile_application": "mobile_application",
    "api": "api_integration",
    "backend": "api_integration",
    "api_backend": "api_integration",
    "integration": "api_integration",
    "ecommerce": "ecommerce",
    "e_commerce": "ecommerce",
    "e-commerce": "ecommerce",
    "store": "ecommerce",
    "ai": "ai_ml",
    "ml": "ai_ml",
    "chatbot": "ai_ml",
    "assistant": "ai_ml",
    "ai_ml": "ai_ml",
    "book_publishing": "book",
    "brand_development": "brand",
}

DEADLINE_HINTS = ("deadline", "by ", "before ", "launch", "asap", "soon", "week", "month")
BUDGET_HINTS = ("budget", "₹", "rs.", "inr", "$", "price", "cost", "quote")


def schema_key(project_type: str | None) -> str:
    """Map a stored project type to a decision schema key.

    Accepts both stored enum values (``mobile_app``) and free-text labels the UI
    may send (``AI / ML / Chatbot``).
    """
    if not project_type:
        return "general"
    normalised = re.sub(r"[^a-z0-9]+", "_", project_type.strip().lower()).strip("_")
    if normalised in DECISION_SCHEMAS:
        return normalised
    if normalised in _CATEGORY_ALIASES:
        return _CATEGORY_ALIASES[normalised]
    # Free text: the first word that names a schema or alias wins.
    for word in normalised.split("_"):
        if word in _CATEGORY_ALIASES:
            return _CATEGORY_ALIASES[word]
        if word in DECISION_SCHEMAS and word != "general":
            return word
    return "general"


@dataclass(frozen=True)
class AmbiguityFinding:
    phrase: str
    quote: str
    char_start: int | None
    char_end: int | None
    decision_required: str
    suggestion: str
    priority: str
    severity: str = "medium"
    ambiguity_category: str = "vague_language"


@dataclass(frozen=True)
class GapFinding:
    key: str
    title: str
    why_it_matters: str
    #: Information importance (required/recommended/optional). Milestone 3.
    importance: str = "recommended"


@dataclass(frozen=True)
class Finding:
    kind: str
    summary: str
    payload: dict[str, object] = field(default_factory=dict)
    category: str | None = None
    severity: str | None = None


@dataclass
class ScopeReport:
    ambiguities: list[AmbiguityFinding] = field(default_factory=list)
    gaps: list[GapFinding] = field(default_factory=list)
    conflicts: list[Finding] = field(default_factory=list)
    quality: list[Finding] = field(default_factory=list)

    @property
    def blocker_count(self) -> int:
        return sum(1 for item in self.ambiguities if item.priority == "blocker")


def _sentence_span(text: str, quote: str) -> tuple[int | None, int | None]:
    check = verify_quote(text, quote)
    return check.char_start, check.char_end


#: Maps each vague term to an ambiguity category and a severity rule.
AMBIGUITY_CATEGORY_BY_TERM: dict[str, str] = {
    "modern": "unclear_technical_expectations",
    "premium": "unclear_technical_expectations",
    "simple": "unclear_scope_boundary",
    "user-friendly": "unclear_technical_expectations",
    "secure": "unclear_technical_expectations",
    "fast": "unclear_technical_expectations",
    "scalable": "unclear_technical_expectations",
    "professional": "unclear_technical_expectations",
    "complete": "unclear_deliverables",
    "automatic": "unspecified_behavior",
    "advanced": "unclear_functionality",
    "seamless": "unclear_technical_expectations",
    "asap": "unclear_constraints",
    "soon": "unclear_constraints",
    "quickly": "unclear_constraints",
    "attractive": "unclear_technical_expectations",
}

# Terms whose presence implies missing acceptance criteria rather than vague
# language are handled by the gap detector; here we keep the mapping simple.


def _severity_for_term(term: str, priority: str) -> str:
    """Deterministic severity from priority + term (documented rule)."""
    if priority == "blocker":
        return "critical"
    if term in {"modern", "premium", "professional", "complete", "attractive"}:
        return "medium"
    if priority == "high":
        return "high"
    return "low"


def detect_ambiguities(text: str) -> list[AmbiguityFinding]:
    """Lexical ambiguity detection over the preserved source, verbatim quotes only."""
    findings: list[AmbiguityFinding] = []
    seen: set[tuple[str, str]] = set()
    for sentence in _sentences(text):
        for term in vague_terms_in(sentence):
            key = (term, sentence)
            if key in seen:
                continue
            seen.add(key)
            decision, suggestion = AMBIGUITY_RULES.get(
                term, ("definition", f"What does '{term}' mean for this project?")
            )
            start, end = _sentence_span(text, sentence)
            priority = "blocker" if term in {"asap", "soon", "quickly"} else "high"
            if term in {"modern", "premium", "professional", "complete"}:
                priority = "medium"
            category = AMBIGUITY_CATEGORY_BY_TERM.get(term, "vague_language")
            severity = _severity_for_term(term, priority)
            findings.append(
                AmbiguityFinding(
                    phrase=term,
                    quote=sentence,
                    char_start=start,
                    char_end=end,
                    decision_required=decision,
                    suggestion=suggestion,
                    priority=priority,
                    severity=severity,
                    ambiguity_category=category,
                )
            )
    return findings


#: Information-importance assignment for missing-decision gaps (Milestone 3).
#:
#: Required = essential to define scope or make a reliable implementation
#: decision; its absence blocks estimation/scheduling.
#: Recommended = substantially improves clarity but does not necessarily block
#: initial progress.
#: Optional = useful but not essential.
#:
#: Assignment is deterministic and keyed on the gap key; keys not listed default
#: to "recommended". Human reviewers may override importance where permitted.
GAP_IMPORTANCE: dict[str, str] = {
    # Core scoping decisions: required.
    "deliverables": "required",
    "deadline": "required",
    "budget": "required",
    "pages": "required",
    "platforms": "required",
    "billing": "required",
    "catalogue": "required",
    "payments": "required",
    "contract": "required",
    "trigger": "required",
    "structure": "required",
    "task": "required",
    "goal": "required",
    "roles": "required",
    "readers": "required",
    "audience": "required",
    # Recommended: clarifies scope but rarely blocks initial progress.
    "content_ownership": "recommended",
    "hosting": "recommended",
    "integrations": "recommended",
    "acceptance": "recommended",
    "copy": "recommended",
    "offline": "recommended",
    "notifications": "recommended",
    "store_release": "recommended",
    "backend": "recommended",
    "data_retention": "recommended",
    "onboarding": "recommended",
    "shipping": "recommended",
    "returns": "recommended",
    "auth": "recommended",
    "rate_limits": "recommended",
    "failure_handling": "recommended",
    "volume": "recommended",
    "tone": "recommended",
    "publishing_format": "recommended",
    "copyright": "recommended",
    "logo_type": "recommended",
    "files": "recommended",
    "trademark": "recommended",
    "data": "recommended",
    "labels": "recommended",
    "metrics": "recommended",
    "privacy": "recommended",
    "human_review": "recommended",
    # Optional: nice-to-have, not essential.
    "analytics": "optional",
    "monitoring": "optional",
    "revisions": "optional",
}


def gap_importance(key: str) -> str:
    """Deterministic importance for a gap key (defaults to recommended)."""
    return GAP_IMPORTANCE.get(key, "recommended")


def detect_gaps(text: str, project_type: str | None, requirements: list[str]) -> list[GapFinding]:
    """Missing decisions for the project type, minus anything the text covers."""
    lowered = " ".join([text, *requirements]).lower()
    gaps: list[GapFinding] = []
    for key, title, why in DECISION_SCHEMAS[schema_key(project_type)]:
        tokens = {key, *key.split("_")}
        if any(token in lowered for token in tokens if len(token) > 3):
            continue
        gaps.append(
            GapFinding(
                key=key,
                title=title,
                why_it_matters=why,
                importance=gap_importance(key),
            )
        )
    if not any(hint in lowered for hint in DEADLINE_HINTS):
        gaps.append(
            GapFinding(
                key="deadline",
                title="Delivery date",
                why_it_matters="No date was given, so no schedule or commitment can be made.",
                importance="required",
            )
        )
    if not any(hint in lowered for hint in BUDGET_HINTS):
        gaps.append(
            GapFinding(
                key="budget",
                title="Budget",
                why_it_matters="Without a budget, the approach and scope cannot be matched to it.",
                importance="required",
            )
        )
    # Deduplicate deadline/budget if already added by schema (general schema includes them).
    seen_keys: set[str] = set()
    deduped: list[GapFinding] = []
    for gap in gaps:
        if gap.key in seen_keys:
            continue
        seen_keys.add(gap.key)
        deduped.append(gap)
    return deduped
    if not any(hint in lowered for hint in DEADLINE_HINTS):
        gaps.append(
            GapFinding(
                key="deadline",
                title="Delivery date",
                why_it_matters="No date was given, so no schedule or commitment can be made.",
            )
        )
    if not any(hint in lowered for hint in BUDGET_HINTS):
        gaps.append(
            GapFinding(
                key="budget",
                title="Budget",
                why_it_matters="Without a budget, the approach and scope cannot be matched to it.",
            )
        )
    return gaps


#: Conflict categories (Milestone 4).
CONFLICT_CATEGORIES: tuple[str, ...] = (
    "conflicting_deadlines",
    "conflicting_budget",
    "conflicting_functional_requirements",
    "conflicting_scope_boundaries",
    "conflicting_technical_constraints",
    "conflicting_performance_expectations",
    "conflicting_deliverables",
    "conflicting_permissions",
    "contradictory_requirements",
)


def _money_tokens(text: str) -> list[tuple[str, str]]:
    """Collect (amount, sentence) pairs for budget-like figures."""
    out: list[tuple[str, str]] = []
    for sentence in _sentences(text):
        for match in re.finditer(
            r"(?<![\w])(?:₹|rs\.?|inr|\$|€|£)\s*\d[\d,]*(?:\.\d+)?", sentence, re.I
        ):
            out.append((match.group(0).strip(), sentence))
    return out


def _contradiction_markers(a: str, b: str) -> tuple[str, str] | None:
    """Return the opposing marker pair if two statements contradict."""
    la, lb = a.lower(), b.lower()
    for positive, negative in (
        ("must have", "must not"),
        ("include", "exclude"),
        ("required", "not required"),
        ("needed", "not needed"),
        ("include", "must not"),
        ("must include", "must not include"),
        ("will", "will not"),
        ("supports", "does not support"),
    ):
        if (positive in la and negative in lb) or (negative in la and positive in lb):
            return (positive, negative)
    return None


def _shared_significant_token(a: str, b: str) -> bool:
    """True when two statements share a meaningful word (not just stopwords)."""
    stopwords = {"the", "a", "an", "and", "or", "to", "of", "in", "for", "with", "is", "are"}
    ta = {w for w in re.findall(r"[a-z]{4,}", a.lower()) if w not in stopwords}
    tb = {w for w in re.findall(r"[a-z]{4,}", b.lower()) if w not in stopwords}
    return bool(ta & tb)


def detect_conflicts(
    text: str, requirements: list[str] | None = None
) -> list[Finding]:
    """Contradictions provable from the text or requirement set (not inferred)."""
    findings: list[Finding] = []
    sentences = _sentences(text)

    # Conflicting deadlines / dates.
    dates: list[tuple[str, str]] = []
    for sentence in sentences:
        for match in re.finditer(
            r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})\b", sentence
        ):
            dates.append((match.group(0), sentence))
    distinct_dates = {value for value, _ in dates}
    if len(distinct_dates) > 1:
        findings.append(
            Finding(
                kind="conflict",
                summary="More than one delivery date appears in the request.",
                payload={
                    "statements": [{"date": value, "quote": quote} for value, quote in dates],
                    "question": "Which delivery date is the agreed one?",
                    "first_statement": dates[0][1] if dates else None,
                    "second_statement": dates[1][1] if len(dates) > 1 else None,
                },
                category="conflicting_deadlines",
                severity="high",
            )
        )

    # Conflicting budget figures.
    money = _money_tokens(text)
    distinct_money = {value for value, _ in money}
    if len(distinct_money) > 1:
        findings.append(
            Finding(
                kind="conflict",
                summary="More than one budget figure appears in the request.",
                payload={
                    "statements": [{"amount": value, "quote": quote} for value, quote in money],
                    "question": "Which budget is the agreed one?",
                    "first_statement": money[0][1] if money else None,
                    "second_statement": money[1][1] if len(money) > 1 else None,
                },
                category="conflicting_budget",
                severity="high",
            )
        )

    # Contradictory scope markers.
    lowered = text.lower()
    for positive, negative in (
        ("must have", "must not"),
        ("include", "exclude"),
        ("required", "not required"),
        ("needed", "not needed"),
        ("include", "must not"),
        ("must include", "must not include"),
    ):
        if positive in lowered and negative in lowered:
            findings.append(
                Finding(
                    kind="conflict",
                    summary=f"The request both asks for and rules out work ('{positive}' vs '{negative}').",
                    payload={
                        "statements": [
                            {"marker": positive, "quote": _first_line(text, positive)},
                            {"marker": negative, "quote": _first_line(text, negative)},
                        ],
                        "question": "Which of these is in scope?",
                        "first_statement": _first_line(text, positive),
                        "second_statement": _first_line(text, negative),
                    },
                    category="conflicting_scope_boundaries",
                    severity="high",
                )
            )

    # Contradictions between supplied requirements (best-effort, reviewable).
    if requirements:
        reqs = [r for r in requirements if r and r.strip()]
        seen_pairs: set[tuple[int, int]] = set()
        for i in range(len(reqs)):
            for j in range(i + 1, len(reqs)):
                if (i, j) in seen_pairs:
                    continue
                markers = _contradiction_markers(reqs[i], reqs[j])
                if markers is None:
                    continue
                if not _shared_significant_token(reqs[i], reqs[j]):
                    continue
                seen_pairs.add((i, j))
                findings.append(
                    Finding(
                        kind="conflict",
                        summary=(
                            f"Requirements contradict each other "
                            f"('{markers[0]}' vs '{markers[1]}')."
                        ),
                        payload={
                            "statements": [
                                {"quote": reqs[i]},
                                {"quote": reqs[j]},
                            ],
                            "question": "Which requirement is correct?",
                            "first_statement": reqs[i],
                            "second_statement": reqs[j],
                            "requirement_indices": [i, j],
                        },
                        category="conflicting_functional_requirements",
                        severity="high",
                    )
                )
    return findings


def _first_line(text: str, needle: str) -> str:
    for line in text.splitlines() or [text]:
        if needle in line.lower():
            return line.strip()
    return text.strip()[:200]


def build_report(
    text: str, project_type: str | None, requirements: list[str]
) -> ScopeReport:
    """Compose the full deterministic scope report for one source."""
    report = ScopeReport()
    report.ambiguities = detect_ambiguities(text)
    report.gaps = detect_gaps(text, project_type, requirements)
    report.conflicts = detect_conflicts(text, requirements)
    try:
        from app.modules.analysis.quality import detect_quality

        report.quality = detect_quality(text, requirements)
    except Exception:
        report.quality = []
    return report


def detect_quality(text: str, requirements: list[str] | None = None) -> list[Finding]:
    """Compatibility alias for requirement-quality detection."""
    from app.modules.analysis.quality import detect_quality as _detect

    return _detect(text, requirements)
