"""Stage 3: HTML link resolution, redaction, visual preservation, and CourseGraph reconstruction."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import deque
from pathlib import PurePosixPath
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup, NavigableString, Tag

from cognita.ingestion.canvas.models import (
    CourseCatalog,
    CourseGraph,
    DeduplicatedAssetGroup,
    DiagnosticEvent,
    DiagnosticSeverity,
    EdgeType,
    EmbeddedVisualRef,
    ExternalLinkCategory,
    ExternalLinkRecord,
    FileAssetRecord,
    GraphEdge,
    GraphNode,
    ProvenanceRef,
    ReachabilityTier,
    RedactionEvent,
    ResourceType,
    UnresolvedReference,
    VisualClassificationHint,
)

_ACTIVE_STATES = frozenset({"active", "published"})
_UNPUBLISHED_STATES = frozenset({"unpublished", "deleted", "hidden"})

_CANVAS_COPY_SUFFIX_RE = re.compile(r"^(?P<base>.+?)-\d+$")
_COURSE_ID_IN_URL_RE = re.compile(r"/courses/(?P<cid>\d+)(?:/|$)")
_CONFERENCING_HOST_RE = re.compile(
    r"(?:^|\.)(zoom\.us|webex\.com)$|^teams\.microsoft\.com$",
    re.IGNORECASE,
)
_DATACAMP_SHARED_LINK_RE = re.compile(
    r"datacamp\.com/groups/shared_links/",
    re.IGNORECASE,
)
_BARE_SECRET_URL_RE = re.compile(
    r"https?://[^\s<>\"']*(?:(?:zoom\.us|webex\.com|teams\.microsoft\.com/l/meetup-join)[^\s<>\"']*|datacamp\.com/groups/shared_links/[^\s<>\"']*)",
    re.IGNORECASE,
)
_SENSITIVE_QUERY_KEYS = frozenset(
    {
        "pwd",
        "passcode",
        "password",
        "token",
        "access_token",
        "auth",
        "secret",
        "api_key",
        "verifier",
    }
)
_DECORATIVE_FOLDER_PREFIXES = (
    "web_resources/Template Images/",
    "web_resources/course_image/",
)
_DECORATIVE_NAME_RE = re.compile(
    r"^(?:ai-generated-|banner|icon|logo|header|footer|picture\d+|image(?:-\d+)?$)",
    re.IGNORECASE,
)

_TIER_RANK: dict[ReachabilityTier, int] = {
    ReachabilityTier.TIER_0_ROOT: 0,
    ReachabilityTier.TIER_1_DIRECT: 1,
    ReachabilityTier.TIER_2_TRANSITIVE: 2,
    ReachabilityTier.TIER_3_UNLINKED_ACTIVE: 3,
    ReachabilityTier.TIER_4_ORPHAN_FILE: 4,
    ReachabilityTier.TIER_5_UNPUBLISHED: 5,
}

_TRAVERSAL_EDGE_TYPES = frozenset(
    {
        EdgeType.LINKS_TO_PAGE,
        EdgeType.LINKS_TO_ASSIGNMENT,
        EdgeType.LINKS_TO_QUIZ,
        EdgeType.LINKS_TO_DISCUSSION,
        EdgeType.LINKS_TO_ANNOUNCEMENT,
        EdgeType.LINKS_TO_FILE,
        EdgeType.EMBEDS_VISUAL,
        EdgeType.USES_RUBRIC,
    }
)


def _node_id(kind: str, raw_id: str) -> str:
    return f"{kind}:{raw_id}"


def _asset_id(sha256: str) -> str:
    return f"asset:{sha256[:16]}"


def _short_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _is_active(state: str | None) -> bool:
    if state is None:
        return True
    return state.strip().lower() in _ACTIVE_STATES


def _is_unpublished(state: str | None) -> bool:
    if state is None:
        return False
    return state.strip().lower() in _UNPUBLISHED_STATES


def _unwrap_safe_link(url: str) -> tuple[str, bool]:
    """Unwrap Microsoft Outlook Safe Links wrappers to their destination URL."""
    parts = urlsplit(url)
    if parts.hostname and parts.hostname.lower().endswith(".safelinks.protection.outlook.com"):
        qs = parse_qs(parts.query)
        target_list = qs.get("url")
        if target_list and target_list[0]:
            return unquote(target_list[0]), True
    return url, False


def _categorize_external_host(host: str) -> ExternalLinkCategory:
    h = host.lower()
    if _CONFERENCING_HOST_RE.search(h):
        return ExternalLinkCategory.CONFERENCING
    if any(v in h for v in ("youtube.com", "youtu.be", "vimeo.com", "panopto.")):
        return ExternalLinkCategory.VIDEO
    if any(lms in h for lms in ("datacamp.com", "coursera.org", "edx.org", "gradescope.com")):
        return ExternalLinkCategory.EXTERNAL_LMS
    if any(d in h for d in ("kaggle.com", "huggingface.co", "archive.ics.uci.edu", "openml.org")):
        return ExternalLinkCategory.DATASET
    if any(
        doc in h
        for doc in (
            "docs.python.org",
            "scikit-learn.org",
            "pandas.pydata.org",
            "numpy.org",
            "matplotlib.org",
            "pytorch.org",
            "tensorflow.org",
            "github.com",
            "wikipedia.org",
        )
    ):
        return ExternalLinkCategory.DOCUMENTATION
    if h.endswith(".edu"):
        return ExternalLinkCategory.INSTITUTIONAL
    return ExternalLinkCategory.OTHER


def _redact_external_url(
    url: str,
    source_resource_id: str,
    field: str,
    redactions: list[RedactionEvent],
) -> tuple[str, bool]:
    """Redact conferencing URLs, shared invite tokens, and sensitive query params."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()

    if host and _CONFERENCING_HOST_RE.search(host):
        replacement = f"[REDACTED_CONFERENCING_URL:{host}]"
        redactions.append(
            RedactionEvent(
                source_resource_id=source_resource_id,
                kind="conferencing_url",
                field=field,
                original_host=host,
                replacement=replacement,
            )
        )
        return replacement, True

    if _DATACAMP_SHARED_LINK_RE.search(url):
        replacement = f"[REDACTED_SHARED_LINK:{host or 'datacamp.com'}]"
        redactions.append(
            RedactionEvent(
                source_resource_id=source_resource_id,
                kind="shared_link_token",
                field=field,
                original_host=host or "datacamp.com",
                replacement=replacement,
            )
        )
        return replacement, True

    if parts.query:
        query_items = parse_qsl(parts.query, keep_blank_values=True)
        cleaned_items: list[tuple[str, str]] = []
        changed = False
        for k, v in query_items:
            if k.lower() in _SENSITIVE_QUERY_KEYS:
                cleaned_items.append((k, "REDACTED"))
                changed = True
            else:
                cleaned_items.append((k, v))
        if changed:
            sanitized_url = urlunsplit(
                (
                    parts.scheme,
                    parts.netloc,
                    parts.path,
                    urlencode(cleaned_items),
                    parts.fragment,
                )
            )
            redactions.append(
                RedactionEvent(
                    source_resource_id=source_resource_id,
                    kind="sensitive_query_param",
                    field=field,
                    original_host=host or None,
                    replacement=sanitized_url,
                )
            )
            return sanitized_url, True

    return url, False


