"""Parsers for Canvas ``course_settings/*.xml`` metadata files."""

from __future__ import annotations

import html
from dataclasses import dataclass

from cognita.ingestion.canvas.extractor import read_staged_bytes, resolve_staged_file
from cognita.ingestion.canvas.models import (
    AssignmentGroupRecord,
    CalendarEventRecord,
    CourseIdentity,
    DiagnosticEvent,
    DiagnosticSeverity,
    ExtractionResult,
    FileVisibilityMetadata,
    ManifestData,
    ManifestOrgItem,
    ModuleItemRecord,
    ModuleRecord,
    RubricCriterionRecord,
    RubricRatingRecord,
    RubricRecord,
)
from cognita.ingestion.canvas.parsers.xml_utils import (
    SafeXmlParseError,
    child_raw_text,
    child_text,
    find_child,
    iter_children,
    parse_bool,
    parse_float,
    parse_int,
    parse_xml_bytes,
)


@dataclass
class FilesMetaParsed:
    hidden_folders: set[str]
    file_flags: dict[str, FileVisibilityMetadata]


def _find_settings_file(
    extraction: ExtractionResult,
    manifest: ManifestData,
    filename: str,
) -> str | None:
    """Locate a course_settings XML file via manifest first, then path fallback."""
    suffix = f"/{filename}"
    for res in manifest.resources.values():
        for fpath in res.files:
            if fpath == filename or fpath.endswith(suffix):
                staged = resolve_staged_file(extraction, fpath)
                if staged is not None:
                    return staged.archive_relpath
    fallback = resolve_staged_file(extraction, f"course_settings/{filename}")
    return fallback.archive_relpath if fallback is not None else None


def parse_course_identity(
    extraction: ExtractionResult,
    manifest: ManifestData,
    diagnostics: list[DiagnosticEvent],
) -> CourseIdentity:
    """Combine ``context.xml``, ``course_settings.xml``, and manifest LOM."""
    data: dict[str, object] = {
        "title": manifest.metadata.title,
        "export_date": manifest.metadata.export_date,
        "cartridge_schema_version": manifest.metadata.schema_version,
        "rights_description": manifest.metadata.rights_description,
    }

    ctx_path = _find_settings_file(extraction, manifest, "context.xml")
    if ctx_path:
        try:
            root = parse_xml_bytes(read_staged_bytes(extraction, ctx_path), ctx_path)
            data["canvas_course_id"] = child_text(root, "course_id")
            if course_name := child_text(root, "course_name"):
                data["title"] = course_name
            data["root_account_id"] = child_text(root, "root_account_id")
            data["root_account_name"] = child_text(root, "root_account_name")
            data["canvas_domain"] = child_text(root, "canvas_domain")
        except SafeXmlParseError as exc:
            diagnostics.append(
                DiagnosticEvent(
                    stage="parsing",
                    severity=DiagnosticSeverity.WARNING,
                    code="INVALID_CONTEXT_XML",
                    message=str(exc),
                    archive_relpath=ctx_path,
                )
            )

    cs_path = _find_settings_file(extraction, manifest, "course_settings.xml")
    if cs_path:
        try:
            root = parse_xml_bytes(read_staged_bytes(extraction, cs_path), cs_path)
            data["course_resource_id"] = root.attrib.get("identifier")
            if title := child_text(root, "title"):
                data["title"] = title
            data["course_code"] = child_text(root, "course_code")
            data["start_at"] = child_text(root, "start_at")
            data["conclude_at"] = child_text(root, "conclude_at")
            data["default_view"] = child_text(root, "default_view")
            data["license"] = child_text(root, "license")
            data["is_public"] = parse_bool(child_text(root, "is_public"), False)
            data["is_public_to_auth_users"] = parse_bool(
                child_text(root, "is_public_to_auth_users"), False
            )
            data["conditional_release"] = parse_bool(
                child_text(root, "conditional_release"), False
            )
            data["image_url"] = child_text(root, "image_url")
        except SafeXmlParseError as exc:
            diagnostics.append(
                DiagnosticEvent(
                    stage="parsing",
                    severity=DiagnosticSeverity.WARNING,
                    code="INVALID_COURSE_SETTINGS_XML",
                    message=str(exc),
                    archive_relpath=cs_path,
                )
            )

    return CourseIdentity.model_validate(data)


