"""Pydantic v2 data contracts for the Canvas ingestion engine (Stages 1–3).

All models are pure data contracts decoupled from document extractors, AI
models, databases, and UI frameworks. Raw quiz answer-key structures and
access credentials are intentionally absent from these schemas.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class FrozenModel(BaseModel):
    """Base immutable Pydantic v2 model with strict JSON-friendly defaults."""

    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------------------------------------------------------------------------
# Shared enums & diagnostics
# ---------------------------------------------------------------------------


class DiagnosticSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class ResourceType(str, Enum):
    COURSE = "course"
    MODULE = "module"
    WIKI_PAGE = "wiki_page"
    ASSIGNMENT = "assignment"
    ASSIGNMENT_GROUP = "assignment_group"
    QUIZ = "quiz"
    DISCUSSION_TOPIC = "discussion_topic"
    ANNOUNCEMENT = "announcement"
    RUBRIC = "rubric"
    FILE_ASSET = "file_asset"
    EXTERNAL_LINK = "external_link"
    CALENDAR_EVENT = "calendar_event"
    UNRESOLVED_REF = "unresolved_ref"


class EdgeType(str, Enum):
    CONTAINS_MODULE = "contains_module"
    MODULE_INCLUDES = "module_includes"
    FRONT_PAGE = "front_page"
    LINKS_TO_PAGE = "links_to_page"
    LINKS_TO_ASSIGNMENT = "links_to_assignment"
    LINKS_TO_QUIZ = "links_to_quiz"
    LINKS_TO_DISCUSSION = "links_to_discussion"
    LINKS_TO_ANNOUNCEMENT = "links_to_announcement"
    LINKS_TO_FILE = "links_to_file"
    EMBEDS_VISUAL = "embeds_visual"
    USES_RUBRIC = "uses_rubric"
    BELONGS_TO_GROUP = "belongs_to_group"
    LINKS_EXTERNAL = "links_external"
    UNRESOLVED_LINK = "unresolved_link"
    SIBLING_VERSION = "sibling_version"


class ReachabilityTier(str, Enum):
    TIER_0_ROOT = "tier_0_root"
    TIER_1_DIRECT = "tier_1_direct"
    TIER_2_TRANSITIVE = "tier_2_transitive"
    TIER_3_UNLINKED_ACTIVE = "tier_3_unlinked_active"
    TIER_4_ORPHAN_FILE = "tier_4_orphan_file"
    TIER_5_UNPUBLISHED = "tier_5_unpublished"


class ExternalLinkCategory(str, Enum):
    VIDEO = "video"
    EXTERNAL_LMS = "external_lms"
    CONFERENCING = "conferencing"
    DOCUMENTATION = "documentation"
    DATASET = "dataset"
    INSTITUTIONAL = "institutional"
    OTHER = "other"


class VisualClassificationHint(str, Enum):
    LIKELY_DECORATIVE = "likely_decorative"
    POTENTIALLY_EDUCATIONAL = "potentially_educational"
    UNKNOWN = "unknown"


class DiagnosticEvent(FrozenModel):
    stage: Literal["extraction", "parsing", "graph", "selection", "export"]
    severity: DiagnosticSeverity
    code: str
    message: str
    resource_id: str | None = None
    archive_relpath: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Stage 1: Safe archive extraction & content-addressed staging
# ---------------------------------------------------------------------------


class ExtractionLimits(FrozenModel):
    """Safety limits guarding against zip bombs and pathological archives."""

    max_total_bytes: int = Field(default=2 * 1024 * 1024 * 1024, gt=0)  # 2 GiB
    max_file_bytes: int = Field(default=250 * 1024 * 1024, gt=0)  # 250 MiB
    max_entries: int = Field(default=10_000, gt=0)
    max_compression_ratio: float = Field(default=100.0, gt=1.0)
    compression_ratio_min_bytes: int = Field(default=10 * 1024 * 1024, ge=0)  # 10 MiB
    nested_zip_max_peek_entries: int = Field(default=5_000, gt=0)


class NestedArchiveSummary(FrozenModel):
    """Read-only central-directory inspection of a nested ZIP (never unpacked)."""

    entry_count: int
    uncompressed_bytes: int
    extensions: tuple[str, ...] = ()
    junk_entry_count: int = 0
    member_names_sample: tuple[str, ...] = ()
    contains_safety_keywords: bool = False
    error: str | None = None


class StagedFileRecord(FrozenModel):
    """Immutable record for one logical file staged by SHA-256."""

    archive_relpath: str
    nfc_relpath: str
    sha256: str
    byte_size: int
    extension: str
    mime_type: str
    staged_blob_relpath: str
    nested_archive: NestedArchiveSummary | None = None


class ExtractionResult(FrozenModel):
    """Output of Stage 1: safe archive extraction and content-addressed staging."""

    source_kind: Literal["zip", "directory"]
    source_path: str
    workspace_dir: str
    blobs_dir: str
    files: dict[str, StagedFileRecord]
    nfc_index: dict[str, str]
    blob_to_paths: dict[str, tuple[str, ...]]
    total_bytes: int
    unique_blob_count: int
    duplicate_file_count: int
    diagnostics: tuple[DiagnosticEvent, ...] = ()


# ---------------------------------------------------------------------------
# Stage 2: Cartridge & Canvas metadata parsing
# ---------------------------------------------------------------------------


class ManifestResource(FrozenModel):
    identifier: str
    resource_type: str
    href: str | None = None
    files: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()


class ManifestOrgItem(FrozenModel):
    identifier: str
    title: str | None = None
    identifierref: str | None = None
    children: tuple[ManifestOrgItem, ...] = ()


class ManifestMetadata(FrozenModel):
    manifest_identifier: str | None = None
    schema_name: str | None = None
    schema_version: str | None = None
    title: str | None = None
    export_date: str | None = None
    copyright_restricted: bool | None = None
    rights_description: str | None = None


class ManifestData(FrozenModel):
    metadata: ManifestMetadata
    organizations: tuple[ManifestOrgItem, ...] = ()
    resources: dict[str, ManifestResource] = Field(default_factory=dict)
    missing_on_disk: tuple[str, ...] = ()
    unlisted_in_manifest: tuple[str, ...] = ()


class CourseIdentity(FrozenModel):
    title: str | None = None
    course_code: str | None = None
    canvas_course_id: str | None = None
    course_resource_id: str | None = None
    canvas_domain: str | None = None
    root_account_id: str | None = None
    root_account_name: str | None = None
    start_at: str | None = None
    conclude_at: str | None = None
    default_view: str | None = None
    license: str | None = None
    rights_description: str | None = None
    is_public: bool = False
    is_public_to_auth_users: bool = False
    conditional_release: bool = False
    export_date: str | None = None
    cartridge_schema_version: str | None = None
    image_url: str | None = None


class ModuleItemRecord(FrozenModel):
    identifier: str
    content_type: str
    workflow_state: str
    title: str
    identifierref: str | None = None
    position: int = 0
    indent: int = 0
    new_tab: bool = False
    external_url: str | None = None


class ModuleRecord(FrozenModel):
    identifier: str
    title: str
    workflow_state: str
    position: int = 0
    locked: bool = False
    unlock_at: str | None = None
    require_sequential_progress: bool = False
    prerequisite_module_ids: tuple[str, ...] = ()
    items: tuple[ModuleItemRecord, ...] = ()


class AssignmentGroupRecord(FrozenModel):
    identifier: str
    title: str
    position: int = 0
    group_weight: float = 0.0


class RubricRatingRecord(FrozenModel):
    description: str
    points: float
    long_description: str | None = None


class RubricCriterionRecord(FrozenModel):
    criterion_id: str
    description: str
    points: float
    long_description: str | None = None
    ratings: tuple[RubricRatingRecord, ...] = ()


class RubricRecord(FrozenModel):
    identifier: str
    title: str
    points_possible: float = 0.0
    is_public: bool = False
    criteria: tuple[RubricCriterionRecord, ...] = ()


class WikiPageRecord(FrozenModel):
    resource_id: str
    archive_relpath: str
    slug: str
    title: str
    workflow_state: str
    is_front_page: bool = False
    editing_roles: str | None = None
    editor_type: str | None = None
    raw_html: str


class AssignmentRecord(FrozenModel):
    resource_id: str
    archive_relpath: str
    settings_relpath: str
    title: str
    workflow_state: str
    due_at: str | None = None
    unlock_at: str | None = None
    lock_at: str | None = None
    points_possible: float | None = None
    grading_type: str | None = None
    submission_types: tuple[str, ...] = ()
    assignment_group_id: str | None = None
    rubric_id: str | None = None
    omit_from_final_grade: bool = False
    hide_in_gradebook: bool = False
    raw_html: str


class QuizRecord(FrozenModel):
    """Parsed quiz metadata. Never exposes access_code or QTI answer keys."""

    resource_id: str
    meta_relpath: str | None = None
    qti_relpath: str | None = None
    title: str
    workflow_state: str
    quiz_type: str | None = None
    points_possible: float | None = None
    due_at: str | None = None
    unlock_at: str | None = None
    lock_at: str | None = None
    assignment_group_id: str | None = None
    available_flag: bool | None = None
    has_access_code: bool = False
    question_count: int = 0
    question_types: dict[str, int] = Field(default_factory=dict)
    contains_answer_key: bool = False
    description_html: str = ""
    stripped_answer_key_elements: int = 0


class DiscussionRecord(FrozenModel):
    topic_id: str
    topic_meta_id: str | None = None
    nested_assignment_id: str | None = None
    kind: Literal["discussion", "announcement"]
    title: str
    workflow_state: str
    discussion_type: str | None = None
    is_graded: bool = False
    points_possible: float | None = None
    due_at: str | None = None
    assignment_group_id: str | None = None
    rubric_id: str | None = None
    archive_relpath: str
    meta_relpath: str | None = None
    raw_html: str


class FileVisibilityMetadata(FrozenModel):
    hidden: bool = False
    locked: bool = False
    folder_hidden: bool = False
    display_name: str | None = None
    category: str | None = None


class FileAssetRecord(FrozenModel):
    resource_id: str
    archive_relpath: str
    staged_file: StagedFileRecord
    visibility: FileVisibilityMetadata = Field(default_factory=FileVisibilityMetadata)


class CalendarEventRecord(FrozenModel):
    title: str
    start_at: str | None = None
    end_at: str | None = None
    has_dates: bool = False
    description_html: str = ""


class CourseCatalog(FrozenModel):
    """Output of Stage 2: complete typed metadata catalog of a Canvas cartridge."""

    course_identity: CourseIdentity
    manifest: ManifestData
    modules: tuple[ModuleRecord, ...] = ()
    assignment_groups: dict[str, AssignmentGroupRecord] = Field(default_factory=dict)
    rubrics: dict[str, RubricRecord] = Field(default_factory=dict)
    wiki_pages: dict[str, WikiPageRecord] = Field(default_factory=dict)
    assignments: dict[str, AssignmentRecord] = Field(default_factory=dict)
    quizzes: dict[str, QuizRecord] = Field(default_factory=dict)
    discussions: dict[str, DiscussionRecord] = Field(default_factory=dict)
    file_assets: dict[str, FileAssetRecord] = Field(default_factory=dict)
    calendar_events: tuple[CalendarEventRecord, ...] = ()
    diagnostics: tuple[DiagnosticEvent, ...] = ()


# ---------------------------------------------------------------------------
# Stage 3: Link resolution, redaction & course graph reconstruction
# ---------------------------------------------------------------------------


class RedactionEvent(FrozenModel):
    source_resource_id: str
    kind: Literal["conferencing_url", "shared_link_token", "sensitive_query_param", "quiz_access_code"]
    field: str
    original_host: str | None = None
    replacement: str


class ExtractedLink(FrozenModel):
    tag: str
    attr: str
    raw_url: str
    normalized_url: str
    anchor_text: str = ""
    title_attr: str | None = None
    alt_attr: str | None = None
    css_classes: tuple[str, ...] = ()
    nearest_heading: str | None = None
    is_empty_anchor: bool = False
    data_api_endpoint: str | None = None
    data_published: str | None = None


class EmbeddedVisualRef(FrozenModel):
    """Preserves embedded educational visuals attached to a Canvas page/assignment."""

    asset_id: str
    file_resource_id: str
    sha256: str
    archive_relpath: str
    staged_blob_relpath: str
    mime_type: str
    alt_text: str | None = None
    title_attr: str | None = None
    nearest_heading: str | None = None
    visual_hint: VisualClassificationHint = VisualClassificationHint.UNKNOWN
    source_resource_id: str


class ExternalLinkRecord(FrozenModel):
    link_id: str
    url: str
    host: str
    category: ExternalLinkCategory
    was_safe_link_unwrapped: bool = False
    was_redacted: bool = False


class UnresolvedReference(FrozenModel):
    ref_id: str
    source_resource_id: str
    raw_url: str
    reason: str
    api_course_id_hint: str | None = None
    anchor_text: str = ""
    candidate_archive_relpath: str | None = None


class ProvenanceRef(FrozenModel):
    module_id: str | None = None
    module_title: str | None = None
    module_position: int | None = None
    parent_resource_id: str
    parent_resource_type: ResourceType
    parent_title: str
    section_heading: str | None = None
    anchor_text: str | None = None
    archive_relpath: str | None = None
    edge_type: EdgeType


class DeduplicatedAssetGroup(FrozenModel):
    """Unique staged file blob (by SHA-256) with merged multi-parent provenance."""

    asset_id: str
    sha256: str
    byte_size: int
    mime_type: str
    extension: str
    staged_blob_relpath: str
    canonical_file_resource_id: str
    canonical_archive_relpath: str
    member_file_resource_ids: tuple[str, ...]
    alias_archive_relpaths: tuple[str, ...]
    reachability_tier: ReachabilityTier
    provenance: tuple[ProvenanceRef, ...] = ()


class GraphNode(FrozenModel):
    node_id: str
    resource_type: ResourceType
    title: str
    workflow_state: str | None = None
    reachability_tier: ReachabilityTier | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(FrozenModel):
    source_id: str
    target_id: str
    edge_type: EdgeType
    is_empty_anchor: bool = False
    anchor_text: str | None = None
    nearest_heading: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class CourseGraph(FrozenModel):
    """Output of Stage 3: reconstructed, redacted, deduplicated resource graph."""

    course_identity: CourseIdentity
    course_layout_profile: Literal["module_driven", "files_only"]
    nodes: dict[str, GraphNode]
    edges: tuple[GraphEdge, ...] = ()
    reachability: dict[str, ReachabilityTier] = Field(default_factory=dict)
    asset_groups: dict[str, DeduplicatedAssetGroup] = Field(default_factory=dict)
    file_to_asset_id: dict[str, str] = Field(default_factory=dict)
    embedded_visuals: dict[str, tuple[EmbeddedVisualRef, ...]] = Field(default_factory=dict)
    external_links: dict[str, ExternalLinkRecord] = Field(default_factory=dict)
    unresolved_refs: tuple[UnresolvedReference, ...] = ()
    redactions: tuple[RedactionEvent, ...] = ()
    sanitized_html_by_resource: dict[str, str] = Field(default_factory=dict)
    diagnostics: tuple[DiagnosticEvent, ...] = ()


# ---------------------------------------------------------------------------
# Pluggable classification contracts (re-exported by classifier.py)
# ---------------------------------------------------------------------------


class ClassificationInput(FrozenModel):
    """Sanitized metadata passed to an optional AI-assisted classifier."""

    resource_id: str
    resource_type: ResourceType
    title: str
    archive_relpath: str | None = None
    extension: str | None = None
    mime_type: str | None = None
    reachability_tier: ReachabilityTier
    parent_titles: tuple[str, ...] = ()
    anchor_texts: tuple[str, ...] = ()
    section_headings: tuple[str, ...] = ()
    sanitized_excerpt: str | None = Field(default=None, max_length=2000)


class ClassificationSignal(FrozenModel):
    """Advisory classification output consumed by Stage 4 selection rules."""

    suggested_role: Literal[
        "lecture_slides",
        "textbook_or_reading",
        "word_document",
        "course_page",
        "assignment_instructions",
        "quiz_or_exam",
        "solution_or_answer_key",
        "educational_visual",
        "decorative_visual",
        "out_of_scope",
        "ambiguous",
    ] = "ambiguous"
    is_educational_visual: bool | None = None
    is_assessment_or_solution: bool | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    rationale: str = ""
    provider: str = "noop"


# ---------------------------------------------------------------------------
# Stage 4: Deterministic V1 content selection & instructor overrides
# ---------------------------------------------------------------------------


class SelectionDisposition(str, Enum):
    AUTO_INCLUDE = "auto_include"
    NEEDS_REVIEW = "needs_review"
    AUTO_EXCLUDE = "auto_exclude"


class SelectionPolicy(FrozenModel):
    """Declarative V1 content selection scope (strictly fail-closed by default)."""

    policy_name: str = "v1_strict_student_scope"
    allowed_document_extensions: tuple[str, ...] = (".pdf", ".pptx", ".doc", ".docx")
    include_canvas_pages: bool = True
    include_assignments: bool = True
    include_discussions: bool = False
    include_announcements: bool = False
    include_standalone_images: bool = False
    include_notebooks: bool = False
    include_tabular: bool = False
    include_archives: bool = False
    include_calendar_events: bool = False
    preserve_embedded_educational_visuals: bool = True
    flag_ambiguous_unlinked_docs_for_review: bool = True
    require_explicit_approval_for_restricted: bool = True
    classifier_escalation_confidence: float = Field(default=0.7, ge=0.0, le=1.0)


class OverrideEntry(FrozenModel):
    """Instructor override keyed by target_id and exact content_sha256."""

    target_id: str = Field(min_length=1)
    content_sha256: str = Field(min_length=8)
    action: Literal["approve", "exclude"]
    approved_by: str = Field(min_length=1)
    approved_at: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    explicit_restricted_approval: bool = False


class OverrideManifest(FrozenModel):
    """UI-agnostic JSON/YAML override contract for Stage 4."""

    schema_version: Literal["1.0"] = "1.0"
    overrides: tuple[OverrideEntry, ...] = ()


class SelectionDecision(FrozenModel):
    """Explainable decision record for a single Canvas unit or deduplicated file asset."""

    target_id: str
    resource_type: ResourceType
    title: str
    disposition: SelectionDisposition
    effective_included: bool
    is_restricted: bool = False
    override_applied: bool = False
    override_rejected_reason: str | None = None
    reason_codes: tuple[str, ...] = ()
    rule_trace: tuple[str, ...] = ()
    inferred_role: str = "other"
    content_sha256: str
    reachability_tier: ReachabilityTier
    classifier_signal: ClassificationSignal | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SelectedCanvasNativeUnit(FrozenModel):
    """Sanitized Canvas-native unit (page, assignment, or approved quiz prompt)."""

    unit_id: str
    handoff_kind: Literal["canvas_native"] = "canvas_native"
    resource_type: ResourceType
    canvas_resource_id: str
    title: str
    workflow_state: str
    content_sha256: str
    sanitized_html: str
    normalized_markdown: str
    structured_metadata: dict[str, Any] = Field(default_factory=dict)
    linked_asset_ids: tuple[str, ...] = ()
    linked_unit_ids: tuple[str, ...] = ()
    embedded_visuals: tuple[EmbeddedVisualRef, ...] = ()
    external_links: tuple[ExternalLinkRecord, ...] = ()
    provenance: tuple[ProvenanceRef, ...] = ()
    selection: SelectionDecision


class SelectedStagedFileUnit(FrozenModel):
    """Immutable staged binary document handed off to downstream document processors."""

    asset_id: str
    handoff_kind: Literal["staged_file"] = "staged_file"
    sha256: str
    byte_size: int
    mime_type: str
    extension: str
    staged_blob_relpath: str
    canonical_archive_relpath: str
    alias_archive_relpaths: tuple[str, ...] = ()
    display_name: str
    inferred_role: str
    visibility_flags: FileVisibilityMetadata
    provenance: tuple[ProvenanceRef, ...] = ()
    selection: SelectionDecision


class ReviewQueueItem(FrozenModel):
    """Actionable item requiring instructor triage (fail-closed until approved)."""

    target_id: str
    resource_type: ResourceType
    title: str
    content_sha256: str
    is_restricted: bool
    reachability_tier: ReachabilityTier
    archive_relpath: str | None = None
    alias_archive_relpaths: tuple[str, ...] = ()
    extension: str | None = None
    inferred_role: str
    reason_codes: tuple[str, ...] = ()
    rule_trace: tuple[str, ...] = ()
    provenance: tuple[ProvenanceRef, ...] = ()
    classifier_signal: ClassificationSignal | None = None
    override_template: dict[str, Any] = Field(default_factory=dict)


class SelectionSummary(FrozenModel):
    """Aggregate selection counts by resource type and disposition."""

    total_evaluated: int
    auto_include_count: int
    needs_review_count: int
    auto_exclude_count: int
    effective_included_count: int
    restricted_count: int
    override_applied_count: int
    override_rejected_count: int
    counts_by_resource_type: dict[str, dict[str, int]] = Field(default_factory=dict)


class SelectionResult(FrozenModel):
    """Output of Stage 4: deterministic selection decisions, selected units, and queues."""

    policy: SelectionPolicy
    decisions: dict[str, SelectionDecision]
    selected_canvas_units: tuple[SelectedCanvasNativeUnit, ...] = ()
    selected_staged_files: tuple[SelectedStagedFileUnit, ...] = ()
    review_queue: tuple[ReviewQueueItem, ...] = ()
    exclusions: tuple[SelectionDecision, ...] = ()
    summary: SelectionSummary
    diagnostics: tuple[DiagnosticEvent, ...] = ()


# ---------------------------------------------------------------------------
# Stage 5: Versioned downstream output manifest & pipeline facade contracts
# ---------------------------------------------------------------------------


class IngestionManifest(FrozenModel):
    """Versioned primary handoff manifest consumed by downstream pipelines."""

    schema_version: Literal["1.0"] = "1.0"
    generated_at: str
    course_identity: CourseIdentity
    course_layout_profile: Literal["module_driven", "files_only"]
    policy: SelectionPolicy
    summary: SelectionSummary
    selected_canvas_units: tuple[SelectedCanvasNativeUnit, ...] = ()
    selected_staged_files: tuple[SelectedStagedFileUnit, ...] = ()
    artifact_files: dict[str, str] = Field(default_factory=dict)


class IngestionRequest(FrozenModel):
    """Public input contract for end-to-end Canvas ingestion."""

    source_path: str
    workspace_dir: str
    policy: SelectionPolicy = Field(default_factory=SelectionPolicy)
    overrides: OverrideManifest | None = None
    extraction_limits: ExtractionLimits = Field(default_factory=ExtractionLimits)


class IngestionOutput(FrozenModel):
    """Public return contract for end-to-end Canvas ingestion."""

    extraction: ExtractionResult
    catalog: CourseCatalog
    graph: CourseGraph
    selection: SelectionResult
    manifest: IngestionManifest
    artifact_paths: dict[str, str] = Field(default_factory=dict)
