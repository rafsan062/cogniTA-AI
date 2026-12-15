"""Parsers for Canvas wiki pages, assignments, quizzes, discussions, and files."""

from __future__ import annotations

from pathlib import PurePosixPath

from bs4 import BeautifulSoup

from cognita.ingestion.canvas.extractor import (
    read_staged_bytes,
    read_staged_text,
    resolve_staged_file,
)
from cognita.ingestion.canvas.models import (
    AssignmentRecord,
    DiagnosticEvent,
    DiagnosticSeverity,
    DiscussionRecord,
    ExtractionResult,
    FileAssetRecord,
    FileVisibilityMetadata,
    ManifestData,
    ManifestResource,
    QuizRecord,
    WikiPageRecord,
)
from cognita.ingestion.canvas.parsers.course_settings import FilesMetaParsed
from cognita.ingestion.canvas.parsers.xml_utils import (
    SafeXmlParseError,
    child_raw_text,
    child_text,
    find_child,
    find_descendants,
    parse_bool,
    parse_float,
    parse_xml_bytes,
)

_OBJECTIVE_QUESTION_TYPES = frozenset(
    {
        "multiple_choice_question",
        "multiple_answers_question",
        "true_false_question",
        "matching_question",
        "fill_in_multiple_blanks_question",
        "multiple_dropdowns_question",
        "short_answer_question",
        "numerical_question",
        "calculated_question",
    }
)


def parse_wiki_pages(
    extraction: ExtractionResult,
    manifest: ManifestData,
    diagnostics: list[DiagnosticEvent],
) -> dict[str, WikiPageRecord]:
    """Parse ``wiki_content/*.html`` pages using authoritative ``<head><meta>`` tags."""
    pages: dict[str, WikiPageRecord] = {}
    seen_paths: set[str] = set()

    candidates: list[tuple[str | None, str]] = []
    for res in manifest.resources.values():
        if res.resource_type != "webcontent":
            continue
        for fpath in res.files:
            if fpath.startswith("wiki_content/") and fpath.lower().endswith((".html", ".htm")):
                candidates.append((res.identifier, fpath))

    # Fallback: pick up any wiki_content/*.html not listed in manifest
    for relpath in extraction.files:
        if relpath.startswith("wiki_content/") and relpath.lower().endswith((".html", ".htm")):
            candidates.append((None, relpath))

    for manifest_id, relpath in candidates:
        staged = resolve_staged_file(extraction, relpath)
        if staged is None or staged.archive_relpath in seen_paths:
            continue
        seen_paths.add(staged.archive_relpath)

        raw_html = read_staged_text(extraction, staged.archive_relpath)
        soup = BeautifulSoup(raw_html, "lxml")

        meta_map: dict[str, str] = {}
        for meta in soup.find_all("meta"):
            name = meta.get("name")
            content = meta.get("content")
            if isinstance(name, str) and isinstance(content, str):
                meta_map[name.strip().lower()] = content.strip()

        resource_id = meta_map.get("identifier") or manifest_id or PurePosixPath(relpath).stem
        if manifest_id and meta_map.get("identifier") and manifest_id != meta_map["identifier"]:
            diagnostics.append(
                DiagnosticEvent(
                    stage="parsing",
                    severity=DiagnosticSeverity.WARNING,
                    code="WIKI_ID_MISMATCH",
                    message=(
                        f"Manifest resource id {manifest_id!r} differs from HTML meta identifier "
                        f"{meta_map['identifier']!r}; preferring meta identifier."
                    ),
                    resource_id=resource_id,
                    archive_relpath=staged.archive_relpath,
                )
            )

        title_tag = soup.find("title")
        title = title_tag.get_text(strip=True) if title_tag else PurePosixPath(relpath).stem
        workflow_state = meta_map.get("workflow_state", "active")
        is_front_page = parse_bool(meta_map.get("front_page"), False)

        pages[resource_id] = WikiPageRecord(
            resource_id=resource_id,
            archive_relpath=staged.archive_relpath,
            slug=PurePosixPath(staged.archive_relpath).stem,
            title=title,
            workflow_state=workflow_state,
            is_front_page=is_front_page,
            editing_roles=meta_map.get("editing_roles"),
            editor_type=meta_map.get("editor_type"),
            raw_html=raw_html,
        )

    return pages


