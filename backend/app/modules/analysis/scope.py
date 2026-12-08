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
        ("audience", "Target audience", "Audience needs determine the content, navigation and accessibility decisions."),
        ("goal", "Primary goal", "The primary outcome determines what the site should prioritize and how success is judged."),
        ("content_ownership", "Content ownership", "Decides whether the client supplies copy and images or the studio does."),
        ("design_references", "Design direction", "References help align visual expectations before implementation."),
        ("accessibility", "Accessibility expectations", "An agreed accessibility target informs design, content and testing."),
        ("hosting", "Hosting and domain", "Determines deployment responsibility and recurring cost."),
        ("integrations", "Integrations", "Third-party systems change the build and testing work."),
        ("analytics", "Analytics and measurement", "A measurement plan is needed to evaluate whether the site meets its goal."),
        ("acceptance", "Acceptance criteria", "Without them, 'done' is undefined and disputes are likely."),
    ),
    "landing_page": (
        ("goal", "Conversion goal", "The page is measured against one action; undefined means unmeasurable."),
        ("audience", "Target audience", "Audience needs shape the offer, messaging and page structure."),
        ("copy", "Copy ownership", "Decides who writes the persuasive text."),
        ("offer", "Offer and call to action", "The page needs a defined offer and action to guide its content and measurement."),
        ("analytics", "Analytics", "Without tracking, the page's result cannot be judged."),
        ("traffic_source", "Traffic source", "The expected traffic source affects messaging and performance expectations."),
        ("acceptance", "Acceptance criteria", "Without measurable criteria, launch readiness is subjective."),
    ),
    "mobile_application": (
        ("platforms", "Target platforms", "iOS, Android or both changes build, testing and release work."),
        ("audience", "Target users", "User needs determine the core flows and device-support decisions."),
        ("core_workflows", "Core workflows", "The main user journeys define the first implementation and test scope."),
        ("offline", "Offline behaviour", "Offline support is a major architectural decision."),
        ("notifications", "Notifications", "Push requires accounts, certificates and a backend."),
        ("store_release", "App-store publishing", "Publishing responsibility and review time must be agreed."),
        ("backend", "Backend", "Determines whether a server, database and API are in scope."),
        ("device_support", "Device and OS support", "Supported devices and OS versions determine compatibility and test coverage."),
        ("data_retention", "Data handling and retention", "Data storage and deletion expectations affect privacy, schema and support."),
        ("acceptance", "Acceptance criteria", "Without measurable criteria, app completion is subjective."),
    ),
    "saas": (
        ("billing", "Billing and plans", "Pricing, trials and invoicing are core scope, not polish."),
        ("roles", "User roles and permissions", "Defines the authorisation model and every screen."),
        ("data_retention", "Data retention and export", "Affects schema, privacy obligations and support."),
        ("onboarding", "Onboarding", "Decides what a new account sees first."),
        ("tenant_model", "Workspace and tenant model", "The tenant boundary determines how customer data and access are isolated."),
        ("support", "Support expectations", "Support channels and response expectations shape operations after launch."),
        ("availability", "Availability expectations", "An agreed availability target determines hosting and operational requirements."),
        ("acceptance", "Acceptance criteria", "Without measurable criteria, release readiness is subjective."),
    ),
    "ecommerce": (
        ("catalogue", "Catalogue size", "Number of products and variants drives import and UI decisions."),
        ("catalogue_ownership", "Catalogue ownership and import", "Source data and import responsibilities determine setup and maintenance work."),
        ("payments", "Payment providers", "Determines integration, compliance and fees."),
        ("shipping", "Shipping and tax", "Often a blocker for launch."),
        ("returns", "Returns policy", "Affects order flows and customer messaging."),
        ("inventory", "Inventory management", "Stock ownership and update rules affect order reliability."),
        ("fulfilment", "Order fulfilment", "The fulfilment workflow determines operational integrations and customer updates."),
        ("discounts", "Discounts and promotions", "Promotion rules affect pricing and checkout behaviour."),
        ("acceptance", "Acceptance criteria", "Without measurable criteria, launch readiness is subjective."),
    ),
    "api_integration": (
        ("contract", "API contract", "Without a specification, both sides build against assumptions."),
        ("auth", "Authentication model", "Keys, OAuth or mTLS changes the whole integration."),
        ("rate_limits", "Rate limits and retries", "Determines resilience design."),
        ("versioning", "Versioning and compatibility", "Version policy determines how changes can be released without breaking consumers."),
        ("errors", "Error and retry behaviour", "Explicit failure semantics prevent data loss and unsafe duplicate operations."),
        ("data_format", "Data format and mapping", "Payload formats and field mapping determine compatibility and validation."),
        ("ownership", "Integration ownership", "Named ownership is needed for credentials, changes and operational incidents."),
        ("acceptance", "Acceptance criteria", "Without measurable contract tests, integration completion is ambiguous."),
    ),
    "automation": (
        ("trigger", "Trigger", "An automation without a defined trigger cannot be built."),
        ("inputs", "Inputs and prerequisites", "Required inputs determine validation and whether the automation can run."),
        ("outputs", "Outputs and side effects", "The result and any external changes must be agreed before automation is safe to run."),
        ("failure_handling", "Failure handling", "Determines monitoring and manual fallbacks."),
        ("volume", "Volume", "Throughput affects the chosen approach."),
        ("human_override", "Human override", "A manual stop or approval path limits the impact of incorrect automation."),
        ("audit", "Audit trail", "A record of automated actions supports troubleshooting and accountability."),
        ("acceptance", "Acceptance criteria", "Without measurable criteria, automation success cannot be verified."),
    ),
    "book": (
        ("readers", "Target readers", "Reading level and examples depend entirely on the audience."),
        ("reader_outcome", "Reader outcome", "The intended change or learning outcome guides the book's scope and structure."),
        ("genre", "Genre and book type", "The book type sets expectations for structure, research and deliverables."),
        ("structure", "Chapter structure", "Decides the production plan and word budget."),
        ("tone", "Tone and voice", "Undefined tone means unbounded revision cycles."),
        ("research", "Research and citations", "Research standards determine sourcing, fact-checking and editorial effort."),
        ("illustrations", "Illustrations and visual assets", "Visual asset expectations affect rights, production and layout."),
        ("publishing_format", "Publishing format", "Print, ebook or both changes layout and export work."),
        ("copyright", "Copyright and rights", "Ownership must be agreed before writing begins."),
        ("editorial_review", "Editorial review", "Review stages and approvers determine the revision process and delivery schedule."),
        ("distribution", "Publishing and distribution", "Publishing route and distribution responsibilities affect formats and launch work."),
    ),
    "brand": (
        ("audience", "Audience and positioning", "Design decisions follow positioning, not taste."),
        ("brand_personality", "Brand personality", "Defined traits help turn subjective visual feedback into consistent decisions."),
        ("logo_type", "Logo type and lockups", "Wordmark, monogram, symbol and lockup choices change the deliverable."),
        ("colour_palette", "Colour palette", "Approved colour choices are needed for consistent print and digital use."),
        ("typography", "Typography", "Type choices affect readability, licensing and consistency across applications."),
        ("visual_references", "Visual references", "Shared references align expectations before identity concepts are produced."),
        ("usage", "Brand applications", "Intended applications determine which layouts and variants are required."),
        ("files", "File formats and source files", "Print and digital use need different exports and editable source files."),
        ("revisions", "Revision expectations", "Unbounded revisions are the classic scope trap."),
        ("trademark", "Name and trademark check", "A name that cannot be protected wastes the identity work."),
        ("approval", "Approval process", "Named decision-makers and approval stages prevent conflicting feedback."),
        ("brand_guidelines", "Brand guidelines", "Guidelines define how the identity should be applied consistently."),
    ),
    "ai_ml": (
        ("task", "Task type", "Classification, generation and forecasting need different designs."),
        ("data", "Data sources and ownership", "Without suitable, accessible data, a model cannot be trained or evaluated."),
        ("labels", "Labels and taxonomy", "Defines the target categories or annotations the system can predict."),
        ("languages", "Supported languages", "Language coverage affects data, evaluation and user experience."),
        ("metrics", "Evaluation metrics", "The metric must reflect the intended task and its real-world cost of errors."),
        ("thresholds", "Quality thresholds", "A numeric acceptance threshold is needed to decide whether results are usable."),
        ("privacy", "Privacy and PII handling", "Determines lawful basis and processing limits."),
        ("human_review", "Human review", "Decides the escalation path for low-confidence output."),
        ("deployment", "Deployment and runtime", "The runtime environment determines latency, cost and data-handling constraints."),
        ("monitoring", "Monitoring and retraining", "Model quality can drift; monitoring and retraining ownership must be agreed."),
        ("failure_handling", "Failure and fallback behaviour", "A safe fallback is needed when the model is unavailable or uncertain."),
        ("ownership", "Operational ownership", "A named owner is needed for model updates, incidents and ongoing quality."),
        ("acceptance", "Acceptance criteria", "Without measurable criteria, model readiness cannot be verified."),
    ),
    "general": (
        ("deliverables", "Deliverables", "A project without a deliverable list cannot be scoped."),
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

GAP_QUESTIONS: dict[str, str] = {
    "pages": "Which pages or screens are included?",
    "audience": "Who is the primary audience or user group?",
    "goal": "What is the primary goal or outcome?",
    "content_ownership": "Who will provide and approve the copy and visual assets?",
    "design_references": "Which visual references or design direction should guide the work?",
    "accessibility": "Which accessibility standard or support needs must be met?",
    "hosting": "Who will provide the domain and hosting, and where should it run?",
    "integrations": "Which external systems must be integrated?",
    "analytics": "What outcomes should be measured, and with which analytics tools?",
    "acceptance": "What observable criteria will define acceptance?",
    "copy": "Who will write and approve the page copy?",
    "offer": "What offer should the page present, and what action should visitors take?",
    "traffic_source": "Where is the expected page traffic coming from?",
    "platforms": "Which platforms and operating-system versions must be supported?",
    "core_workflows": "Which user workflows must the first release support?",
    "offline": "What should users be able to do without a network connection?",
    "notifications": "Which notifications are required, and what events trigger them?",
    "store_release": "Who will manage app-store accounts, submission and release?",
    "backend": "Is a backend in scope, and who will provide or operate it?",
    "device_support": "Which devices and minimum OS versions are in scope?",
    "data_retention": "What user data is stored, for how long, and how can it be exported or deleted?",
    "billing": "Which plans, trials, payment methods and billing rules are required?",
    "roles": "Which user roles exist, and what can each role do?",
    "onboarding": "What should a new account be able to accomplish first?",
    "tenant_model": "How should workspaces and customer data be separated?",
    "support": "What support channel and response expectations apply after launch?",
    "availability": "What availability target and maintenance window are expected?",
    "catalogue": "How many products, variants and categories are expected?",
    "catalogue_ownership": "Who owns the product data, and how will it be imported or updated?",
    "payments": "Which payment providers and payment methods must be supported?",
    "shipping": "Which shipping regions, rates and tax rules apply?",
    "returns": "What return, refund and cancellation rules should the store follow?",
    "inventory": "Which system owns stock levels, and how are they updated?",
    "fulfilment": "Who fulfils orders, and which fulfilment or tracking systems are involved?",
    "discounts": "Which discount or promotion rules are required?",
    "contract": "Which API specification and operations form the integration contract?",
    "auth": "How will the integration authenticate and manage credentials?",
    "rate_limits": "What rate limits, retries and backoff rules must be observed?",
    "versioning": "How are API versions and breaking changes handled?",
    "errors": "Which errors are retried, surfaced or sent for manual handling?",
    "data_format": "What payload formats and field mappings are expected?",
    "ownership": "Who owns ongoing changes, credentials and operational incidents?",
    "trigger": "What event or schedule starts the automation?",
    "inputs": "What inputs and preconditions are required before it can run?",
    "outputs": "What output or external side effect should each run produce?",
    "failure_handling": "What should happen when a run fails or produces an uncertain result?",
    "volume": "What volume and peak throughput must the system handle?",
    "human_override": "Where must a person review, approve or stop an automated action?",
    "audit": "Which automated actions need to be recorded, and who can review them?",
    "readers": "Who is the intended reader, and what prior knowledge do they have?",
    "reader_outcome": "What should readers know or be able to do after reading?",
    "genre": "What type of book is this, and what conventions should it follow?",
    "structure": "What chapter or section structure and approximate length are expected?",
    "tone": "What tone and voice should the manuscript use?",
    "research": "What research, citation and fact-checking standards should be followed?",
    "illustrations": "Which illustrations, diagrams or other visual assets are required?",
    "publishing_format": "Which formats are required, such as print, ebook or audiobook?",
    "copyright": "Who owns the text and assets, and what third-party rights are needed?",
    "editorial_review": "Who reviews the manuscript, and how many review rounds are included?",
    "distribution": "Who will publish and distribute the book, and through which channels?",
    "brand_personality": "Which specific traits should the brand express?",
    "logo_type": "Which logo types and lockups are required?",
    "colour_palette": "Are there approved colours or accessibility constraints for the palette?",
    "typography": "Are there preferred typefaces or font-licensing constraints?",
    "visual_references": "Which visual references should inform the identity, and what should be avoided?",
    "usage": "Where will the identity be used (for example web, packaging, signage or social media)?",
    "files": "Which export formats, variants and editable source files must be delivered?",
    "revisions": "How many revision rounds and what feedback process are included?",
    "trademark": "Who is responsible for name clearance and trademark review?",
    "approval": "Who gives final approval, and how is consolidated feedback provided?",
    "brand_guidelines": "Are brand guidelines required, and what applications should they cover?",
    "task": "What specific task should the AI/ML system perform?",
    "data": "Which data sources are available, who owns them, and may they be used for this purpose?",
    "labels": "What labels, taxonomy or ground-truth outcomes define the task?",
    "languages": "Which input and output languages must be supported?",
    "metrics": "Which evaluation metrics best reflect the cost of errors for this task?",
    "thresholds": "What minimum measured quality is required before release?",
    "privacy": "What personal or sensitive data may be processed, and what must be excluded or redacted?",
    "human_review": "Which cases require human review, and how are low-confidence results handled?",
    "deployment": "Where will inference run, and what latency or data-residency limits apply?",
    "monitoring": "How will quality and drift be monitored, and who owns retraining decisions?",
    "deliverables": "What concrete outputs and handoff materials are included?",
    "deadline": "What is the agreed delivery date or target timeframe?",
    "budget": "What budget range or spending limit should the solution fit?",
}

# Coverage uses explicit phrases rather than a key substring. This prevents
# incidental words such as "type", "data" or "page" from hiding an open decision.
GAP_COVERAGE_TERMS: dict[str, tuple[str, ...]] = {
    "pages": ("page list", "pages", "screens", "sitemap", "site map"),
    "audience": ("target audience", "target users", "target readers", "audience", "readers"),
    "goal": ("primary goal", "conversion goal", "success goal", "project goal"),
    "content_ownership": ("content_ownership", "content ownership", "client supplies copy", "copy provided by client", "client provides content"),
    "design_references": ("design references", "visual references", "design inspiration"),
    "accessibility": ("accessibility", "wcag", "screen reader"),
    "hosting": ("hosting", "hosted on", "deployment platform"),
    "integrations": ("integrations", "integrate with", "third-party", "third party"),
    "analytics": ("analytics", "tracking plan", "conversion tracking"),
    "acceptance": ("acceptance criteria", "definition of done", "success criteria"),
    "copy": ("copy ownership", "copywriter", "copy provided by", "client writes the copy"),
    "offer": ("offer", "call to action", "cta"),
    "traffic_source": ("traffic source", "paid search", "organic search", "email campaign"),
    "platforms": ("ios", "android", "both platforms", "target platforms"),
    "core_workflows": ("user workflow", "user journey", "core workflow", "main workflow"),
    "offline": ("offline", "without a network", "without internet"),
    "notifications": ("push notification", "notifications", "in-app notification"),
    "store_release": ("app store", "play store", "store submission"),
    "backend": ("backend", "server-side", "server side"),
    "device_support": ("minimum os", "supported devices", "device support"),
    "data_retention": ("data retention", "data export", "data deletion", "retention period"),
    "billing": ("billing", "subscription plan", "payment plan", "free trial"),
    "roles": ("user roles", "role-based access", "permissions", "access control"),
    "onboarding": ("onboarding", "first-run experience", "first run experience"),
    "tenant_model": ("tenant model", "workspace isolation", "tenant isolation", "customer data separation"),
    "support": ("support channel", "support hours", "response time", "service desk"),
    "availability": ("availability target", "uptime target", "service level"),
    "catalogue": ("product catalogue", "product catalog", "product variants", "number of products"),
    "catalogue_ownership": ("catalogue import", "catalog import", "product data import", "product data owner"),
    "payments": ("payment provider", "payment gateway", "stripe", "paypal"),
    "shipping": ("shipping", "delivery rates", "tax rules", "sales tax"),
    "returns": ("return policy", "refund policy", "returns policy"),
    "inventory": ("inventory", "stock levels", "stock management"),
    "fulfilment": ("fulfilment", "fulfillment", "order fulfilment", "order fulfillment"),
    "discounts": ("discount", "promotion", "coupon"),
    "contract": ("api specification", "openapi", "api contract", "endpoint contract"),
    "auth": ("oauth", "api key", "mutual tls", "mTLS", "authentication model"),
    "rate_limits": ("rate limit", "retry policy", "backoff"),
    "versioning": ("api version", "versioning policy", "breaking changes"),
    "errors": ("error handling", "retryable errors", "failure semantics"),
    "data_format": ("json payload", "xml payload", "field mapping", "data format"),
    "ownership": ("operational owner", "integration owner", "model owner", "ownership"),
    "trigger": ("trigger", "scheduled", "on event", "when a user"),
    "inputs": ("required inputs", "input validation", "preconditions"),
    "outputs": ("automation output", "output format", "side effect"),
    "failure_handling": ("failure handling", "fallback", "manual recovery", "retry on failure"),
    "volume": ("throughput", "requests per second", "jobs per day", "peak volume"),
    "human_override": ("human approval", "manual override", "human review", "stop automation"),
    "audit": ("audit trail", "audit log", "action history"),
    "readers": ("target readers", "intended readers", "for readers", "reading level"),
    "reader_outcome": ("reader outcome", "readers will learn", "readers will be able to"),
    "genre": ("genre", "nonfiction", "non-fiction", "novel", "workbook", "memoir"),
    "structure": ("chapter", "outline", "section structure", "word count"),
    "tone": ("tone and voice", "writing tone", "editorial voice", "writing style"),
    "research": ("research standards", "citations", "fact-checking", "fact checking", "sources"),
    "illustrations": ("illustrations", "diagrams", "visual assets", "book images"),
    "publishing_format": ("print edition", "ebook", "e-book", "epub", "print and digital"),
    "copyright": ("copyright", "publishing rights", "content ownership", "rights clearance"),
    "editorial_review": ("editorial review", "review rounds", "manuscript approver"),
    "distribution": ("distribution channels", "book distribution", "publishing platform"),
    "brand_personality": ("brand personality", "brand traits", "brand should feel"),
    "logo_type": ("logo type", "wordmark", "monogram", "combination mark", "logo lockup"),
    "colour_palette": ("colour palette", "color palette", "brand colours", "brand colors"),
    "typography": ("typography", "typeface", "brand fonts"),
    "visual_references": ("visual references", "moodboard", "mood board", "inspiration references"),
    "usage": ("brand applications", "identity applications", "packaging", "signage", "social media"),
    "files": ("source files", "vector files", "svg", "print-ready files", "print ready files"),
    "revisions": ("revision rounds", "number of revisions", "revision limit"),
    "trademark": ("trademark", "name clearance", "trademark search"),
    "approval": ("final approval", "approval process", "approver", "consolidated feedback"),
    "brand_guidelines": ("brand guidelines", "brand guide", "style guide"),
    "task": ("classification", "summarization", "summarisation", "forecasting", "recommendation", "generation", "entity extraction"),
    "data": ("training data", "evaluation data", "data sources", "input data", "dataset"),
    "labels": ("labels", "taxonomy", "ground truth", "ground-truth", "annotation"),
    "languages": ("supported languages", "english and", "multilingual", "language support"),
    "metrics": ("evaluation metrics", "precision", "recall", "f1 score", "mean absolute error"),
    "thresholds": ("minimum accuracy", "minimum precision", "quality threshold", "acceptance threshold"),
    "privacy": ("privacy", "pii", "personal data", "sensitive data", "data redaction"),
    "human_review": ("human review", "human-in-the-loop", "manual review", "low-confidence"),
    "deployment": ("deployment environment", "inference runtime", "on-premises", "on premises"),
    "monitoring": ("model monitoring", "drift monitoring", "retraining", "model drift"),
    "deliverables": ("deliverables", "outputs", "handoff materials"),
}

_DEADLINE_PATTERN = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|"
    r"(?:by|before|within|in)\s+(?:\d+\s+(?:business\s+)?(?:days?|weeks?|months?)|"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)(?:\s+\d{1,2}(?:,?\s+\d{4})?)?|q[1-4]\s+\d{4})|"
    r"\d+\s+(?:business\s+)?(?:days?|weeks?|months?)\s+(?:from|after)\s+\w+)\b",
    re.IGNORECASE,
)
_BUDGET_PATTERN = re.compile(
    r"(?:₹|rs\.?|inr|\$|€|£)\s*\d[\d,]*(?:\.\d+)?(?:\s*[km])?\b|"
    r"\b(?:budget|cost|price)\s*(?:(?:is|of)\s+|:\s*)?\d[\d,]*(?:\.\d+)?(?:\s*[km])?\b",
    re.IGNORECASE,
)
_NEGATED_COVERAGE_PREFIX = re.compile(
    r"\b(?:no|not|unknown|unspecified|tbd|pending|undecided|unselected|"
    r"unconfirmed|missing|without)\b(?:\W+\w+){0,3}\s*$",
    re.IGNORECASE,
)
_NEGATED_COVERAGE_SUFFIX = re.compile(
    r"^\s*(?:(?:is|are|was|were)\s+)?"
    r"(?:not\s+(?:selected|defined|known|agreed|specified|decided)|"
    r"unknown|unspecified|tbd|pending|undecided|unselected|unconfirmed|missing)\b",
    re.IGNORECASE,
)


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
    question: str | None = None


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


