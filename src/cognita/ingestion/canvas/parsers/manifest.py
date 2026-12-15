"""Parser for IMS Common Cartridge ``imsmanifest.xml``."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from cognita.ingestion.canvas.extractor import read_staged_bytes, resolve_staged_file
from cognita.ingestion.canvas.models import (
    DiagnosticEvent,
    DiagnosticSeverity,
    ExtractionResult,
    ManifestData,
    ManifestMetadata,
    ManifestOrgItem,
    ManifestResource,
)
from cognita.ingestion.canvas.parsers.xml_utils import (
    SafeXmlParseError,
    child_text,
    find_child,
    find_descendant,
    iter_children,
    parse_bool,
    parse_xml_bytes,
)

MANIFEST_RELPATH = "imsmanifest.xml"


def _parse_org_item(elem: ET.Element) -> ManifestOrgItem:
    children = tuple(_parse_org_item(c) for c in iter_children(elem, "item"))
    return ManifestOrgItem(
        identifier=elem.attrib.get("identifier", ""),
        title=child_text(elem, "title"),
        identifierref=elem.attrib.get("identifierref"),
        children=children,
    )


def _parse_metadata(root: ET.Element) -> ManifestMetadata:
    meta_elem = find_child(root, "metadata")
    if meta_elem is None:
        return ManifestMetadata(manifest_identifier=root.attrib.get("identifier"))

    schema_name = child_text(meta_elem, "schema")
    schema_version = child_text(meta_elem, "schemaversion")

    title: str | None = None
    export_date: str | None = None
    copyright_restricted: bool | None = None
    rights_description: str | None = None

    lom = find_descendant(meta_elem, "lom")
    if lom is not None:
        general = find_child(lom, "general")
        if general is not None:
            title_elem = find_child(general, "title")
            if title_elem is not None:
                title = child_text(title_elem, "string")

        lifecycle = find_child(lom, "lifeCycle")
        if lifecycle is not None:
            dt = find_descendant(lifecycle, "dateTime")
            if dt is not None and dt.text and dt.text.strip():
                export_date = dt.text.strip()

        rights = find_child(lom, "rights")
        if rights is not None:
            cpr = find_child(rights, "copyrightAndOtherRestrictions")
            if cpr is not None:
                val = child_text(cpr, "value")
                if val is not None:
                    copyright_restricted = parse_bool(val, default=False)
            desc = find_child(rights, "description")
            if desc is not None:
                rights_description = child_text(desc, "string")

    return ManifestMetadata(
        manifest_identifier=root.attrib.get("identifier"),
        schema_name=schema_name,
        schema_version=schema_version,
        title=title,
        export_date=export_date,
        copyright_restricted=copyright_restricted,
        rights_description=rights_description,
    )


def parse_manifest(
    extraction: ExtractionResult,
) -> tuple[ManifestData, list[DiagnosticEvent]]:
    """Parse ``imsmanifest.xml`` and reconcile listed files with staged blobs."""
    diagnostics: list[DiagnosticEvent] = []

    if resolve_staged_file(extraction, MANIFEST_RELPATH) is None:
        diagnostics.append(
            DiagnosticEvent(
                stage="parsing",
                severity=DiagnosticSeverity.ERROR,
                code="MISSING_MANIFEST",
                message="Cartridge does not contain imsmanifest.xml.",
                archive_relpath=MANIFEST_RELPATH,
            )
        )
        return ManifestData(metadata=ManifestMetadata()), diagnostics

    try:
        root = parse_xml_bytes(
            read_staged_bytes(extraction, MANIFEST_RELPATH),
            source_label=MANIFEST_RELPATH,
        )
    except SafeXmlParseError as exc:
        diagnostics.append(
            DiagnosticEvent(
                stage="parsing",
                severity=DiagnosticSeverity.ERROR,
                code="INVALID_MANIFEST_XML",
                message=str(exc),
                archive_relpath=MANIFEST_RELPATH,
            )
        )
        return ManifestData(metadata=ManifestMetadata()), diagnostics

    metadata = _parse_metadata(root)

    organizations: list[ManifestOrgItem] = []
    orgs_elem = find_child(root, "organizations")
    if orgs_elem is not None:
        for org_elem in iter_children(orgs_elem, "organization"):
            for item_elem in iter_children(org_elem, "item"):
                organizations.append(_parse_org_item(item_elem))

    resources: dict[str, ManifestResource] = {}
    manifest_file_paths: set[str] = set()
    missing_on_disk: list[str] = []

    resources_elem = find_child(root, "resources")
    if resources_elem is not None:
        for res_elem in iter_children(resources_elem, "resource"):
            ident = res_elem.attrib.get("identifier", "").strip()
            res_type = res_elem.attrib.get("type", "").strip()
            href = res_elem.attrib.get("href")

            file_hrefs: list[str] = []
            for file_elem in iter_children(res_elem, "file"):
                fhref = file_elem.attrib.get("href")
                if not fhref:
                    continue
                cleaned = fhref.lstrip("/")
                file_hrefs.append(cleaned)
                staged = resolve_staged_file(extraction, cleaned)
                if staged is None:
                    missing_on_disk.append(cleaned)
                else:
                    manifest_file_paths.add(staged.archive_relpath)

            deps = tuple(
                dep.attrib["identifierref"]
                for dep in iter_children(res_elem, "dependency")
                if dep.attrib.get("identifierref")
            )

            if ident:
                resources[ident] = ManifestResource(
                    identifier=ident,
                    resource_type=res_type,
                    href=href.lstrip("/") if href else None,
                    files=tuple(file_hrefs),
                    dependencies=deps,
                )

    unlisted: list[str] = sorted(
        path
        for path in extraction.files
        if path != MANIFEST_RELPATH and path not in manifest_file_paths
    )
    missing_sorted = tuple(sorted(set(missing_on_disk)))

    if missing_sorted:
        diagnostics.append(
            DiagnosticEvent(
                stage="parsing",
                severity=DiagnosticSeverity.WARNING,
                code="MANIFEST_MISSING_FILES",
                message=f"{len(missing_sorted)} manifest file entries are missing on disk.",
                details={"missing_count": len(missing_sorted), "sample": list(missing_sorted[:10])},
            )
        )
    if unlisted:
        diagnostics.append(
            DiagnosticEvent(
                stage="parsing",
                severity=DiagnosticSeverity.INFO,
                code="ARCHIVE_UNLISTED_FILES",
                message=f"{len(unlisted)} staged files are not referenced in imsmanifest.xml.",
                details={"unlisted_count": len(unlisted), "sample": unlisted[:10]},
            )
        )

    return (
        ManifestData(
            metadata=metadata,
            organizations=tuple(organizations),
            resources=resources,
            missing_on_disk=missing_sorted,
            unlisted_in_manifest=tuple(unlisted),
        ),
        diagnostics,
    )