def parse_assignments(
    extraction: ExtractionResult,
    manifest: ManifestData,
    diagnostics: list[DiagnosticEvent],
) -> dict[str, AssignmentRecord]:
    """Parse Canvas assignment directories (``assignment_settings.xml`` + HTML body)."""
    assignments: dict[str, AssignmentRecord] = {}
    seen_settings: set[str] = set()

    assignment_resources: list[tuple[str, str, str | None]] = []
    for res in manifest.resources.values():
        settings_file = next(
            (f for f in res.files if f.endswith("/assignment_settings.xml")),
            None,
        )
        if not settings_file:
            continue
        html_file = next(
            (f for f in res.files if f.lower().endswith((".html", ".htm"))),
            None,
        )
        assignment_resources.append((res.identifier, settings_file, html_file))

    # Fallback: discover unlisted assignment directories
    for relpath in extraction.files:
        if relpath.endswith("/assignment_settings.xml") and relpath not in {
            s for _, s, _ in assignment_resources
        }:
            parent_dir = PurePosixPath(relpath).parent.as_posix()
            html_sibling = next(
                (
                    p
                    for p in extraction.files
                    if p.startswith(f"{parent_dir}/") and p.lower().endswith((".html", ".htm"))
                ),
                None,
            )
            assignment_resources.append((PurePosixPath(parent_dir).name, relpath, html_sibling))

    for manifest_id, settings_rel, html_rel in assignment_resources:
        staged_settings = resolve_staged_file(extraction, settings_rel)
        if staged_settings is None or staged_settings.archive_relpath in seen_settings:
            continue
        seen_settings.add(staged_settings.archive_relpath)

        try:
            root = parse_xml_bytes(
                read_staged_bytes(extraction, staged_settings.archive_relpath),
                staged_settings.archive_relpath,
            )
        except SafeXmlParseError as exc:
            diagnostics.append(
                DiagnosticEvent(
                    stage="parsing",
                    severity=DiagnosticSeverity.WARNING,
                    code="INVALID_ASSIGNMENT_SETTINGS_XML",
                    message=str(exc),
                    resource_id=manifest_id,
                    archive_relpath=staged_settings.archive_relpath,
                )
            )
            continue

        resource_id = root.attrib.get("identifier", "").strip() or manifest_id
        raw_html = ""
        resolved_html_path = html_rel or ""
        if html_rel and resolve_staged_file(extraction, html_rel) is not None:
            resolved_html_path = resolve_staged_file(extraction, html_rel).archive_relpath  # type: ignore[union-attr]
            raw_html = read_staged_text(extraction, resolved_html_path)

        sub_raw = child_text(root, "submission_types") or ""
        submission_types = tuple(s.strip() for s in sub_raw.split(",") if s.strip())

        assignments[resource_id] = AssignmentRecord(
            resource_id=resource_id,
            archive_relpath=resolved_html_path,
            settings_relpath=staged_settings.archive_relpath,
            title=child_text(root, "title") or resource_id,
            workflow_state=child_text(root, "workflow_state") or "published",
            due_at=child_text(root, "due_at"),
            unlock_at=child_text(root, "unlock_at"),
            lock_at=child_text(root, "lock_at"),
            points_possible=parse_float(child_text(root, "points_possible")),
            grading_type=child_text(root, "grading_type"),
            submission_types=submission_types,
            assignment_group_id=child_text(root, "assignment_group_identifierref"),
            rubric_id=child_text(root, "rubric_identifierref"),
            omit_from_final_grade=parse_bool(child_text(root, "omit_from_final_grade"), False),
            hide_in_gradebook=parse_bool(child_text(root, "hide_in_gradebook"), False),
            raw_html=raw_html,
        )

    return assignments


def _inspect_qti_metadata_safely(
    extraction: ExtractionResult,
    qti_relpath: str,
    quiz_id: str,
    diagnostics: list[DiagnosticEvent],
) -> tuple[int, dict[str, int], bool, int]:
    """Extract only item counts, question types, and answer-key flags from QTI.

    Explicitly strips/ignores ``<resprocessing>``, ``<respcondition>``, and
    ``<itemfeedback>`` so raw answer keys are never stored in memory models.
    """
    try:
        root = parse_xml_bytes(read_staged_bytes(extraction, qti_relpath), qti_relpath)
    except SafeXmlParseError as exc:
        diagnostics.append(
            DiagnosticEvent(
                stage="parsing",
                severity=DiagnosticSeverity.WARNING,
                code="INVALID_QTI_XML",
                message=str(exc),
                resource_id=quiz_id,
                archive_relpath=qti_relpath,
            )
        )
        return 0, {}, False, 0

    items = find_descendants(root, "item")
    qtypes: dict[str, int] = {}
    stripped_answer_elems = 0
    has_answer_key = False

    for item in items:
        qtype = "unknown"
        for field in find_descendants(item, "qtimetadatafield"):
            label = child_text(field, "fieldlabel")
            entry = child_text(field, "fieldentry")
            if label == "question_type" and entry:
                qtype = entry
                break
        qtypes[qtype] = qtypes.get(qtype, 0) + 1
        if qtype in _OBJECTIVE_QUESTION_TYPES:
            has_answer_key = True

        # Count sensitive answer-key blocks without retaining their contents
        resp_conds = find_descendants(item, "respcondition")
        feedbacks = find_descendants(item, "itemfeedback")
        if resp_conds:
            has_answer_key = True
            stripped_answer_elems += len(resp_conds)
        if feedbacks:
            stripped_answer_elems += len(feedbacks)

    return len(items), qtypes, has_answer_key, stripped_answer_elems


