"""Stage 4: Deterministic V1 content selection, safety guardrails, and instructor overrides."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from pathlib import PurePosixPath
from typing import Any

from bs4 import BeautifulSoup, Tag
from markdownify import markdownify as html_to_markdown

from cognita.ingestion.canvas.classifier import ContentClassifier, NoOpClassifier
from cognita.ingestion.canvas.models import (
    ClassificationInput,
    ClassificationSignal,
    CourseCatalog,
    CourseGraph,
    DeduplicatedAssetGroup,
    DiagnosticEvent,
    DiagnosticSeverity,
    EdgeType,
    EmbeddedVisualRef,
    ExternalLinkRecord,
    FileVisibilityMetadata,
    OverrideEntry,
    OverrideManifest,
    ProvenanceRef,
    ReachabilityTier,
    ResourceType,
    ReviewQueueItem,
    RubricRecord,
    SelectedCanvasNativeUnit,
    SelectedStagedFileUnit,
    SelectionDecision,
    SelectionDisposition,
    SelectionPolicy,
    SelectionResult,
    SelectionSummary,
    VisualClassificationHint,
)

_ACTIVE_TIERS = frozenset(
    {
        ReachabilityTier.TIER_0_ROOT,
        ReachabilityTier.TIER_1_DIRECT,
        ReachabilityTier.TIER_2_TRANSITIVE,
    }
)

_IMAGE_EXTENSIONS = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".tif", ".tiff", ".ico"}
)
_NOTEBOOK_EXTENSIONS = frozenset({".ipynb"})
_TABULAR_EXTENSIONS = frozenset({".csv", ".tsv", ".xlsx", ".xls"})
_ARCHIVE_EXTENSIONS = frozenset({".zip", ".tar", ".gz", ".tgz", ".7z", ".rar"})

# Unambiguous solution / answer-key indicators (token-boundary matched)
_SOLUTION_TOKEN_RE = re.compile(
    r"(?:^|[_\-\s/.])(key|keys|answer|answers|answerkey|solution|solutions|soln|completed)(?:$|[_\-\s/.])",
    re.IGNORECASE,
)

# Unambiguous exam / quiz indicators on files (avoids false positives like "Final Report" or "Testing")
_EXAM_QUIZ_TOKEN_RE = re.compile(
    r"(?:^|[_\-\s/.])(exam|exams|midterm|midterms|quiz|quizzes|quiz\d+|final[_\-\s]*exam|final[_\-\s]*\d{4}|test[_\-\s]*key)(?:$|[_\-\s/.])",
    re.IGNORECASE,
)

_RESTRICTED_FOLDER_SEGMENTS = frozenset(
    {"exam", "exams", "quiz", "quizzes", "midterm", "midterms", "finals", "solutions", "answers", "keys"}
)

_COURSE_CODE_RE = re.compile(r"\b([A-Za-z]{2,6})[\s_\-]?(\d{3,4})\b")
_YEAR_RE = re.compile(r"(?<!\d)(20\d{2})(?!\d)")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _extract_course_code_pair(course_code: str | None) -> tuple[str, str] | None:
    if not course_code:
        return None
    m = _COURSE_CODE_RE.search(course_code)
    if not m:
        return None
    return m.group(1).upper(), m.group(2)


def _extract_course_start_year(start_at: str | None) -> int | None:
    if not start_at:
        return None
    m = _YEAR_RE.search(start_at)
    return int(m.group(1)) if m else None


def _has_stale_course_or_term_signal(
    texts: list[str],
    course_pair: tuple[str, str] | None,
    start_year: int | None,
) -> bool:
    """Detect dynamic course-number drift (same dept, different number) or prior-year drift."""
    combined = " ".join(texts)
    if course_pair:
        dept, num = course_pair
        for m in _COURSE_CODE_RE.finditer(combined):
            if m.group(1).upper() == dept and m.group(2) != num:
                return True
    if start_year is not None:
        for m in _YEAR_RE.finditer(combined):
            year = int(m.group(1))
            if 2000 <= year <= start_year - 2:
                return True
    return False


def _matches_restricted_pattern(path_or_text: str) -> str | None:
    """Return a reason string if a path segment, filename, or anchor signals a restricted asset."""
    parts = PurePosixPath(path_or_text).parts
    for seg in parts[:-1]:
        if seg.strip().lower() in _RESTRICTED_FOLDER_SEGMENTS:
            return f"restricted_folder:{seg}"
    if _SOLUTION_TOKEN_RE.search(path_or_text):
        return "solution_or_answer_key_token"
    if _EXAM_QUIZ_TOKEN_RE.search(path_or_text):
        return "exam_or_quiz_token"
    return None


def _infer_document_role(group: DeduplicatedAssetGroup, is_restricted: bool) -> str:
    if is_restricted:
        combined = " ".join(group.alias_archive_relpaths)
        if _SOLUTION_TOKEN_RE.search(combined):
            return "solution_or_answer_key"
        return "quiz_or_exam"

    ext = group.extension.lower()
    if ext == ".pptx":
        return "lecture_slides"
    if ext in (".doc", ".docx"):
        return "word_document"
    if ext == ".pdf":
        combined = " ".join(
            [
                *group.alias_archive_relpaths,
                *(p.anchor_text or "" for p in group.provenance),
                *(p.section_heading or "" for p in group.provenance),
            ]
        ).lower()
        if "syllabus" in combined:
            return "syllabus"
        if any(k in combined for k in ("lecture", "week ", "week_", "session", "slide")):
            return "lecture_slides"
        if any(k in combined for k in ("project", "rubric", "setup", "guide")):
            return "course_handout"
        return "textbook_or_reading"
    return "out_of_scope"


def _strip_html_to_plain_excerpt(raw_html: str, limit: int = 1200) -> str:
    if not raw_html:
        return ""
    text = BeautifulSoup(raw_html, "lxml").get_text(" ", strip=True)
    return text[:limit]


def _render_rubric_markdown(rubric: RubricRecord) -> str:
    lines = [f"### Rubric: {rubric.title} ({rubric.points_possible:g} pts)"]
    for crit in rubric.criteria:
        desc = crit.description
        if crit.long_description:
            desc = f"{desc} — {crit.long_description}"
        lines.append(f"- **{desc}** ({crit.points:g} pts)")
        for rating in crit.ratings:
            rline = f"  - {rating.description} ({rating.points:g} pts)"
            if rating.long_description:
                rline = f"{rline}: {rating.long_description}"
            lines.append(rline)
    return "\n".join(lines)


def _neutralize_html_and_render_markdown(
    sanitized_html: str,
    *,
    included_asset_ids: set[str],
    included_unit_ids: set[str],
    unapproved_restricted_asset_ids: set[str],
    unapproved_restricted_unit_ids: set[str],
    preserved_visual_asset_ids: set[str],
    preserve_visuals: bool,
    extra_markdown_sections: list[str] | None = None,
) -> tuple[str, str]:
    """Remove restricted/excluded references from HTML and render clean Markdown."""
    if not sanitized_html.strip():
        md = "\n\n".join(s for s in (extra_markdown_sections or []) if s.strip())
        return "", md

    soup = BeautifulSoup(sanitized_html, "lxml")

    # Neutralize links pointing to unapproved restricted OR excluded/non-included targets
    for a_tag in list(soup.find_all("a")):
        if not isinstance(a_tag, Tag):
            continue
        href = a_tag.get("href")
        if not isinstance(href, str):
            continue
        if href.startswith("cognita://asset/"):
            aid = href[len("cognita://asset/") :]
            if aid in unapproved_restricted_asset_ids:
                a_tag.attrs.pop("href", None)
                a_tag["data-blocked-restricted"] = "true"
            elif aid not in included_asset_ids and aid not in preserved_visual_asset_ids:
                a_tag.attrs.pop("href", None)
                a_tag["data-excluded-target"] = "true"
        elif href.startswith("cognita://node/"):
            nid = href[len("cognita://node/") :]
            if nid in unapproved_restricted_unit_ids:
                a_tag.attrs.pop("href", None)
                a_tag["data-blocked-restricted"] = "true"
            elif nid not in included_unit_ids:
                a_tag.attrs.pop("href", None)
                a_tag["data-excluded-target"] = "true"

    # Remove restricted images and decorative banners; keep preserved educational visuals
    for img_tag in list(soup.find_all("img")):
        if not isinstance(img_tag, Tag):
            continue
        src = img_tag.get("src")
        if not isinstance(src, str):
            continue
        if src.startswith("cognita://asset/"):
            aid = src[len("cognita://asset/") :]
            if (
                aid in unapproved_restricted_asset_ids
                or (not preserve_visuals)
                or (aid not in preserved_visual_asset_ids)
            ):
                img_tag.decompose()

    body = soup.find("body")
    final_html = body.decode_contents() if body is not None else str(soup)

    markdown = html_to_markdown(final_html, heading_style="ATX", bullets="-")
    # Collapse excessive blank lines
    markdown = re.sub(r"\n{3,}", "\n\n", markdown).strip()

    if extra_markdown_sections:
        additions = "\n\n".join(s.strip() for s in extra_markdown_sections if s.strip())
        if additions:
            markdown = f"{markdown}\n\n{additions}" if markdown else additions

    return final_html, markdown


def _build_override_template(
    *,
    target_id: str,
    content_sha256: str,
    is_restricted: bool,
) -> dict[str, Any]:
    return {
        "target_id": target_id,
        "content_sha256": content_sha256,
        "action": "approve",
        "approved_by": "<instructor_id>",
        "approved_at": "<iso_8601_timestamp>",
        "rationale": "<reason_for_approval>",
        "explicit_restricted_approval": is_restricted,
    }


def select_course_content(
    graph: CourseGraph,
    catalog: CourseCatalog,
    *,
    policy: SelectionPolicy | None = None,
    overrides: OverrideManifest | None = None,
    classifier: ContentClassifier | None = None,
) -> SelectionResult:
    """Apply deterministic V1 scope, fail-closed safety guardrails, and instructor overrides."""
    pol = policy or SelectionPolicy()
    clf: ContentClassifier = classifier or NoOpClassifier()
    use_classifier = not isinstance(clf, NoOpClassifier)
    diagnostics: list[DiagnosticEvent] = []

    allowed_doc_exts = frozenset(e.lower() for e in pol.allowed_document_extensions)
    course_pair = _extract_course_code_pair(catalog.course_identity.course_code)
    start_year = _extract_course_start_year(catalog.course_identity.start_at)

    # Precompute sibling-version active sets so superseded unlinked copies can be annotated clearly
    active_file_nids = {
        nid
        for nid, tier in graph.reachability.items()
        if nid.startswith("file:") and tier in _ACTIVE_TIERS
    }
    sibling_neighbors: dict[str, set[str]] = defaultdict(set)
    for edge in graph.edges:
        if edge.edge_type == EdgeType.SIBLING_VERSION:
            sibling_neighbors[edge.source_id].add(edge.target_id)
            sibling_neighbors[edge.target_id].add(edge.source_id)

    # Map quiz-linked file_nids so any file referenced by a quiz is tainted as restricted
    quiz_linked_file_nids: set[str] = {
        edge.target_id
        for edge in graph.edges
        if edge.source_id.startswith("quiz:") and edge.target_id.startswith("file:")
    }

    # Precompute module provenance for Canvas-native nodes
    module_provenance_by_node: dict[str, list[ProvenanceRef]] = defaultdict(list)
    for mod in catalog.modules:
        for item in mod.items:
            if not item.identifierref:
                continue
            for prefix in ("wiki", "assignment", "quiz", "discussion", "announcement"):
                nid = f"{prefix}:{item.identifierref}"
                if nid in graph.nodes:
                    module_provenance_by_node[nid].append(
                        ProvenanceRef(
                            module_id=mod.identifier,
                            module_title=mod.title,
                            module_position=mod.position,
                            parent_resource_id=f"module:{mod.identifier}",
                            parent_resource_type=ResourceType.MODULE,
                            parent_title=mod.title,
                            anchor_text=item.title,
                            edge_type=EdgeType.MODULE_INCLUDES,
                        )
                    )
                    break

    # Also gather incoming link provenance for non-file nodes (e.g., linked unmoduled pages/assignments)
    for edge in graph.edges:
        if edge.is_empty_anchor:
            continue
        if edge.edge_type in (
            EdgeType.LINKS_TO_PAGE,
            EdgeType.LINKS_TO_ASSIGNMENT,
            EdgeType.LINKS_TO_QUIZ,
            EdgeType.FRONT_PAGE,
        ):
            src = graph.nodes.get(edge.source_id)
            if src is None:
                continue
            module_provenance_by_node[edge.target_id].append(
                ProvenanceRef(
                    parent_resource_id=edge.source_id,
                    parent_resource_type=src.resource_type,
                    parent_title=src.title,
                    section_heading=edge.nearest_heading,
                    anchor_text=edge.anchor_text,
                    edge_type=edge.edge_type,
                )
            )

    decisions: dict[str, SelectionDecision] = {}

    def _run_optional_classifier(
        *,
        target_id: str,
        resource_type: ResourceType,
        title: str,
        tier: ReachabilityTier,
        archive_relpath: str | None = None,
        extension: str | None = None,
        mime_type: str | None = None,
        provenance: tuple[ProvenanceRef, ...] = (),
        excerpt: str | None = None,
    ) -> ClassificationSignal | None:
        if not use_classifier:
            return None
        try:
            return clf.classify(
                ClassificationInput(
                    resource_id=target_id,
                    resource_type=resource_type,
                    title=title,
                    archive_relpath=archive_relpath,
                    extension=extension,
                    mime_type=mime_type,
                    reachability_tier=tier,
                    parent_titles=tuple(dict.fromkeys(p.parent_title for p in provenance)),
                    anchor_texts=tuple(
                        dict.fromkeys(p.anchor_text for p in provenance if p.anchor_text)
                    ),
                    section_headings=tuple(
                        dict.fromkeys(p.section_heading for p in provenance if p.section_heading)
                    ),
                    sanitized_excerpt=excerpt[:2000] if excerpt else None,
                )
            )
        except Exception as exc:
            diagnostics.append(
                DiagnosticEvent(
                    stage="selection",
                    severity=DiagnosticSeverity.WARNING,
                    code="CLASSIFIER_ERROR",
                    message=f"Optional classifier failed for {target_id}: {type(exc).__name__}: {exc}",
                    resource_id=target_id,
                )
            )
            return None

    # ------------------------------------------------------------------
    # 1. Evaluate all deduplicated FileAsset groups (duplicate-alias taint propagation)
    # ------------------------------------------------------------------
    for asset_id, group in sorted(graph.asset_groups.items()):
        canonical_fa = catalog.file_assets[group.canonical_file_resource_id]
        ext = group.extension.lower()
        mime = group.mime_type.lower()
        tier = group.reachability_tier

        reason_codes: list[str] = []
        rule_trace: list[str] = []
        restricted_hits: list[str] = []

        # Inspect EVERY duplicate alias, display name, nested zip peek, and inbound provenance
        for fid in group.member_file_resource_ids:
            fa = catalog.file_assets[fid]
            if f"file:{fid}" in quiz_linked_file_nids:
                restricted_hits.append(f"linked_from_quiz:{fid}")
            if hit := _matches_restricted_pattern(fa.archive_relpath):
                restricted_hits.append(f"{hit}@{fa.archive_relpath}")
            if fa.visibility.display_name:
                if hit := _matches_restricted_pattern(fa.visibility.display_name):
                    restricted_hits.append(f"{hit}@display_name:{fa.visibility.display_name}")
            if fa.staged_file.nested_archive and fa.staged_file.nested_archive.contains_safety_keywords:
                restricted_hits.append(f"nested_zip_safety_keywords@{fa.archive_relpath}")

        for prov in group.provenance:
            if prov.anchor_text:
                if hit := _matches_restricted_pattern(prov.anchor_text):
                    restricted_hits.append(f"{hit}@anchor:{prov.anchor_text}")

        is_restricted = bool(restricted_hits)
        if is_restricted:
            rule_trace.append(f"L1_TAINT_CHECK: restricted ({', '.join(restricted_hits[:5])})")

        # Classify V1 modality
        is_image = ext in _IMAGE_EXTENSIONS or mime.startswith("image/")
        is_notebook = ext in _NOTEBOOK_EXTENSIONS
        is_tabular = ext in _TABULAR_EXTENSIONS
        is_archive = ext in _ARCHIVE_EXTENSIONS
        is_allowed_doc = ext in allowed_doc_exts

        inferred_role = _infer_document_role(group, is_restricted)
        disposition: SelectionDisposition
        effective_included = False
        out_of_v1_scope = False

        if is_image and not pol.include_standalone_images:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            out_of_v1_scope = True
            reason_codes.append("OUT_OF_SCOPE_STANDALONE_IMAGE")
            rule_trace.append("L1_V1_SCOPE: standalone images excluded as top-level documents")
            if is_restricted:
                reason_codes.append("SAFETY_RESTRICTED_IMAGE")
        elif is_notebook and not pol.include_notebooks:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            out_of_v1_scope = True
            reason_codes.append("OUT_OF_SCOPE_NOTEBOOK")
            rule_trace.append("L1_V1_SCOPE: notebooks (.ipynb) excluded in V1")
            if is_restricted:
                reason_codes.append("SAFETY_RESTRICTED_SOLUTION_OR_ASSESSMENT")
        elif is_tabular and not pol.include_tabular:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            out_of_v1_scope = True
            reason_codes.append("OUT_OF_SCOPE_TABULAR")
            rule_trace.append("L1_V1_SCOPE: tabular datasets (.csv/.xlsx) excluded in V1")
            if is_restricted:
                reason_codes.append("SAFETY_RESTRICTED_SOLUTION_OR_ASSESSMENT")
        elif is_archive and not pol.include_archives:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            out_of_v1_scope = True
            reason_codes.append("OUT_OF_SCOPE_ARCHIVE")
            rule_trace.append("L1_V1_SCOPE: nested archives (.zip) excluded in V1")
            if is_restricted:
                reason_codes.append("SAFETY_RESTRICTED_SOLUTION_OR_ASSESSMENT")
        elif not is_allowed_doc:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            out_of_v1_scope = True
            reason_codes.append("OUT_OF_SCOPE_EXTENSION")
            rule_trace.append(f"L1_V1_SCOPE: extension {ext or '<none>'} not in V1 document scope")
            if is_restricted:
                reason_codes.append("SAFETY_RESTRICTED_SOLUTION_OR_ASSESSMENT")
        elif is_restricted:
            # Restricted instructional documents (exams, quizzes, answer keys/solutions) ALWAYS require approval
            disposition = SelectionDisposition.NEEDS_REVIEW
            reason_codes.append("REQUIRES_APPROVAL_EXAM_OR_SOLUTION")
            rule_trace.append("L1_SAFETY: exam/quiz/solution document requires explicit instructor approval")
        elif tier == ReachabilityTier.TIER_5_UNPUBLISHED:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            reason_codes.append("UNPUBLISHED_ONLY_FILE")
            rule_trace.append("L1_LIFECYCLE: file reachable only from unpublished pages")
        elif tier in _ACTIVE_TIERS:
            disposition = SelectionDisposition.AUTO_INCLUDE
            effective_included = True
            reason_codes.append("ACTIVE_LINKED_INSTRUCTIONAL_DOC")
            rule_trace.append(f"L2_SCOPE: active {tier.value} V1 document ({ext})")
        else:
            # TIER_4_ORPHAN_FILE (or TIER_3): ambiguous unlinked instructional doc -> flag for review
            if pol.flag_ambiguous_unlinked_docs_for_review:
                disposition = SelectionDisposition.NEEDS_REVIEW
                reason_codes.append("AMBIGUOUS_UNLINKED_INSTRUCTIONAL_DOC")
                rule_trace.append(
                    f"L2_REVIEW: unlinked instructional document ({ext}) flagged for instructor review"
                )
            else:
                disposition = SelectionDisposition.AUTO_EXCLUDE
                reason_codes.append("UNLINKED_ORPHAN_FILE")
                rule_trace.append("L2_SCOPE: unlinked orphan file excluded by policy")

            # Attach helpful soft advisory signals for instructor triage
            if graph.course_layout_profile == "files_only":
                reason_codes.append("FILES_ONLY_COURSE_LAYOUT")
            if _has_stale_course_or_term_signal(
                list(group.alias_archive_relpaths), course_pair, start_year
            ):
                reason_codes.append("STALE_COURSE_OR_TERM_SIGNAL")
            has_active_sibling = any(
                any(nb in active_file_nids for nb in sibling_neighbors.get(f"file:{fid}", ()))
                for fid in group.member_file_resource_ids
            )
            if has_active_sibling:
                reason_codes.append("SUPERSEDED_SIBLING_COPY")

        # Optional pluggable AI classifier (advisory only; can escalate, never weaken Layer 1 safety)
        clf_signal: ClassificationSignal | None = None
        if not out_of_v1_scope and disposition != SelectionDisposition.AUTO_EXCLUDE:
            clf_signal = _run_optional_classifier(
                target_id=asset_id,
                resource_type=ResourceType.FILE_ASSET,
                title=canonical_fa.visibility.display_name
                or PurePosixPath(group.canonical_archive_relpath).name,
                tier=tier,
                archive_relpath=group.canonical_archive_relpath,
                extension=ext,
                mime_type=group.mime_type,
                provenance=group.provenance,
            )
            if (
                clf_signal is not None
                and clf_signal.is_assessment_or_solution is True
                and clf_signal.confidence >= pol.classifier_escalation_confidence
            ):
                is_restricted = True
                disposition = SelectionDisposition.NEEDS_REVIEW
                effective_included = False
                reason_codes.append("CLASSIFIER_FLAGGED_ASSESSMENT_OR_SOLUTION")
                rule_trace.append(
                    f"L2_CLASSIFIER: escalated to NEEDS_REVIEW by {clf_signal.provider} "
                    f"(confidence={clf_signal.confidence:.2f})"
                )

        decisions[asset_id] = SelectionDecision(
            target_id=asset_id,
            resource_type=ResourceType.FILE_ASSET,
            title=canonical_fa.visibility.display_name
            or PurePosixPath(group.canonical_archive_relpath).name,
            disposition=disposition,
            effective_included=effective_included,
            is_restricted=is_restricted,
            reason_codes=tuple(dict.fromkeys(reason_codes)),
            rule_trace=tuple(rule_trace),
            inferred_role=inferred_role,
            content_sha256=group.sha256,
            reachability_tier=tier,
            classifier_signal=clf_signal,
            metadata={
                "out_of_v1_scope": out_of_v1_scope,
                "extension": ext,
                "mime_type": group.mime_type,
                "canonical_archive_relpath": group.canonical_archive_relpath,
                "alias_count": len(group.alias_archive_relpaths),
                "restricted_hits": restricted_hits,
            },
        )

    # ------------------------------------------------------------------
    # 2. Evaluate Canvas pages (wiki_page)
    # ------------------------------------------------------------------
    for wid, page in sorted(catalog.wiki_pages.items()):
        nid = f"wiki:{wid}"
        tier = graph.reachability.get(nid, ReachabilityTier.TIER_3_UNLINKED_ACTIVE)
        sanitized = graph.sanitized_html_by_resource.get(nid, "")
        content_hash = _sha256_text(f"{page.title}\n{sanitized}")

        reason_codes = []
        rule_trace = []
        effective_included = False
        out_of_v1_scope = not pol.include_canvas_pages

        if not pol.include_canvas_pages:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            reason_codes.append("OUT_OF_SCOPE_CANVAS_PAGE")
            rule_trace.append("L1_V1_SCOPE: Canvas pages disabled by policy")
        elif tier == ReachabilityTier.TIER_5_UNPUBLISHED:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            reason_codes.append("UNPUBLISHED_WIKI_PAGE")
            rule_trace.append("L1_LIFECYCLE: wiki page workflow_state is unpublished")
        elif tier in _ACTIVE_TIERS:
            disposition = SelectionDisposition.AUTO_INCLUDE
            effective_included = True
            reason_codes.append("ACTIVE_CANVAS_PAGE")
            rule_trace.append(f"L2_SCOPE: active Canvas page ({tier.value})")
        else:
            disposition = SelectionDisposition.NEEDS_REVIEW
            reason_codes.append("AMBIGUOUS_UNLINKED_CANVAS_PAGE")
            rule_trace.append("L2_REVIEW: active wiki page is not reachable from modules/front page")

        clf_signal = None
        if disposition != SelectionDisposition.AUTO_EXCLUDE:
            clf_signal = _run_optional_classifier(
                target_id=nid,
                resource_type=ResourceType.WIKI_PAGE,
                title=page.title,
                tier=tier,
                archive_relpath=page.archive_relpath,
                provenance=tuple(module_provenance_by_node.get(nid, ())),
                excerpt=_strip_html_to_plain_excerpt(sanitized),
            )

        decisions[nid] = SelectionDecision(
            target_id=nid,
            resource_type=ResourceType.WIKI_PAGE,
            title=page.title,
            disposition=disposition,
            effective_included=effective_included,
            is_restricted=False,
            reason_codes=tuple(reason_codes),
            rule_trace=tuple(rule_trace),
            inferred_role="course_page",
            content_sha256=content_hash,
            reachability_tier=tier,
            classifier_signal=clf_signal,
            metadata={"out_of_v1_scope": out_of_v1_scope, "archive_relpath": page.archive_relpath},
        )

    # ------------------------------------------------------------------
    # 3. Evaluate Assignments (assignment instructions)
    # ------------------------------------------------------------------
    for aid, assign in sorted(catalog.assignments.items()):
        nid = f"assignment:{aid}"
        tier = graph.reachability.get(nid, ReachabilityTier.TIER_3_UNLINKED_ACTIVE)
        sanitized = graph.sanitized_html_by_resource.get(nid, "")
        plain_body = _strip_html_to_plain_excerpt(sanitized, limit=2000)
        content_hash = _sha256_text(f"{assign.title}\n{sanitized}")

        is_gradebook_placeholder = (
            (assign.points_possible is None or assign.points_possible == 0.0)
            and assign.submission_types == ("none",)
            and len(plain_body) < 40
        )

        reason_codes = []
        rule_trace = []
        effective_included = False
        out_of_v1_scope = not pol.include_assignments

        if not pol.include_assignments:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            reason_codes.append("OUT_OF_SCOPE_ASSIGNMENT")
            rule_trace.append("L1_V1_SCOPE: assignments disabled by policy")
        elif tier == ReachabilityTier.TIER_5_UNPUBLISHED:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            reason_codes.append("UNPUBLISHED_ASSIGNMENT")
            rule_trace.append("L1_LIFECYCLE: assignment workflow_state is unpublished")
        elif is_gradebook_placeholder:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            reason_codes.append("GRADEBOOK_PLACEHOLDER")
            rule_trace.append("L1_NOISE: 0-point submission_types=none gradebook placeholder")
        elif tier in _ACTIVE_TIERS:
            disposition = SelectionDisposition.AUTO_INCLUDE
            effective_included = True
            reason_codes.append("ACTIVE_ASSIGNMENT_INSTRUCTIONS")
            rule_trace.append(f"L2_SCOPE: published active assignment ({tier.value})")
        else:
            disposition = SelectionDisposition.NEEDS_REVIEW
            reason_codes.append("AMBIGUOUS_UNLINKED_ASSIGNMENT")
            rule_trace.append("L2_REVIEW: published assignment is unlinked from active modules/pages")

        clf_signal = None
        if disposition != SelectionDisposition.AUTO_EXCLUDE:
            clf_signal = _run_optional_classifier(
                target_id=nid,
                resource_type=ResourceType.ASSIGNMENT,
                title=assign.title,
                tier=tier,
                archive_relpath=assign.archive_relpath,
                provenance=tuple(module_provenance_by_node.get(nid, ())),
                excerpt=plain_body,
            )

        decisions[nid] = SelectionDecision(
            target_id=nid,
            resource_type=ResourceType.ASSIGNMENT,
            title=assign.title,
            disposition=disposition,
            effective_included=effective_included,
            is_restricted=False,
            reason_codes=tuple(reason_codes),
            rule_trace=tuple(rule_trace),
            inferred_role="assignment_instructions",
            content_sha256=content_hash,
            reachability_tier=tier,
            classifier_signal=clf_signal,
            metadata={"out_of_v1_scope": out_of_v1_scope, "archive_relpath": assign.archive_relpath},
        )

    # ------------------------------------------------------------------
    # 4. Evaluate Quizzes (ALWAYS restricted; explicit instructor approval required)
    # ------------------------------------------------------------------
    for qid, quiz in sorted(catalog.quizzes.items()):
        nid = f"quiz:{qid}"
        tier = graph.reachability.get(nid, ReachabilityTier.TIER_3_UNLINKED_ACTIVE)
        sanitized = graph.sanitized_html_by_resource.get(nid, "")
        content_hash = _sha256_text(f"{quiz.title}\n{sanitized}\n{quiz.question_count}")

        reason_codes = []
        rule_trace = []
        if tier == ReachabilityTier.TIER_5_UNPUBLISHED:
            disposition = SelectionDisposition.AUTO_EXCLUDE
            reason_codes.append("UNPUBLISHED_QUIZ")
            rule_trace.append("L1_LIFECYCLE: unpublished quiz excluded")
        else:
            disposition = SelectionDisposition.NEEDS_REVIEW
            reason_codes.append("REQUIRES_APPROVAL_QUIZ")
            if quiz.contains_answer_key:
                reason_codes.append("QTI_ANSWER_KEY_STRIPPED")
            if quiz.has_access_code:
                reason_codes.append("QUIZ_ACCESS_CODE_STRIPPED")
            rule_trace.append(
                "L1_SAFETY: quizzes require explicit instructor approval; raw QTI answer keys and access codes are never exposed"
            )

        decisions[nid] = SelectionDecision(
            target_id=nid,
            resource_type=ResourceType.QUIZ,
            title=quiz.title,
            disposition=disposition,
            effective_included=False,
            is_restricted=True,
            reason_codes=tuple(reason_codes),
            rule_trace=tuple(rule_trace),
            inferred_role="quiz_or_exam",
            content_sha256=content_hash,
            reachability_tier=tier,
            metadata={
                "out_of_v1_scope": False,
                "contains_answer_key": quiz.contains_answer_key,
                "has_access_code": quiz.has_access_code,
                "question_count": quiz.question_count,
                "stripped_answer_key_elements": quiz.stripped_answer_key_elements,
            },
        )

    # ------------------------------------------------------------------
    # 5. Evaluate Discussions, Announcements, Rubrics & Calendar Events (excluded in V1)
    # ------------------------------------------------------------------
    for tid, disc in sorted(catalog.discussions.items()):
        is_ann = disc.kind == "announcement"
        nid = f"{'announcement' if is_ann else 'discussion'}:{tid}"
        tier = graph.reachability.get(nid, ReachabilityTier.TIER_3_UNLINKED_ACTIVE)
        sanitized = graph.sanitized_html_by_resource.get(nid, "")
        code = "OUT_OF_SCOPE_ANNOUNCEMENT" if is_ann else "OUT_OF_SCOPE_DISCUSSION"
        decisions[nid] = SelectionDecision(
            target_id=nid,
            resource_type=ResourceType.ANNOUNCEMENT if is_ann else ResourceType.DISCUSSION_TOPIC,
            title=disc.title,
            disposition=SelectionDisposition.AUTO_EXCLUDE,
            effective_included=False,
            is_restricted=False,
            reason_codes=(code,),
            rule_trace=(f"L1_V1_SCOPE: {'announcements' if is_ann else 'discussions'} excluded in V1",),
            inferred_role="out_of_scope",
            content_sha256=_sha256_text(f"{disc.title}\n{sanitized}"),
            reachability_tier=tier,
            metadata={"out_of_v1_scope": True},
        )

    rubrics_on_included_assignments = {
        a.rubric_id
        for aid, a in catalog.assignments.items()
        if a.rubric_id and decisions[f"assignment:{aid}"].effective_included
    }
    for rid, rub in sorted(catalog.rubrics.items()):
        nid = f"rubric:{rid}"
        tier = graph.reachability.get(nid, ReachabilityTier.TIER_3_UNLINKED_ACTIVE)
        if rid in rubrics_on_included_assignments:
            code = "EMBEDDED_IN_ASSIGNMENT_METADATA"
            trace = "L2_SCOPE: rubric criteria merged into parent assignment instructions"
        elif tier in _ACTIVE_TIERS:
            code = "RUBRIC_ONLY_ON_EXCLUDED_PARENT"
            trace = "L1_V1_SCOPE: rubric referenced only by V1-excluded discussion"
        else:
            code = "UNREFERENCED_RUBRIC"
            trace = "L1_NOISE: rubric not referenced by any active assignment"
        decisions[nid] = SelectionDecision(
            target_id=nid,
            resource_type=ResourceType.RUBRIC,
            title=rub.title,
            disposition=SelectionDisposition.AUTO_EXCLUDE,
            effective_included=False,
            is_restricted=False,
            reason_codes=(code,),
            rule_trace=(trace,),
            inferred_role="rubric_metadata",
            content_sha256=_sha256_text(rub.model_dump_json()),
            reachability_tier=tier,
            metadata={"out_of_v1_scope": True},
        )

    for idx, ev in enumerate(catalog.calendar_events):
        nid = f"event:{idx}"
        tier = graph.reachability.get(nid, ReachabilityTier.TIER_3_UNLINKED_ACTIVE)
        sanitized = graph.sanitized_html_by_resource.get(nid, "")
        reasons = ["OUT_OF_SCOPE_CALENDAR_EVENT"]
        if not ev.has_dates:
            reasons.append("DATELESS_CALENDAR_EVENT")
        decisions[nid] = SelectionDecision(
            target_id=nid,
            resource_type=ResourceType.CALENDAR_EVENT,
            title=ev.title or f"Event {idx}",
            disposition=SelectionDisposition.AUTO_EXCLUDE,
            effective_included=False,
            is_restricted=False,
            reason_codes=tuple(reasons),
            rule_trace=("L1_V1_SCOPE: calendar events excluded in V1",),
            inferred_role="out_of_scope",
            content_sha256=_sha256_text(f"{ev.title}\n{sanitized}"),
            reachability_tier=tier,
            metadata={"out_of_v1_scope": True, "has_dates": ev.has_dates},
        )

    # ------------------------------------------------------------------
    # 6. Apply Instructor Overrides (strict hash + restricted approval checks)
    # ------------------------------------------------------------------
    override_applied_count = 0
    override_rejected_count = 0

    if overrides and overrides.overrides:
        for entry in overrides.overrides:
            decisions, applied, rejected = _apply_single_override(
                entry, decisions, pol, diagnostics
            )
            if applied:
                override_applied_count += 1
            if rejected:
                override_rejected_count += 1

    # ------------------------------------------------------------------
    # 7. Build final selected units (blocking restricted references & visuals)
    # ------------------------------------------------------------------
    included_asset_ids = {
        tid
        for tid, dec in decisions.items()
        if tid.startswith("asset:") and dec.effective_included
    }
    unapproved_restricted_asset_ids = {
        tid
        for tid, dec in decisions.items()
        if tid.startswith("asset:") and dec.is_restricted and not dec.effective_included
    }
    included_unit_ids = {
        tid
        for tid, dec in decisions.items()
        if not tid.startswith("asset:") and dec.effective_included
    }
    unapproved_restricted_unit_ids = {
        tid
        for tid, dec in decisions.items()
        if not tid.startswith("asset:") and dec.is_restricted and not dec.effective_included
    }

    # Precompute outgoing links per source node
    outgoing_by_source: dict[str, list[Any]] = defaultdict(list)
    for edge in graph.edges:
        if not edge.is_empty_anchor:
            outgoing_by_source[edge.source_id].append(edge)

    selected_canvas_units: list[SelectedCanvasNativeUnit] = []
    for tid, dec in sorted(decisions.items()):
        if tid.startswith("asset:") or not dec.effective_included:
            continue

        raw_sanitized = graph.sanitized_html_by_resource.get(tid, "")

        # Determine preserved educational visuals (never decorative, never unapproved restricted!)
        raw_visuals = graph.embedded_visuals.get(tid, ())
        preserved_visuals: list[EmbeddedVisualRef] = []
        if pol.preserve_embedded_educational_visuals:
            for vis in raw_visuals:
                if vis.asset_id in unapproved_restricted_asset_ids:
                    diagnostics.append(
                        DiagnosticEvent(
                            stage="selection",
                            severity=DiagnosticSeverity.WARNING,
                            code="BLOCKED_RESTRICTED_EMBEDDED_VISUAL",
                            message=f"Blocked restricted embedded visual {vis.archive_relpath!r} on {tid}.",
                            resource_id=tid,
                            archive_relpath=vis.archive_relpath,
                        )
                    )
                    continue
                if vis.visual_hint == VisualClassificationHint.LIKELY_DECORATIVE:
                    continue
                preserved_visuals.append(vis)

        preserved_visual_aids = {v.asset_id for v in preserved_visuals}

        extra_md: list[str] = []
        structured_meta: dict[str, Any] = {}
        workflow_state = "active"
        canvas_res_id = tid.split(":", 1)[1]

        if tid.startswith("wiki:"):
            page = catalog.wiki_pages[canvas_res_id]
            workflow_state = page.workflow_state
            structured_meta = {
                "slug": page.slug,
                "archive_relpath": page.archive_relpath,
                "is_front_page": page.is_front_page,
            }
        elif tid.startswith("assignment:"):
            assign = catalog.assignments[canvas_res_id]
            workflow_state = assign.workflow_state
            group_obj = (
                catalog.assignment_groups.get(assign.assignment_group_id)
                if assign.assignment_group_id
                else None
            )
            rubric_obj = catalog.rubrics.get(assign.rubric_id) if assign.rubric_id else None
            if rubric_obj is not None:
                extra_md.append(_render_rubric_markdown(rubric_obj))
            structured_meta = {
                "archive_relpath": assign.archive_relpath,
                "points_possible": assign.points_possible,
                "grading_type": assign.grading_type,
                "submission_types": list(assign.submission_types),
                "due_at": assign.due_at,
                "unlock_at": assign.unlock_at,
                "lock_at": assign.lock_at,
                "assignment_group": group_obj.title if group_obj else None,
                "assignment_group_weight": group_obj.group_weight if group_obj else None,
                "rubric": rubric_obj.model_dump(mode="json") if rubric_obj else None,
            }
        elif tid.startswith("quiz:"):
            # Only reachable if an instructor explicitly approved this restricted quiz
            quiz = catalog.quizzes[canvas_res_id]
            workflow_state = quiz.workflow_state
            structured_meta = {
                "quiz_type": quiz.quiz_type,
                "points_possible": quiz.points_possible,
                "due_at": quiz.due_at,
                "question_count": quiz.question_count,
                "question_types": dict(quiz.question_types),
                "answer_keys_stripped": True,
                "access_code_stripped": quiz.has_access_code,
            }

        final_html, normalized_md = _neutralize_html_and_render_markdown(
            raw_sanitized,
            included_asset_ids=included_asset_ids,
            included_unit_ids=included_unit_ids,
            unapproved_restricted_asset_ids=unapproved_restricted_asset_ids,
            unapproved_restricted_unit_ids=unapproved_restricted_unit_ids,
            preserved_visual_asset_ids=preserved_visual_aids,
            preserve_visuals=pol.preserve_embedded_educational_visuals,
            extra_markdown_sections=extra_md,
        )

        # Collect strictly safe linked_asset_ids, linked_unit_ids, and external_links
        linked_assets: list[str] = []
        linked_units: list[str] = []
        ext_links: list[ExternalLinkRecord] = []
        seen_ext: set[str] = set()
        for edge in outgoing_by_source.get(tid, ()):
            if edge.edge_type == EdgeType.LINKS_TO_FILE and edge.target_id.startswith("file:"):
                fid = edge.target_id[len("file:") :]
                aid = graph.file_to_asset_id.get(fid)
                if aid and aid in included_asset_ids and aid not in linked_assets:
                    linked_assets.append(aid)
            elif edge.target_id in included_unit_ids and edge.target_id not in linked_units:
                linked_units.append(edge.target_id)
            elif edge.edge_type == EdgeType.LINKS_EXTERNAL:
                ext_rec = graph.external_links.get(edge.target_id)
                if ext_rec and ext_rec.link_id not in seen_ext:
                    seen_ext.add(ext_rec.link_id)
                    ext_links.append(ext_rec)

        selected_canvas_units.append(
            SelectedCanvasNativeUnit(
                unit_id=tid,
                resource_type=dec.resource_type,
                canvas_resource_id=canvas_res_id,
                title=dec.title,
                workflow_state=workflow_state,
                content_sha256=dec.content_sha256,
                sanitized_html=final_html,
                normalized_markdown=normalized_md,
                structured_metadata=structured_meta,
                linked_asset_ids=tuple(linked_assets),
                linked_unit_ids=tuple(linked_units),
                embedded_visuals=tuple(preserved_visuals),
                external_links=tuple(ext_links),
                provenance=tuple(module_provenance_by_node.get(tid, ())),
                selection=dec,
            )
        )

    selected_staged_files: list[SelectedStagedFileUnit] = []
    for asset_id in sorted(included_asset_ids):
        dec = decisions[asset_id]
        group = graph.asset_groups[asset_id]
        canonical_fa = catalog.file_assets[group.canonical_file_resource_id]
        selected_staged_files.append(
            SelectedStagedFileUnit(
                asset_id=asset_id,
                sha256=group.sha256,
                byte_size=group.byte_size,
                mime_type=group.mime_type,
                extension=group.extension,
                staged_blob_relpath=group.staged_blob_relpath,
                canonical_archive_relpath=group.canonical_archive_relpath,
                alias_archive_relpaths=group.alias_archive_relpaths,
                display_name=dec.title,
                inferred_role=dec.inferred_role,
                visibility_flags=canonical_fa.visibility
                if canonical_fa
                else FileVisibilityMetadata(),
                provenance=group.provenance,
                selection=dec,
            )
        )

    # Build review queue & exclusion audit
    review_queue: list[ReviewQueueItem] = []
    exclusions: list[SelectionDecision] = []

    for tid, dec in sorted(decisions.items()):
        if dec.disposition == SelectionDisposition.NEEDS_REVIEW:
            group = graph.asset_groups.get(tid) if tid.startswith("asset:") else None
            review_queue.append(
                ReviewQueueItem(
                    target_id=tid,
                    resource_type=dec.resource_type,
                    title=dec.title,
                    content_sha256=dec.content_sha256,
                    is_restricted=dec.is_restricted,
                    reachability_tier=dec.reachability_tier,
                    archive_relpath=(
                        group.canonical_archive_relpath
                        if group
                        else dec.metadata.get("archive_relpath")
                    ),
                    alias_archive_relpaths=group.alias_archive_relpaths if group else (),
                    extension=group.extension if group else None,
                    inferred_role=dec.inferred_role,
                    reason_codes=dec.reason_codes,
                    rule_trace=dec.rule_trace,
                    provenance=(
                        group.provenance
                        if group
                        else tuple(module_provenance_by_node.get(tid, ()))
                    ),
                    classifier_signal=dec.classifier_signal,
                    override_template=_build_override_template(
                        target_id=tid,
                        content_sha256=dec.content_sha256,
                        is_restricted=dec.is_restricted,
                    ),
                )
            )
        elif dec.disposition == SelectionDisposition.AUTO_EXCLUDE:
            exclusions.append(dec)

    # Compute summary metrics
    by_type: dict[str, dict[str, int]] = {}
    auto_inc = needs_rev = auto_exc = eff_inc = restricted_cnt = 0
    for dec in decisions.values():
        rt = dec.resource_type.value
        bucket = by_type.setdefault(
            rt, {"auto_include": 0, "needs_review": 0, "auto_exclude": 0, "effective_included": 0}
        )
        bucket[dec.disposition.value] += 1
        if dec.effective_included:
            bucket["effective_included"] += 1
            eff_inc += 1
        if dec.disposition == SelectionDisposition.AUTO_INCLUDE:
            auto_inc += 1
        elif dec.disposition == SelectionDisposition.NEEDS_REVIEW:
            needs_rev += 1
        else:
            auto_exc += 1
        if dec.is_restricted:
            restricted_cnt += 1

    summary = SelectionSummary(
        total_evaluated=len(decisions),
        auto_include_count=auto_inc,
        needs_review_count=needs_rev,
        auto_exclude_count=auto_exc,
        effective_included_count=eff_inc,
        restricted_count=restricted_cnt,
        override_applied_count=override_applied_count,
        override_rejected_count=override_rejected_count,
        counts_by_resource_type=dict(sorted(by_type.items())),
    )

    return SelectionResult(
        policy=pol,
        decisions=decisions,
        selected_canvas_units=tuple(selected_canvas_units),
        selected_staged_files=tuple(selected_staged_files),
        review_queue=tuple(review_queue),
        exclusions=tuple(exclusions),
        summary=summary,
        diagnostics=tuple(diagnostics),
    )


def _apply_single_override(
    entry: OverrideEntry,
    decisions: dict[str, SelectionDecision],
    policy: SelectionPolicy,
    diagnostics: list[DiagnosticEvent],
) -> tuple[dict[str, SelectionDecision], bool, bool]:
    """Validate and apply one instructor override (fail-closed on mismatch or missing approval)."""
    target = decisions.get(entry.target_id)
    if target is None:
        diagnostics.append(
            DiagnosticEvent(
                stage="selection",
                severity=DiagnosticSeverity.WARNING,
                code="OVERRIDE_UNKNOWN_TARGET",
                message=f"Override references unknown target_id {entry.target_id!r}.",
                resource_id=entry.target_id,
            )
        )
        return decisions, False, True

    if entry.content_sha256 != target.content_sha256:
        diagnostics.append(
            DiagnosticEvent(
                stage="selection",
                severity=DiagnosticSeverity.WARNING,
                code="OVERRIDE_HASH_MISMATCH",
                message=(
                    f"Override for {entry.target_id!r} rejected: content_sha256 mismatch "
                    f"(override={entry.content_sha256[:12]}, current={target.content_sha256[:12]})."
                ),
                resource_id=entry.target_id,
            )
        )
        decisions[entry.target_id] = target.model_copy(
            update={
                "override_rejected_reason": "hash_mismatch",
                "rule_trace": (*target.rule_trace, "L3_OVERRIDE_REJECTED: content_sha256 mismatch"),
            }
        )
        return decisions, False, True

    if entry.action == "approve":
        if target.metadata.get("out_of_v1_scope"):
            diagnostics.append(
                DiagnosticEvent(
                    stage="selection",
                    severity=DiagnosticSeverity.WARNING,
                    code="OVERRIDE_REJECTED_OUT_OF_V1_SCOPE",
                    message=f"Override approval rejected for {entry.target_id!r}: resource is outside finalized V1 scope.",
                    resource_id=entry.target_id,
                )
            )
            decisions[entry.target_id] = target.model_copy(
                update={
                    "override_rejected_reason": "out_of_v1_scope",
                    "rule_trace": (
                        *target.rule_trace,
                        "L3_OVERRIDE_REJECTED: out-of-scope V1 modality cannot be approved",
                    ),
                }
            )
            return decisions, False, True

        if (
            target.is_restricted
            and policy.require_explicit_approval_for_restricted
            and not entry.explicit_restricted_approval
        ):
            diagnostics.append(
                DiagnosticEvent(
                    stage="selection",
                    severity=DiagnosticSeverity.WARNING,
                    code="UNAPPROVED_RESTRICTED_OVERRIDE",
                    message=(
                        f"Override approval rejected for restricted resource {entry.target_id!r}: "
                        "explicit_restricted_approval=True is required."
                    ),
                    resource_id=entry.target_id,
                )
            )
            decisions[entry.target_id] = target.model_copy(
                update={
                    "override_rejected_reason": "restricted_requires_explicit_approval",
                    "rule_trace": (
                        *target.rule_trace,
                        "L3_OVERRIDE_REJECTED: explicit_restricted_approval=True required",
                    ),
                }
            )
            return decisions, False, True

        decisions[entry.target_id] = target.model_copy(
            update={
                "disposition": SelectionDisposition.AUTO_INCLUDE,
                "effective_included": True,
                "override_applied": True,
                "override_rejected_reason": None,
                "reason_codes": (*target.reason_codes, "INSTRUCTOR_OVERRIDE_APPROVED"),
                "rule_trace": (
                    *target.rule_trace,
                    f"L3_OVERRIDE_APPROVED: by={entry.approved_by} at={entry.approved_at} ({entry.rationale})",
                ),
            }
        )
        return decisions, True, False

    # action == "exclude"
    decisions[entry.target_id] = target.model_copy(
        update={
            "disposition": SelectionDisposition.AUTO_EXCLUDE,
            "effective_included": False,
            "override_applied": True,
            "override_rejected_reason": None,
            "reason_codes": (*target.reason_codes, "INSTRUCTOR_OVERRIDE_EXCLUDED"),
            "rule_trace": (
                *target.rule_trace,
                f"L3_OVERRIDE_EXCLUDED: by={entry.approved_by} at={entry.approved_at} ({entry.rationale})",
            ),
        }
    )
    return decisions, True, False