def _contains_coverage(lowered: str, key: str) -> bool:
    """Whether the source or requirements explicitly cover a decision."""
    for term in GAP_COVERAGE_TERMS.get(key, (key.replace("_", " "),)):
        escaped = re.escape(term.lower()).replace(r"\ ", r"\s+")
        pattern = re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])")
        for match in pattern.finditer(lowered):
            prefix = lowered[max(0, match.start() - 48) : match.start()]
            suffix = lowered[match.end() : match.end() + 36]
            if _NEGATED_COVERAGE_PREFIX.search(prefix):
                continue
            if _NEGATED_COVERAGE_SUFFIX.match(suffix):
                continue
            return True
    return False


def detect_gaps(text: str, project_type: str | None, requirements: list[str]) -> list[GapFinding]:
    """Missing decisions for the project type, minus anything the text covers."""
    lowered = " ".join([text, *requirements]).lower()
    gaps: list[GapFinding] = []
    for key, title, why in DECISION_SCHEMAS[schema_key(project_type)]:
        if _contains_coverage(lowered, key):
            continue
        gaps.append(
            GapFinding(
                key=key,
                title=title,
                why_it_matters=why,
                importance=gap_importance(key),
                question=GAP_QUESTIONS.get(key, f"What {title.lower()} is agreed for this project?"),
            )
        )
    if not _DEADLINE_PATTERN.search(lowered):
        gaps.append(
            GapFinding(
                key="deadline",
                title="Delivery date",
                why_it_matters="No date was given, so no schedule or commitment can be made.",
                importance="required",
                question=GAP_QUESTIONS["deadline"],
            )
        )
    if not _BUDGET_PATTERN.search(lowered):
        gaps.append(
            GapFinding(
                key="budget",
                title="Budget",
                why_it_matters="Without a budget, the approach and scope cannot be matched to it.",
                importance="required",
                question=GAP_QUESTIONS["budget"],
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