def parse_quizzes(
    extraction: ExtractionResult,
    manifest: ManifestData,
    diagnostics: list[DiagnosticEvent],
) -> dict[str, QuizRecord]:
    """Parse quizzes via ``assessment_meta.xml`` and companion QTI files.

    Never stores plaintext ``<access_code>`` or QTI answer-key structures.
    """
    quizzes: dict[str, QuizRecord] = {}
    seen_quiz_ids: set[str] = set()

    # Map quiz resource -> companion meta resource via manifest dependencies
    quiz_pairs: list[tuple[str, str | None, str | None, str | None]] = []
    for res in manifest.resources.values():
        if "assessment" not in res.resource_type and "imsqti" not in res.resource_type:
            continue
        cc_qti = next((f for f in res.files if f.endswith(".xml")), None)
        meta_path: str | None = None
        non_cc_qti: str | None = None
        for dep_id in res.dependencies:
            dep_res: ManifestResource | None = manifest.resources.get(dep_id)
            if dep_res is None:
                continue
            for fpath in dep_res.files:
                if fpath.endswith("/assessment_meta.xml") or fpath == "assessment_meta.xml":
                    meta_path = fpath
                elif fpath.endswith(".xml.qti") or fpath.startswith("non_cc_assessments/"):
                    non_cc_qti = fpath
        quiz_pairs.append((res.identifier, meta_path, non_cc_qti, cc_qti))

    # Fallback: discover any assessment_meta.xml not linked via an imsqti resource
    known_metas = {m for _, m, _, _ in quiz_pairs if m}
    for relpath in extraction.files:
        if relpath.endswith("/assessment_meta.xml") and relpath not in known_metas:
            qid = PurePosixPath(relpath).parent.name
            non_cc = f"non_cc_assessments/{qid}.xml.qti"
            non_cc_resolved = non_cc if resolve_staged_file(extraction, non_cc) else None
            cc_qti = f"{qid}/assessment_qti.xml"
            cc_resolved = cc_qti if resolve_staged_file(extraction, cc_qti) else None
            quiz_pairs.append((qid, relpath, non_cc_resolved, cc_resolved))

    for quiz_id, meta_rel, non_cc_rel, cc_qti_rel in quiz_pairs:
        if quiz_id in seen_quiz_ids:
            continue
        seen_quiz_ids.add(quiz_id)

        title = quiz_id
        workflow_state = "published"
        quiz_type: str | None = None
        points_possible: float | None = None
        due_at: str | None = None
        unlock_at: str | None = None
        lock_at: str | None = None
        assignment_group_id: str | None = None
        available_flag: bool | None = None
        has_access_code = False
        description_html = ""
        resolved_meta: str | None = None

        if meta_rel and resolve_staged_file(extraction, meta_rel) is not None:
            resolved_meta = resolve_staged_file(extraction, meta_rel).archive_relpath  # type: ignore[union-attr]
            try:
                root = parse_xml_bytes(read_staged_bytes(extraction, resolved_meta), resolved_meta)
                title = child_text(root, "title") or title
                quiz_type = child_text(root, "quiz_type")
                points_possible = parse_float(child_text(root, "points_possible"))
                due_at = child_text(root, "due_at")
                unlock_at = child_text(root, "unlock_at")
                lock_at = child_text(root, "lock_at")
                description_html = child_raw_text(root, "description")
                avail_raw = child_text(root, "available")
                available_flag = parse_bool(avail_raw) if avail_raw is not None else None

                # Strip access_code immediately—only retain a boolean indicator
                if child_text(root, "access_code") is not None:
                    has_access_code = True
                    diagnostics.append(
                        DiagnosticEvent(
                            stage="parsing",
                            severity=DiagnosticSeverity.INFO,
                            code="STRIPPED_QUIZ_ACCESS_CODE",
                            message=f"Stripped plaintext access_code from quiz {title!r}.",
                            resource_id=quiz_id,
                            archive_relpath=resolved_meta,
                        )
                    )

                # Authoritative publication state & gradebook group come from nested <assignment>
                nested_assign = find_child(root, "assignment")
                if nested_assign is not None:
                    workflow_state = child_text(nested_assign, "workflow_state") or workflow_state
                    assignment_group_id = child_text(nested_assign, "assignment_group_identifierref")
                    if points_possible is None:
                        points_possible = parse_float(child_text(nested_assign, "points_possible"))
            except SafeXmlParseError as exc:
                diagnostics.append(
                    DiagnosticEvent(
                        stage="parsing",
                        severity=DiagnosticSeverity.WARNING,
                        code="INVALID_ASSESSMENT_META_XML",
                        message=str(exc),
                        resource_id=quiz_id,
                        archive_relpath=resolved_meta,
                    )
                )

        # Prefer non-CC Canvas QTI; fall back to CC QTI if non-empty
        qti_used: str | None = None
        question_count = 0
        question_types: dict[str, int] = {}
        contains_answer_key = False
        stripped_elems = 0

        for candidate_qti in (non_cc_rel, cc_qti_rel):
            if not candidate_qti:
                continue
            staged_qti = resolve_staged_file(extraction, candidate_qti)
            if staged_qti is None:
                continue
            cnt, qtypes, has_key, stripped = _inspect_qti_metadata_safely(
                extraction, staged_qti.archive_relpath, quiz_id, diagnostics
            )
            if cnt > 0 or qti_used is None:
                qti_used = staged_qti.archive_relpath
                question_count = cnt
                question_types = qtypes
                contains_answer_key = has_key
                stripped_elems = stripped
            if cnt > 0:
                break

        quizzes[quiz_id] = QuizRecord(
            resource_id=quiz_id,
            meta_relpath=resolved_meta,
            qti_relpath=qti_used,
            title=title,
            workflow_state=workflow_state,
            quiz_type=quiz_type,
            points_possible=points_possible,
            due_at=due_at,
            unlock_at=unlock_at,
            lock_at=lock_at,
            assignment_group_id=assignment_group_id,
            available_flag=available_flag,
            has_access_code=has_access_code,
            question_count=question_count,
            question_types=question_types,
            contains_answer_key=contains_answer_key,
            description_html=description_html,
            stripped_answer_key_elements=stripped_elems,
        )

    return quizzes