def _classify_embedded_visual(
    file_asset: FileAssetRecord,
    alt_text: str | None,
    nearest_heading: str | None,
) -> VisualClassificationHint:
    """Conservative hint for embedded visuals (decorative chrome vs educational figure)."""
    relpath = file_asset.archive_relpath
    if any(relpath.startswith(prefix) for prefix in _DECORATIVE_FOLDER_PREFIXES):
        return VisualClassificationHint.LIKELY_DECORATIVE

    stem = PurePosixPath(relpath).stem
    if _DECORATIVE_NAME_RE.match(stem):
        return VisualClassificationHint.LIKELY_DECORATIVE

    # Default conservatively to potentially educational so visuals are preserved for review/downstream
    return VisualClassificationHint.POTENTIALLY_EDUCATIONAL


def _extract_api_course_id(url: str | None) -> str | None:
    if not url:
        return None
    m = _COURSE_ID_IN_URL_RE.search(url)
    return m.group("cid") if m else None


def reconstruct_course_graph(catalog: CourseCatalog) -> CourseGraph:
    """Resolve Canvas placeholders, redact secrets, preserve visuals, and build ``CourseGraph``."""
    diagnostics: list[DiagnosticEvent] = []
    redactions: list[RedactionEvent] = []
    nodes: dict[str, GraphNode] = {}
    edges: list[GraphEdge] = []
    external_links: dict[str, ExternalLinkRecord] = {}
    unresolved_refs: list[UnresolvedReference] = []
    embedded_visuals: dict[str, list[EmbeddedVisualRef]] = {}
    sanitized_html_by_resource: dict[str, str] = {}

    # ------------------------------------------------------------------
    # 1. Register base resource nodes & lookup indices
    # ------------------------------------------------------------------
    course_raw_id = (
        catalog.course_identity.course_resource_id
        or catalog.course_identity.canvas_course_id
        or "course_root"
    )
    course_nid = _node_id("course", course_raw_id)
    nodes[course_nid] = GraphNode(
        node_id=course_nid,
        resource_type=ResourceType.COURSE,
        title=catalog.course_identity.title or "Untitled Course",
        workflow_state="active",
        metadata={
            "course_code": catalog.course_identity.course_code,
            "canvas_course_id": catalog.course_identity.canvas_course_id,
        },
    )

    for gid, grp in catalog.assignment_groups.items():
        nodes[_node_id("group", gid)] = GraphNode(
            node_id=_node_id("group", gid),
            resource_type=ResourceType.ASSIGNMENT_GROUP,
            title=grp.title,
            workflow_state="active",
            metadata={"group_weight": grp.group_weight, "position": grp.position},
        )

    for rid, rub in catalog.rubrics.items():
        nodes[_node_id("rubric", rid)] = GraphNode(
            node_id=_node_id("rubric", rid),
            resource_type=ResourceType.RUBRIC,
            title=rub.title,
            workflow_state="active",
            metadata={"points_possible": rub.points_possible},
        )

    wiki_by_slug: dict[str, str] = {}
    front_page_nids: list[str] = []
    for wid, page in catalog.wiki_pages.items():
        nid = _node_id("wiki", wid)
        nodes[nid] = GraphNode(
            node_id=nid,
            resource_type=ResourceType.WIKI_PAGE,
            title=page.title,
            workflow_state=page.workflow_state,
            metadata={
                "archive_relpath": page.archive_relpath,
                "slug": page.slug,
                "is_front_page": page.is_front_page,
            },
        )
        wiki_by_slug.setdefault(page.slug.lower(), wid)
        if page.is_front_page:
            front_page_nids.append(nid)
            edges.append(
                GraphEdge(
                    source_id=course_nid,
                    target_id=nid,
                    edge_type=EdgeType.FRONT_PAGE,
                )
            )

    for aid, assign in catalog.assignments.items():
        nid = _node_id("assignment", aid)
        nodes[nid] = GraphNode(
            node_id=nid,
            resource_type=ResourceType.ASSIGNMENT,
            title=assign.title,
            workflow_state=assign.workflow_state,
            metadata={
                "archive_relpath": assign.archive_relpath,
                "points_possible": assign.points_possible,
                "submission_types": list(assign.submission_types),
                "due_at": assign.due_at,
            },
        )
        if assign.assignment_group_id and _node_id("group", assign.assignment_group_id) in nodes:
            edges.append(
                GraphEdge(
                    source_id=nid,
                    target_id=_node_id("group", assign.assignment_group_id),
                    edge_type=EdgeType.BELONGS_TO_GROUP,
                )
            )
        if assign.rubric_id and _node_id("rubric", assign.rubric_id) in nodes:
            edges.append(
                GraphEdge(
                    source_id=nid,
                    target_id=_node_id("rubric", assign.rubric_id),
                    edge_type=EdgeType.USES_RUBRIC,
                )
            )

    for qid, quiz in catalog.quizzes.items():
        nid = _node_id("quiz", qid)
        nodes[nid] = GraphNode(
            node_id=nid,
            resource_type=ResourceType.QUIZ,
            title=quiz.title,
            workflow_state=quiz.workflow_state,
            metadata={
                "points_possible": quiz.points_possible,
                "question_count": quiz.question_count,
                "contains_answer_key": quiz.contains_answer_key,
                "has_access_code": quiz.has_access_code,
            },
        )
        if quiz.has_access_code:
            redactions.append(
                RedactionEvent(
                    source_resource_id=nid,
                    kind="quiz_access_code",
                    field="assessment_meta.access_code",
                    replacement="[STRIPPED]",
                )
            )
        if quiz.assignment_group_id and _node_id("group", quiz.assignment_group_id) in nodes:
            edges.append(
                GraphEdge(
                    source_id=nid,
                    target_id=_node_id("group", quiz.assignment_group_id),
                    edge_type=EdgeType.BELONGS_TO_GROUP,
                )
            )

    # Tri-ID discussion & announcement lookup tables
    disc_by_topic_id: dict[str, str] = {}
    disc_by_meta_id: dict[str, str] = {}
    disc_by_nested_assign_id: dict[str, str] = {}

    for tid, disc in catalog.discussions.items():
        kind_prefix = "announcement" if disc.kind == "announcement" else "discussion"
        res_type = (
            ResourceType.ANNOUNCEMENT
            if disc.kind == "announcement"
            else ResourceType.DISCUSSION_TOPIC
        )
        nid = _node_id(kind_prefix, tid)
        nodes[nid] = GraphNode(
            node_id=nid,
            resource_type=res_type,
            title=disc.title,
            workflow_state=disc.workflow_state,
            metadata={
                "topic_id": disc.topic_id,
                "topic_meta_id": disc.topic_meta_id,
                "nested_assignment_id": disc.nested_assignment_id,
                "is_graded": disc.is_graded,
                "points_possible": disc.points_possible,
            },
        )
        disc_by_topic_id[tid] = nid
        if disc.topic_meta_id:
            disc_by_meta_id[disc.topic_meta_id] = nid
        if disc.nested_assignment_id:
            disc_by_nested_assign_id[disc.nested_assignment_id] = nid

        if disc.assignment_group_id and _node_id("group", disc.assignment_group_id) in nodes:
            edges.append(
                GraphEdge(
                    source_id=nid,
                    target_id=_node_id("group", disc.assignment_group_id),
                    edge_type=EdgeType.BELONGS_TO_GROUP,
                )
            )
        if disc.rubric_id and _node_id("rubric", disc.rubric_id) in nodes:
            edges.append(
                GraphEdge(
                    source_id=nid,
                    target_id=_node_id("rubric", disc.rubric_id),
                    edge_type=EdgeType.USES_RUBRIC,
                )
            )

    file_by_exact_path: dict[str, str] = {}
    file_by_nfc_path: dict[str, str] = {}
    files_by_basename: dict[str, list[str]] = {}
    file_to_asset_id: dict[str, str] = {}

    for fid, fasset in catalog.file_assets.items():
        nid = _node_id("file", fid)
        aid = _asset_id(fasset.staged_file.sha256)
        file_to_asset_id[fid] = aid
        nodes[nid] = GraphNode(
            node_id=nid,
            resource_type=ResourceType.FILE_ASSET,
            title=fasset.visibility.display_name or PurePosixPath(fasset.archive_relpath).name,
            workflow_state="active",
            metadata={
                "archive_relpath": fasset.archive_relpath,
                "sha256": fasset.staged_file.sha256,
                "asset_id": aid,
                "extension": fasset.staged_file.extension,
                "mime_type": fasset.staged_file.mime_type,
                "byte_size": fasset.staged_file.byte_size,
                "hidden_in_files": fasset.visibility.hidden,
                "folder_hidden": fasset.visibility.folder_hidden,
            },
        )
        file_by_exact_path[fasset.archive_relpath] = fid
        file_by_nfc_path.setdefault(fasset.staged_file.nfc_relpath, fid)
        bname = PurePosixPath(fasset.archive_relpath).name
        files_by_basename.setdefault(bname, []).append(fasset.archive_relpath)

    for idx, ev in enumerate(catalog.calendar_events):
        nid = _node_id("event", str(idx))
        nodes[nid] = GraphNode(
            node_id=nid,
            resource_type=ResourceType.CALENDAR_EVENT,
            title=ev.title or f"Event {idx}",
            workflow_state="active" if ev.has_dates else "dateless",
            metadata={"has_dates": ev.has_dates, "start_at": ev.start_at, "end_at": ev.end_at},
        )

    # ------------------------------------------------------------------
    # 2. Register Module nodes & MODULE_INCLUDES edges
    # ------------------------------------------------------------------
    def _resolve_identifierref(ref: str) -> str | None:
        if ref in catalog.wiki_pages:
            return _node_id("wiki", ref)
        if ref in catalog.assignments:
            return _node_id("assignment", ref)
        if ref in catalog.quizzes:
            return _node_id("quiz", ref)
        if ref in disc_by_topic_id:
            return disc_by_topic_id[ref]
        if ref in disc_by_nested_assign_id:
            return disc_by_nested_assign_id[ref]
        if ref in catalog.file_assets:
            return _node_id("file", ref)
        return None

    module_context_by_node: dict[str, tuple[str, str, int]] = {}
    root_node_ids: set[str] = set()
    active_module_item_count = 0

    for mod in catalog.modules:
        mod_nid = _node_id("module", mod.identifier)
        nodes[mod_nid] = GraphNode(
            node_id=mod_nid,
            resource_type=ResourceType.MODULE,
            title=mod.title,
            workflow_state=mod.workflow_state,
            metadata={"position": mod.position, "locked": mod.locked},
        )
        edges.append(
            GraphEdge(
                source_id=course_nid,
                target_id=mod_nid,
                edge_type=EdgeType.CONTAINS_MODULE,
            )
        )
        mod_active = _is_active(mod.workflow_state)
        for item in mod.items:
            if not item.identifierref:
                continue
            target_nid = _resolve_identifierref(item.identifierref)
            if target_nid is None:
                diagnostics.append(
                    DiagnosticEvent(
                        stage="graph",
                        severity=DiagnosticSeverity.WARNING,
                        code="UNRESOLVED_MODULE_ITEM",
                        message=f"Module item {item.title!r} references unknown id {item.identifierref!r}.",
                        resource_id=mod_nid,
                    )
                )
                continue
            edges.append(
                GraphEdge(
                    source_id=mod_nid,
                    target_id=target_nid,
                    edge_type=EdgeType.MODULE_INCLUDES,
                    metadata={"position": item.position, "content_type": item.content_type},
                )
            )
            target_node = nodes[target_nid]
            if mod_active and _is_active(item.workflow_state) and _is_active(target_node.workflow_state):
                root_node_ids.add(target_nid)
                active_module_item_count += 1
                module_context_by_node.setdefault(
                    target_nid, (mod.identifier, mod.title, mod.position)
                )

    for fp_nid in front_page_nids:
        if _is_active(nodes[fp_nid].workflow_state):
            root_node_ids.add(fp_nid)

    course_layout_profile: str = (
        "module_driven" if active_module_item_count > 0 else "files_only"
    )

    # ------------------------------------------------------------------
    # 3. HTML link extraction, placeholder resolution, visual preservation & redaction
    # ------------------------------------------------------------------
    course_cid = catalog.course_identity.canvas_course_id
    canvas_domain = (catalog.course_identity.canvas_domain or "").lower()

    def _resolve_filebase(raw_url: str) -> FileAssetRecord | None:
        remainder = raw_url[len("$IMS-CC-FILEBASE$/") :]
        remainder = remainder.split("?", 1)[0].split("#", 1)[0]
        decoded = unquote(remainder).lstrip("/")
        candidate = decoded if decoded.startswith("web_resources/") else f"web_resources/{decoded}"
        fid = file_by_exact_path.get(candidate)
        if fid is None:
            fid = file_by_nfc_path.get(unicodedata.normalize("NFC", candidate))
        return catalog.file_assets.get(fid) if fid else None

    def _record_unresolved(
        source_nid: str,
        raw_url: str,
        reason: str,
        anchor_text: str,
        api_endpoint: str | None,
        title_attr: str | None,
    ) -> None:
        cid_hint = _extract_api_course_id(api_endpoint) or _extract_api_course_id(raw_url)
        candidate_path: str | None = None
        if reason == "unrewritten_same_course_ref":
            for probe in (title_attr, anchor_text):
                if probe and probe.strip() in files_by_basename:
                    matches = files_by_basename[probe.strip()]
                    if len(matches) == 1:
                        candidate_path = matches[0]
                        break
        ref_id = f"unresolved:{_short_hash(f'{source_nid}|{raw_url}|{reason}')}"
        unresolved_refs.append(
            UnresolvedReference(
                ref_id=ref_id,
                source_resource_id=source_nid,
                raw_url=raw_url,
                reason=reason,
                api_course_id_hint=cid_hint,
                anchor_text=anchor_text,
                candidate_archive_relpath=candidate_path,
            )
        )
        edges.append(
            GraphEdge(
                source_id=source_nid,
                target_id=ref_id,
                edge_type=EdgeType.UNRESOLVED_LINK,
                anchor_text=anchor_text or None,
                metadata={"reason": reason, "raw_url": raw_url},
            )
        )

    def _process_html(source_nid: str, raw_html: str) -> None:
        if not raw_html or not raw_html.strip():
            sanitized_html_by_resource[source_nid] = ""
            return

        soup = BeautifulSoup(raw_html, "lxml")
        for noisy in soup.find_all(["script", "style"]):
            noisy.decompose()

        current_heading: str | None = None
        link_attrs = {
            "a": "href",
            "img": "src",
            "iframe": "src",
            "source": "src",
            "object": "data",
        }

        for elem in soup.descendants:
            if not isinstance(elem, Tag):
                continue
            tag_name = elem.name.lower()
            if tag_name in ("h1", "h2", "h3", "h4", "h5", "h6"):
                htext = elem.get_text(" ", strip=True)
                if htext:
                    current_heading = htext
                continue

            attr = link_attrs.get(tag_name)
            if not attr:
                continue
            raw_val = elem.get(attr)
            if not isinstance(raw_val, str) or not raw_val.strip():
                continue

            raw_url = raw_val.strip()
            if raw_url.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
                continue

            anchor_text = elem.get_text(" ", strip=True) if tag_name == "a" else ""
            title_attr = elem.get("title") if isinstance(elem.get("title"), str) else None
            alt_attr = elem.get("alt") if isinstance(elem.get("alt"), str) else None
            api_endpoint = (
                elem.get("data-api-endpoint")
                if isinstance(elem.get("data-api-endpoint"), str)
                else None
            )
            is_empty_anchor = tag_name == "a" and not anchor_text and elem.find("img") is None

            unwrapped_url, was_safe_unwrapped = _unwrap_safe_link(raw_url)

            # Case 1: $IMS-CC-FILEBASE$/...
            if unwrapped_url.startswith("$IMS-CC-FILEBASE$/"):
                fasset = _resolve_filebase(unwrapped_url)
                if fasset is None:
                    _record_unresolved(
                        source_nid,
                        unwrapped_url,
                        "missing_filebase_target",
                        anchor_text,
                        api_endpoint,
                        title_attr,
                    )
                    continue

                target_nid = _node_id("file", fasset.resource_id)
                aid = file_to_asset_id[fasset.resource_id]
                elem[attr] = f"cognita://asset/{aid}"

                if tag_name == "img":
                    hint = _classify_embedded_visual(fasset, alt_attr, current_heading)
                    embedded_visuals.setdefault(source_nid, []).append(
                        EmbeddedVisualRef(
                            asset_id=aid,
                            file_resource_id=fasset.resource_id,
                            sha256=fasset.staged_file.sha256,
                            archive_relpath=fasset.archive_relpath,
                            staged_blob_relpath=fasset.staged_file.staged_blob_relpath,
                            mime_type=fasset.staged_file.mime_type,
                            alt_text=alt_attr,
                            title_attr=title_attr,
                            nearest_heading=current_heading,
                            visual_hint=hint,
                            source_resource_id=source_nid,
                        )
                    )
                    edges.append(
                        GraphEdge(
                            source_id=source_nid,
                            target_id=target_nid,
                            edge_type=EdgeType.EMBEDS_VISUAL,
                            is_empty_anchor=False,
                            anchor_text=alt_attr or title_attr,
                            nearest_heading=current_heading,
                            metadata={"visual_hint": hint.value},
                        )
                    )
                else:
                    edges.append(
                        GraphEdge(
                            source_id=source_nid,
                            target_id=target_nid,
                            edge_type=EdgeType.LINKS_TO_FILE,
                            is_empty_anchor=is_empty_anchor,
                            anchor_text=anchor_text or title_attr,
                            nearest_heading=current_heading,
                        )
                    )
                continue

            # Case 2: $WIKI_REFERENCE$/pages/<id>
            if unwrapped_url.startswith("$WIKI_REFERENCE$/pages/"):
                ref = unwrapped_url[len("$WIKI_REFERENCE$/pages/") :].split("?", 1)[0].split("#", 1)[0]
                target_wid = ref if ref in catalog.wiki_pages else None
                if target_wid is None and ref.lower() in wiki_by_slug:
                    target_wid = wiki_by_slug[ref.lower()]
                    diagnostics.append(
                        DiagnosticEvent(
                            stage="graph",
                            severity=DiagnosticSeverity.INFO,
                            code="WIKI_SLUG_FALLBACK",
                            message=f"Resolved $WIKI_REFERENCE$ {ref!r} via page slug fallback.",
                            resource_id=source_nid,
                        )
                    )
                if target_wid is None:
                    _record_unresolved(
                        source_nid,
                        unwrapped_url,
                        "missing_wiki_reference",
                        anchor_text,
                        api_endpoint,
                        title_attr,
                    )
                    continue
                target_nid = _node_id("wiki", target_wid)
                elem[attr] = f"cognita://node/{target_nid}"
                edges.append(
                    GraphEdge(
                        source_id=source_nid,
                        target_id=target_nid,
                        edge_type=EdgeType.LINKS_TO_PAGE,
                        is_empty_anchor=is_empty_anchor,
                        anchor_text=anchor_text or title_attr,
                        nearest_heading=current_heading,
                    )
                )
                continue

            # Case 3: $CANVAS_OBJECT_REFERENCE$/<kind>/<id>
            if unwrapped_url.startswith("$CANVAS_OBJECT_REFERENCE$/"):
                sub = unwrapped_url[len("$CANVAS_OBJECT_REFERENCE$/") :].split("?", 1)[0].split("#", 1)[0]
                parts = sub.split("/", 1)
                obj_kind = parts[0] if parts else ""
                obj_id = parts[1] if len(parts) > 1 else ""

                target_nid: str | None = None
                edge_type: EdgeType | None = None

                if obj_kind == "assignments":
                    if obj_id in catalog.assignments:
                        target_nid = _node_id("assignment", obj_id)
                        edge_type = EdgeType.LINKS_TO_ASSIGNMENT
                    elif obj_id in catalog.quizzes:
                        target_nid = _node_id("quiz", obj_id)
                        edge_type = EdgeType.LINKS_TO_QUIZ
                    elif obj_id in disc_by_nested_assign_id:
                        target_nid = disc_by_nested_assign_id[obj_id]
                        edge_type = (
                            EdgeType.LINKS_TO_ANNOUNCEMENT
                            if target_nid.startswith("announcement:")
                            else EdgeType.LINKS_TO_DISCUSSION
                        )
                elif obj_kind == "discussion_topics":
                    target_nid = disc_by_topic_id.get(obj_id) or disc_by_meta_id.get(obj_id)
                    if target_nid:
                        edge_type = (
                            EdgeType.LINKS_TO_ANNOUNCEMENT
                            if target_nid.startswith("announcement:")
                            else EdgeType.LINKS_TO_DISCUSSION
                        )
                elif obj_kind == "quizzes" and obj_id in catalog.quizzes:
                    target_nid = _node_id("quiz", obj_id)
                    edge_type = EdgeType.LINKS_TO_QUIZ
                elif obj_kind == "files" and obj_id in catalog.file_assets:
                    target_nid = _node_id("file", obj_id)
                    edge_type = EdgeType.LINKS_TO_FILE
                elif obj_kind == "pages" and obj_id in catalog.wiki_pages:
                    target_nid = _node_id("wiki", obj_id)
                    edge_type = EdgeType.LINKS_TO_PAGE

                if target_nid is None or edge_type is None:
                    _record_unresolved(
                        source_nid,
                        unwrapped_url,
                        f"missing_canvas_object:{obj_kind}",
                        anchor_text,
                        api_endpoint,
                        title_attr,
                    )
                    continue

                elem[attr] = f"cognita://node/{target_nid}"
                edges.append(
                    GraphEdge(
                        source_id=source_nid,
                        target_id=target_nid,
                        edge_type=edge_type,
                        is_empty_anchor=is_empty_anchor,
                        anchor_text=anchor_text or title_attr,
                        nearest_heading=current_heading,
                    )
                )
                continue

            # Case 4: $CANVAS_COURSE_REFERENCE$
            if unwrapped_url.startswith("$CANVAS_COURSE_REFERENCE$"):
                _record_unresolved(
                    source_nid,
                    unwrapped_url,
                    "unresolved_course_reference",
                    anchor_text,
                    api_endpoint,
                    title_attr,
                )
                continue

            # Case 5: Unrewritten Canvas course URLs (root-relative or same Canvas domain)
            parsed = urlsplit(unwrapped_url)
            is_canvas_url = unwrapped_url.startswith("/courses/") or (
                bool(canvas_domain)
                and (parsed.hostname or "").lower() == canvas_domain
                and parsed.path.startswith("/courses/")
            )
            if is_canvas_url:
                url_cid = _extract_api_course_id(unwrapped_url)
                reason = (
                    "unrewritten_same_course_ref"
                    if course_cid and url_cid == course_cid
                    else "stale_cross_course_ref"
                )
                _record_unresolved(
                    source_nid,
                    unwrapped_url,
                    reason,
                    anchor_text,
                    api_endpoint,
                    title_attr,
                )
                continue

            # Case 6: External HTTP(S) link
            if parsed.scheme in ("http", "https"):
                safe_url, was_redacted = _redact_external_url(
                    unwrapped_url, source_nid, f"{tag_name}.{attr}", redactions
                )
                elem[attr] = safe_url
                host = (parsed.hostname or "").lower()
                link_id = _node_id("ext", _short_hash(safe_url))
                if link_id not in external_links:
                    external_links[link_id] = ExternalLinkRecord(
                        link_id=link_id,
                        url=safe_url,
                        host=host,
                        category=_categorize_external_host(host),
                        was_safe_link_unwrapped=was_safe_unwrapped,
                        was_redacted=was_redacted,
                    )
                    nodes[link_id] = GraphNode(
                        node_id=link_id,
                        resource_type=ResourceType.EXTERNAL_LINK,
                        title=safe_url,
                        workflow_state="active",
                        metadata={
                            "host": host,
                            "category": external_links[link_id].category.value,
                            "was_redacted": was_redacted,
                        },
                    )
                edges.append(
                    GraphEdge(
                        source_id=source_nid,
                        target_id=link_id,
                        edge_type=EdgeType.LINKS_EXTERNAL,
                        is_empty_anchor=is_empty_anchor,
                        anchor_text=anchor_text or title_attr,
                        nearest_heading=current_heading,
                    )
                )

        # Redact bare conferencing or shared-link URLs pasted directly as text nodes
        for text_node in list(soup.find_all(string=True)):
            if not isinstance(text_node, NavigableString):
                continue
            raw_text = str(text_node)
            if not _BARE_SECRET_URL_RE.search(raw_text):
                continue

            def _replace_bare(match: re.Match[str]) -> str:
                safe, _ = _redact_external_url(
                    match.group(0), source_nid, "text_node", redactions
                )
                return safe

            text_node.replace_with(_BARE_SECRET_URL_RE.sub(_replace_bare, raw_text))

        body = soup.find("body")
        sanitized_html_by_resource[source_nid] = (
            body.decode_contents() if body is not None else str(soup)
        )

    for wid, page in catalog.wiki_pages.items():
        _process_html(_node_id("wiki", wid), page.raw_html)
    for aid, assign in catalog.assignments.items():
        _process_html(_node_id("assignment", aid), assign.raw_html)
    for tid, disc in catalog.discussions.items():
        prefix = "announcement" if disc.kind == "announcement" else "discussion"
        _process_html(_node_id(prefix, tid), disc.raw_html)
    for qid, quiz in catalog.quizzes.items():
        _process_html(_node_id("quiz", qid), quiz.description_html)
    for idx, ev in enumerate(catalog.calendar_events):
        _process_html(_node_id("event", str(idx)), ev.description_html)

    # ------------------------------------------------------------------
    # 4. Advisory SIBLING_VERSION edges for Canvas -N replacement copies
    # ------------------------------------------------------------------
    sibling_buckets: dict[tuple[str, str, str], list[str]] = {}
    for fid, fasset in catalog.file_assets.items():
        pp = PurePosixPath(fasset.archive_relpath)
        parent = pp.parent.as_posix()
        ext = pp.suffix.lower()
        stem = pp.stem
        m = _CANVAS_COPY_SUFFIX_RE.match(stem)
        base_stem = m.group("base") if m else stem
        sibling_buckets.setdefault((parent, base_stem, ext), []).append(fid)

    for bucket_fids in sibling_buckets.values():
        if len(bucket_fids) < 2:
            continue
        sorted_fids = sorted(bucket_fids, key=lambda x: catalog.file_assets[x].archive_relpath)
        head = _node_id("file", sorted_fids[0])
        for other in sorted_fids[1:]:
            edges.append(
                GraphEdge(
                    source_id=head,
                    target_id=_node_id("file", other),
                    edge_type=EdgeType.SIBLING_VERSION,
                )
            )

    # ------------------------------------------------------------------
    # 5. BFS Reachability classification (ignoring empty anchors)
    # ------------------------------------------------------------------
    adj: dict[str, list[GraphEdge]] = {}
    incoming_by_target: dict[str, list[GraphEdge]] = {}
    for edge in edges:
        if edge.edge_type in _TRAVERSAL_EDGE_TYPES and not edge.is_empty_anchor:
            adj.setdefault(edge.source_id, []).append(edge)
            incoming_by_target.setdefault(edge.target_id, []).append(edge)

    reachability: dict[str, ReachabilityTier] = {}
    queue: deque[tuple[str, int]] = deque()

    for rnid in sorted(root_node_ids):
        reachability[rnid] = ReachabilityTier.TIER_0_ROOT
        queue.append((rnid, 0))

    # Propagate module context from TIER_0 roots to reachable descendants
    while queue:
        curr, depth = queue.popleft()
        curr_mod = module_context_by_node.get(curr)
        for edge in adj.get(curr, ()):
            tgt = edge.target_id
            tgt_node = nodes.get(tgt)
            if tgt_node is None or _is_unpublished(tgt_node.workflow_state):
                continue
            if curr_mod and tgt not in module_context_by_node:
                module_context_by_node[tgt] = curr_mod
            if tgt in reachability:
                continue
            next_depth = depth + 1
            reachability[tgt] = (
                ReachabilityTier.TIER_1_DIRECT
                if next_depth == 1
                else ReachabilityTier.TIER_2_TRANSITIVE
            )
            queue.append((tgt, next_depth))

    # Assign remaining unvisited nodes
    for nid, node in nodes.items():
        if nid in reachability:
            continue
        if _is_unpublished(node.workflow_state):
            reachability[nid] = ReachabilityTier.TIER_5_UNPUBLISHED
            continue
        if node.resource_type == ResourceType.FILE_ASSET:
            in_edges = incoming_by_target.get(nid, [])
            if in_edges and all(
                _is_unpublished(nodes[e.source_id].workflow_state)
                for e in in_edges
                if e.source_id in nodes
            ):
                reachability[nid] = ReachabilityTier.TIER_5_UNPUBLISHED
            else:
                reachability[nid] = ReachabilityTier.TIER_4_ORPHAN_FILE
        else:
            reachability[nid] = ReachabilityTier.TIER_3_UNLINKED_ACTIVE

    # Stamp reachability onto GraphNode copies
    stamped_nodes = {
        nid: node.model_copy(update={"reachability_tier": reachability.get(nid)})
        for nid, node in nodes.items()
    }

    # ------------------------------------------------------------------
    # 6. SHA-256 content-hash deduplication with multi-parent provenance
    # ------------------------------------------------------------------
    by_sha: dict[str, list[FileAssetRecord]] = {}
    for fasset in catalog.file_assets.values():
        by_sha.setdefault(fasset.staged_file.sha256, []).append(fasset)

    asset_groups: dict[str, DeduplicatedAssetGroup] = {}
    for sha, members in by_sha.items():
        aid = _asset_id(sha)

        def _member_sort_key(fa: FileAssetRecord) -> tuple[int, int, int, str]:
            fnid = _node_id("file", fa.resource_id)
            tier = reachability.get(fnid, ReachabilityTier.TIER_4_ORPHAN_FILE)
            mod_pos = module_context_by_node.get(fnid, (None, None, 9999))[2]
            return (_TIER_RANK[tier], mod_pos, len(fa.archive_relpath), fa.archive_relpath)

        ordered = sorted(members, key=_member_sort_key)
        canonical = ordered[0]
        group_tier = min(
            (reachability.get(_node_id("file", m.resource_id), ReachabilityTier.TIER_4_ORPHAN_FILE) for m in ordered),
            key=lambda t: _TIER_RANK[t],
        )

        # Merge multi-parent provenance from all active edges into any member of this SHA-256 group
        provenance_list: list[ProvenanceRef] = []
        seen_prov_keys: set[tuple[str, str | None, str | None, str]] = set()
        for m in ordered:
            fnid = _node_id("file", m.resource_id)
            for edge in incoming_by_target.get(fnid, ()):
                parent_node = stamped_nodes.get(edge.source_id)
                if parent_node is None or _is_unpublished(parent_node.workflow_state):
                    continue
                mod_info = module_context_by_node.get(edge.source_id) or module_context_by_node.get(fnid)
                prov_key = (edge.source_id, edge.nearest_heading, edge.anchor_text, m.archive_relpath)
                if prov_key in seen_prov_keys:
                    continue
                seen_prov_keys.add(prov_key)
                provenance_list.append(
                    ProvenanceRef(
                        module_id=mod_info[0] if mod_info else None,
                        module_title=mod_info[1] if mod_info else None,
                        module_position=mod_info[2] if mod_info else None,
                        parent_resource_id=edge.source_id,
                        parent_resource_type=parent_node.resource_type,
                        parent_title=parent_node.title,
                        section_heading=edge.nearest_heading,
                        anchor_text=edge.anchor_text,
                        archive_relpath=m.archive_relpath,
                        edge_type=edge.edge_type,
                    )
                )

        asset_groups[aid] = DeduplicatedAssetGroup(
            asset_id=aid,
            sha256=sha,
            byte_size=canonical.staged_file.byte_size,
            mime_type=canonical.staged_file.mime_type,
            extension=canonical.staged_file.extension,
            staged_blob_relpath=canonical.staged_file.staged_blob_relpath,
            canonical_file_resource_id=canonical.resource_id,
            canonical_archive_relpath=canonical.archive_relpath,
            member_file_resource_ids=tuple(m.resource_id for m in ordered),
            alias_archive_relpaths=tuple(m.archive_relpath for m in ordered),
            reachability_tier=group_tier,
            provenance=tuple(provenance_list),
        )

    return CourseGraph(
        course_identity=catalog.course_identity,
        course_layout_profile=course_layout_profile,  # type: ignore[arg-type]
        nodes=stamped_nodes,
        edges=tuple(edges),
        reachability=reachability,
        asset_groups=asset_groups,
        file_to_asset_id=file_to_asset_id,
        embedded_visuals={k: tuple(v) for k, v in embedded_visuals.items()},
        external_links=external_links,
        unresolved_refs=tuple(unresolved_refs),
        redactions=tuple(redactions),
        sanitized_html_by_resource=sanitized_html_by_resource,
        diagnostics=tuple(diagnostics),
    )