def _modules_from_organizations(orgs: tuple[ManifestOrgItem, ...]) -> tuple[ModuleRecord, ...]:
    """Fallback module outline derived from ``imsmanifest.xml`` organizations."""
    modules: list[ModuleRecord] = []
    # Canvas nests module items under a single LearningModules root item
    candidates: list[ManifestOrgItem] = []
    for top in orgs:
        if top.identifier == "LearningModules" and top.children:
            candidates.extend(top.children)
        else:
            candidates.append(top)

    for pos, mod_item in enumerate(candidates, start=1):
        items: list[ModuleItemRecord] = []
        for ipos, child in enumerate(mod_item.children, start=1):
            items.append(
                ModuleItemRecord(
                    identifier=child.identifier,
                    content_type="Unknown",
                    workflow_state="active",
                    title=child.title or child.identifier,
                    identifierref=child.identifierref,
                    position=ipos,
                )
            )
        modules.append(
            ModuleRecord(
                identifier=mod_item.identifier,
                title=mod_item.title or mod_item.identifier,
                workflow_state="active",
                position=pos,
                items=tuple(items),
            )
        )
    return tuple(modules)


def _collect_org_refs(orgs: tuple[ManifestOrgItem, ...]) -> set[str]:
    refs: set[str] = set()
    stack = list(orgs)
    while stack:
        item = stack.pop()
        if item.identifierref:
            refs.add(item.identifierref)
        stack.extend(item.children)
    return refs


def parse_modules(
    extraction: ExtractionResult,
    manifest: ManifestData,
    diagnostics: list[DiagnosticEvent],
) -> tuple[ModuleRecord, ...]:
    """Parse ``module_meta.xml`` (authoritative) with manifest organization fallback."""
    mod_path = _find_settings_file(extraction, manifest, "module_meta.xml")
    if not mod_path:
        if manifest.organizations:
            diagnostics.append(
                DiagnosticEvent(
                    stage="parsing",
                    severity=DiagnosticSeverity.INFO,
                    code="MODULES_FALLBACK_TO_MANIFEST",
                    message="module_meta.xml absent; fell back to imsmanifest.xml organizations.",
                )
            )
            return _modules_from_organizations(manifest.organizations)
        return ()

    try:
        root = parse_xml_bytes(read_staged_bytes(extraction, mod_path), mod_path)
    except SafeXmlParseError as exc:
        diagnostics.append(
            DiagnosticEvent(
                stage="parsing",
                severity=DiagnosticSeverity.WARNING,
                code="INVALID_MODULE_META_XML",
                message=str(exc),
                archive_relpath=mod_path,
            )
        )
        return _modules_from_organizations(manifest.organizations)

    modules: list[ModuleRecord] = []
    meta_refs: set[str] = set()
    for mod_elem in iter_children(root, "module"):
        mod_id = mod_elem.attrib.get("identifier", "").strip()
        prereqs_elem = find_child(mod_elem, "prerequisites")
        prereq_ids: list[str] = []
        if prereqs_elem is not None:
            for preq in iter_children(prereqs_elem, "prerequisite"):
                if ref := child_text(preq, "identifierref"):
                    prereq_ids.append(ref)

        items_elem = find_child(mod_elem, "items")
        items: list[ModuleItemRecord] = []
        if items_elem is not None:
            for item_elem in iter_children(items_elem, "item"):
                item_ref = child_text(item_elem, "identifierref")
                if item_ref:
                    meta_refs.add(item_ref)
                items.append(
                    ModuleItemRecord(
                        identifier=item_elem.attrib.get("identifier", "").strip(),
                        content_type=child_text(item_elem, "content_type") or "Unknown",
                        workflow_state=child_text(item_elem, "workflow_state") or "active",
                        title=child_text(item_elem, "title") or "",
                        identifierref=item_ref,
                        position=parse_int(child_text(item_elem, "position"), 0),
                        indent=parse_int(child_text(item_elem, "indent"), 0),
                        new_tab=parse_bool(child_text(item_elem, "new_tab"), False),
                        external_url=child_text(item_elem, "url"),
                    )
                )
        items.sort(key=lambda i: (i.position, i.identifier))
        modules.append(
            ModuleRecord(
                identifier=mod_id,
                title=child_text(mod_elem, "title") or mod_id,
                workflow_state=child_text(mod_elem, "workflow_state") or "active",
                position=parse_int(child_text(mod_elem, "position"), 0),
                locked=parse_bool(child_text(mod_elem, "locked"), False),
                unlock_at=child_text(mod_elem, "unlock_at"),
                require_sequential_progress=parse_bool(
                    child_text(mod_elem, "require_sequential_progress"), False
                ),
                prerequisite_module_ids=tuple(prereq_ids),
                items=tuple(items),
            )
        )

    modules.sort(key=lambda m: (m.position, m.identifier))

    org_refs = _collect_org_refs(manifest.organizations)
    if org_refs and org_refs != meta_refs:
        diagnostics.append(
            DiagnosticEvent(
                stage="parsing",
                severity=DiagnosticSeverity.WARNING,
                code="MODULE_MANIFEST_DRIFT",
                message="imsmanifest.xml organizations differ from module_meta.xml; preferring module_meta.xml.",
                details={
                    "only_in_manifest": sorted(org_refs - meta_refs),
                    "only_in_module_meta": sorted(meta_refs - org_refs),
                },
            )
        )

    return tuple(modules)