def parse_discussions(
    extraction: ExtractionResult,
    manifest: ManifestData,
    diagnostics: list[DiagnosticEvent],
) -> dict[str, DiscussionRecord]:
    """Parse discussion topics and announcements, preserving all three IDs."""
    discussions: dict[str, DiscussionRecord] = {}

    for res in manifest.resources.values():
        if "imsdt" not in res.resource_type:
            continue
        topic_rel = res.files[0] if res.files else res.href
        if not topic_rel:
            continue
        staged_topic = resolve_staged_file(extraction, topic_rel)
        if staged_topic is None:
            continue

        try:
            topic_root = parse_xml_bytes(
                read_staged_bytes(extraction, staged_topic.archive_relpath),
                staged_topic.archive_relpath,
            )
        except SafeXmlParseError as exc:
            diagnostics.append(
                DiagnosticEvent(
                    stage="parsing",
                    severity=DiagnosticSeverity.WARNING,
                    code="INVALID_TOPIC_XML",
                    message=str(exc),
                    resource_id=res.identifier,
                    archive_relpath=staged_topic.archive_relpath,
                )
            )
            continue

        topic_id = res.identifier
        title = child_text(topic_root, "title") or topic_id
        # ElementTree already decodes XML entities (&lt;p&gt; -> <p>) into valid HTML
        raw_html = child_raw_text(topic_root, "text")

        topic_meta_id: str | None = None
        meta_relpath: str | None = None
        nested_assignment_id: str | None = None
        kind: str = "discussion"
        workflow_state = "active"
        discussion_type: str | None = None
        is_graded = False
        points_possible: float | None = None
        due_at: str | None = None
        assignment_group_id: str | None = None
        rubric_id: str | None = None

        for dep_id in res.dependencies:
            dep_res = manifest.resources.get(dep_id)
            if dep_res is None or not dep_res.files:
                continue
            staged_meta = resolve_staged_file(extraction, dep_res.files[0])
            if staged_meta is None:
                continue
            try:
                meta_root = parse_xml_bytes(
                    read_staged_bytes(extraction, staged_meta.archive_relpath),
                    staged_meta.archive_relpath,
                )
            except SafeXmlParseError as exc:
                diagnostics.append(
                    DiagnosticEvent(
                        stage="parsing",
                        severity=DiagnosticSeverity.WARNING,
                        code="INVALID_TOPIC_META_XML",
                        message=str(exc),
                        resource_id=dep_id,
                        archive_relpath=staged_meta.archive_relpath,
                    )
                )
                continue

            topic_meta_id = meta_root.attrib.get("identifier", "").strip() or dep_id
            meta_relpath = staged_meta.archive_relpath
            if meta_title := child_text(meta_root, "title"):
                title = meta_title
            workflow_state = child_text(meta_root, "workflow_state") or workflow_state
            discussion_type = child_text(meta_root, "discussion_type")
            meta_type = (child_text(meta_root, "type") or "").lower()
            if meta_type == "announcement":
                kind = "announcement"

            nested_assign = find_child(meta_root, "assignment")
            if nested_assign is not None:
                nested_assignment_id = nested_assign.attrib.get("identifier", "").strip() or None
                is_graded = True
                points_possible = parse_float(child_text(nested_assign, "points_possible"))
                due_at = child_text(nested_assign, "due_at")
                assignment_group_id = child_text(nested_assign, "assignment_group_identifierref")
                rubric_id = child_text(nested_assign, "rubric_identifierref")
            break

        discussions[topic_id] = DiscussionRecord(
            topic_id=topic_id,
            topic_meta_id=topic_meta_id,
            nested_assignment_id=nested_assignment_id,
            kind="announcement" if kind == "announcement" else "discussion",
            title=title,
            workflow_state=workflow_state,
            discussion_type=discussion_type,
            is_graded=is_graded,
            points_possible=points_possible,
            due_at=due_at,
            assignment_group_id=assignment_group_id,
            rubric_id=rubric_id,
            archive_relpath=staged_topic.archive_relpath,
            meta_relpath=meta_relpath,
            raw_html=raw_html,
        )

    return discussions