def parse_assignment_groups(
    extraction: ExtractionResult,
    manifest: ManifestData,
    diagnostics: list[DiagnosticEvent],
) -> dict[str, AssignmentGroupRecord]:
    ag_path = _find_settings_file(extraction, manifest, "assignment_groups.xml")
    if not ag_path:
        return {}
    try:
        root = parse_xml_bytes(read_staged_bytes(extraction, ag_path), ag_path)
    except SafeXmlParseError as exc:
        diagnostics.append(
            DiagnosticEvent(
                stage="parsing",
                severity=DiagnosticSeverity.WARNING,
                code="INVALID_ASSIGNMENT_GROUPS_XML",
                message=str(exc),
                archive_relpath=ag_path,
            )
        )
        return {}

    groups: dict[str, AssignmentGroupRecord] = {}
    for elem in iter_children(root, "assignmentGroup"):
        ident = elem.attrib.get("identifier", "").strip()
        if not ident:
            continue
        groups[ident] = AssignmentGroupRecord(
            identifier=ident,
            title=child_text(elem, "title") or ident,
            position=parse_int(child_text(elem, "position"), 0),
            group_weight=parse_float(child_text(elem, "group_weight")) or 0.0,
        )
    return groups


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    return html.unescape(value)


def parse_rubrics(
    extraction: ExtractionResult,
    manifest: ManifestData,
    diagnostics: list[DiagnosticEvent],
) -> dict[str, RubricRecord]:
    rub_path = _find_settings_file(extraction, manifest, "rubrics.xml")
    if not rub_path:
        return {}
    try:
        root = parse_xml_bytes(read_staged_bytes(extraction, rub_path), rub_path)
    except SafeXmlParseError as exc:
        diagnostics.append(
            DiagnosticEvent(
                stage="parsing",
                severity=DiagnosticSeverity.WARNING,
                code="INVALID_RUBRICS_XML",
                message=str(exc),
                archive_relpath=rub_path,
            )
        )
        return {}

    rubrics: dict[str, RubricRecord] = {}
    for rub_elem in iter_children(root, "rubric"):
        ident = rub_elem.attrib.get("identifier", "").strip()
        if not ident:
            continue
        criteria: list[RubricCriterionRecord] = []
        criteria_elem = find_child(rub_elem, "criteria")
        if criteria_elem is not None:
            for crit_elem in iter_children(criteria_elem, "criterion"):
                ratings: list[RubricRatingRecord] = []
                ratings_elem = find_child(crit_elem, "ratings")
                if ratings_elem is not None:
                    for rat_elem in iter_children(ratings_elem, "rating"):
                        ratings.append(
                            RubricRatingRecord(
                                description=_clean_text(child_text(rat_elem, "description")) or "",
                                points=parse_float(child_text(rat_elem, "points")) or 0.0,
                                long_description=_clean_text(
                                    child_text(rat_elem, "long_description")
                                ),
                            )
                        )
                criteria.append(
                    RubricCriterionRecord(
                        criterion_id=child_text(crit_elem, "criterion_id") or "",
                        description=_clean_text(child_text(crit_elem, "description")) or "",
                        points=parse_float(child_text(crit_elem, "points")) or 0.0,
                        long_description=_clean_text(child_text(crit_elem, "long_description")),
                        ratings=tuple(ratings),
                    )
                )

        rubrics[ident] = RubricRecord(
            identifier=ident,
            title=_clean_text(child_text(rub_elem, "title")) or ident,
            points_possible=parse_float(child_text(rub_elem, "points_possible")) or 0.0,
            is_public=parse_bool(child_text(rub_elem, "public"), False),
            criteria=tuple(criteria),
        )
    return rubrics