def _is_under_hidden_folder(relpath: str, hidden_folders: set[str]) -> bool:
    """Check if a ``web_resources/<folder>/...`` path lives in a hidden folder."""
    if not hidden_folders or not relpath.startswith("web_resources/"):
        return False
    subpath = relpath[len("web_resources/") :]
    parts = PurePosixPath(subpath).parts
    if len(parts) < 2:
        return False
    for i in range(1, len(parts)):
        prefix = "/".join(parts[:i])
        if prefix in hidden_folders:
            return True
    return False


def parse_file_assets(
    extraction: ExtractionResult,
    manifest: ManifestData,
    files_meta: FilesMetaParsed,
) -> dict[str, FileAssetRecord]:
    """Catalog ``web_resources/**`` files from manifest ``webcontent`` resources."""
    assets: dict[str, FileAssetRecord] = {}
    seen_paths: set[str] = set()

    for res in manifest.resources.values():
        if res.resource_type != "webcontent":
            continue
        for fpath in res.files:
            if not fpath.startswith("web_resources/"):
                continue
            staged = resolve_staged_file(extraction, fpath)
            if staged is None or staged.archive_relpath in seen_paths:
                continue
            seen_paths.add(staged.archive_relpath)

            base_vis = files_meta.file_flags.get(res.identifier)
            folder_hidden = _is_under_hidden_folder(
                staged.archive_relpath, files_meta.hidden_folders
            )
            visibility = FileVisibilityMetadata(
                hidden=base_vis.hidden if base_vis else folder_hidden,
                locked=base_vis.locked if base_vis else False,
                folder_hidden=folder_hidden,
                display_name=base_vis.display_name if base_vis else None,
                category=base_vis.category if base_vis else None,
            )

            assets[res.identifier] = FileAssetRecord(
                resource_id=res.identifier,
                archive_relpath=staged.archive_relpath,
                staged_file=staged,
                visibility=visibility,
            )

    # Also catalog any web_resources/ files present on disk but unlisted in manifest
    for relpath, staged in extraction.files.items():
        if not relpath.startswith("web_resources/") or relpath in seen_paths:
            continue
        synthetic_id = f"unlisted_{staged.sha256[:16]}"
        folder_hidden = _is_under_hidden_folder(relpath, files_meta.hidden_folders)
        assets[synthetic_id] = FileAssetRecord(
            resource_id=synthetic_id,
            archive_relpath=relpath,
            staged_file=staged,
            visibility=FileVisibilityMetadata(
                hidden=folder_hidden,
                folder_hidden=folder_hidden,
            ),
        )

    return assets