def parse_files_meta(
    extraction: ExtractionResult,
    manifest: ManifestData,
    diagnostics: list[DiagnosticEvent],
) -> FilesMetaParsed:
    """Parse ``files_meta.xml`` strictly as visibility metadata (never a catalog)."""
    fm_path = _find_settings_file(extraction, manifest, "files_meta.xml")
    if not fm_path:
        return FilesMetaParsed(hidden_folders=set(), file_flags={})
    try:
        root = parse_xml_bytes(read_staged_bytes(extraction, fm_path), fm_path)
    except SafeXmlParseError as exc:
        diagnostics.append(
            DiagnosticEvent(
                stage="parsing",
                severity=DiagnosticSeverity.WARNING,
                code="INVALID_FILES_META_XML",
                message=str(exc),
                archive_relpath=fm_path,
            )
        )
        return FilesMetaParsed(hidden_folders=set(), file_flags={})

    hidden_folders: set[str] = set()
    folders_elem = find_child(root, "folders")
    if folders_elem is not None:
        for folder_elem in iter_children(folders_elem, "folder"):
            fpath = folder_elem.attrib.get("path", "").strip().strip("/")
            if fpath and parse_bool(child_text(folder_elem, "hidden"), False):
                hidden_folders.add(fpath)

    file_flags: dict[str, FileVisibilityMetadata] = {}
    files_elem = find_child(root, "files")
    if files_elem is not None:
        for file_elem in iter_children(files_elem, "file"):
            ident = file_elem.attrib.get("identifier", "").strip()
            if not ident:
                continue
            file_flags[ident] = FileVisibilityMetadata(
                hidden=parse_bool(child_text(file_elem, "hidden"), False),
                locked=parse_bool(child_text(file_elem, "locked"), False),
                display_name=child_text(file_elem, "display_name"),
                category=child_text(file_elem, "category"),
            )

    return FilesMetaParsed(hidden_folders=hidden_folders, file_flags=file_flags)


def parse_calendar_events(
    extraction: ExtractionResult,
    manifest: ManifestData,
    diagnostics: list[DiagnosticEvent],
) -> tuple[CalendarEventRecord, ...]:
    ev_path = _find_settings_file(extraction, manifest, "events.xml")
    if not ev_path:
        return ()
    try:
        root = parse_xml_bytes(read_staged_bytes(extraction, ev_path), ev_path)
    except SafeXmlParseError as exc:
        diagnostics.append(
            DiagnosticEvent(
                stage="parsing",
                severity=DiagnosticSeverity.WARNING,
                code="INVALID_EVENTS_XML",
                message=str(exc),
                archive_relpath=ev_path,
            )
        )
        return ()

    events: list[CalendarEventRecord] = []
    for ev_elem in iter_children(root, "event"):
        start_at = child_text(ev_elem, "start_at")
        end_at = child_text(ev_elem, "end_at")
        events.append(
            CalendarEventRecord(
                title=child_text(ev_elem, "title") or "",
                start_at=start_at,
                end_at=end_at,
                has_dates=bool(start_at or end_at),
                description_html=child_raw_text(ev_elem, "description"),
            )
        )
    return tuple(events)
