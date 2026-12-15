"""Tests for Stage 3: link resolution, redaction, visual preservation, and CourseGraph."""

from __future__ import annotations

from pathlib import Path

from cognita.ingestion.canvas import (
    ClassificationInput,
    ContentClassifier,
    EdgeType,
    NoOpClassifier,
    ReachabilityTier,
    ResourceType,
    VisualClassificationHint,
    extract_cartridge,
    parse_course_catalog,
    reconstruct_course_graph,
)
from tests.canvas_ingestion.conftest import (
    SyntheticCartridgeBuilder,
    build_rich_synthetic_cartridge,
    make_minimal_pdf,
)


def test_graph_resolution_reachability_and_tri_id_discussions(tmp_path: Path) -> None:
    zip_path = build_rich_synthetic_cartridge().write_zip(tmp_path / "course.imscc")
    extraction = extract_cartridge(zip_path, tmp_path / "ws")
    catalog = parse_course_catalog(extraction)
    graph = reconstruct_course_graph(catalog)

    assert graph.course_layout_profile == "module_driven"

    # Roots: Week 1 module page + active front page
    assert graph.reachability["wiki:gwiki_w1"] == ReachabilityTier.TIER_0_ROOT
    assert graph.reachability["wiki:gwiki_home"] == ReachabilityTier.TIER_0_ROOT

    # Directly linked from active roots (ignoring stale data-published="false")
    assert graph.reachability["wiki:gwiki_policies"] == ReachabilityTier.TIER_1_DIRECT
    assert graph.reachability["assignment:gassign1"] == ReachabilityTier.TIER_1_DIRECT
    assert graph.reachability["quiz:gquiz1"] == ReachabilityTier.TIER_1_DIRECT
    # Graded discussion resolved via nested assignment ID!
    assert graph.reachability["discussion:gdisc_topic_1"] == ReachabilityTier.TIER_1_DIRECT
    assert graph.reachability["file:gfile_lec1_v2"] == ReachabilityTier.TIER_1_DIRECT

    # Transitive from HW1: rubric + starter.zip + ProjectSpec-1.pdf
    assert graph.reachability["rubric:grub1"] == ReachabilityTier.TIER_2_TRANSITIVE
    assert graph.reachability["file:gfile_zip"] == ReachabilityTier.TIER_2_TRANSITIVE

    # Standalone active announcement is unlinked active
    assert graph.reachability["announcement:gann_topic_1"] == ReachabilityTier.TIER_3_UNLINKED_ACTIVE

    # Empty anchor to UnlinkedReading.pdf MUST NOT promote it out of TIER_4_ORPHAN_FILE
    assert graph.reachability["file:gfile_orphan"] == ReachabilityTier.TIER_4_ORPHAN_FILE

    # Unpublished page and file linked ONLY from unpublished page stay TIER_5
    assert graph.reachability["wiki:gwiki_unpub"] == ReachabilityTier.TIER_5_UNPUBLISHED
    assert graph.reachability["file:gfile_unpub"] == ReachabilityTier.TIER_5_UNPUBLISHED


def test_sha256_deduplication_merges_multi_parent_provenance(tmp_path: Path) -> None:
    zip_path = build_rich_synthetic_cartridge().write_zip(tmp_path / "course.imscc")
    extraction = extract_cartridge(zip_path, tmp_path / "ws")
    catalog = parse_course_catalog(extraction)
    graph = reconstruct_course_graph(catalog)

    asset_id_a = graph.file_to_asset_id["gfile_spec_a"]
    asset_id_b = graph.file_to_asset_id["gfile_spec_b"]
    assert asset_id_a == asset_id_b

    group = graph.asset_groups[asset_id_a]
    assert set(group.member_file_resource_ids) == {"gfile_spec_a", "gfile_spec_b"}
    assert group.reachability_tier == ReachabilityTier.TIER_1_DIRECT
    parent_ids = {p.parent_resource_id for p in group.provenance}
    assert parent_ids == {"wiki:gwiki_w1", "assignment:gassign1"}
    # Module context propagated to both parents
    assert all(p.module_title == "Week 1: Foundations" for p in group.provenance)


def test_embedded_educational_visuals_preserved_with_hints(tmp_path: Path) -> None:
    zip_path = build_rich_synthetic_cartridge().write_zip(tmp_path / "course.imscc")
    extraction = extract_cartridge(zip_path, tmp_path / "ws")
    catalog = parse_course_catalog(extraction)
    graph = reconstruct_course_graph(catalog)

    w1_visuals = graph.embedded_visuals.get("wiki:gwiki_w1", ())
    assert len(w1_visuals) == 3

    by_path = {v.archive_relpath: v for v in w1_visuals}
    assert (
        by_path["web_resources/Template Images/course_banner.png"].visual_hint
        == VisualClassificationHint.LIKELY_DECORATIVE
    )
    assert (
        by_path["web_resources/Uploaded Media 2/bias_variance_plot.png"].visual_hint
        == VisualClassificationHint.POTENTIALLY_EDUCATIONAL
    )
    assert (
        by_path["web_resources/Uploaded Media 2/bias_variance_plot.png"].nearest_heading
        == "Lecture Materials"
    )
    u202f_path = "web_resources/Uploaded Media 2/Screenshot 2026-01-15 at 5.01.46\u202fPM.png"
    assert u202f_path in by_path


def test_redaction_safe_links_and_unresolved_diagnostics(tmp_path: Path) -> None:
    zip_path = build_rich_synthetic_cartridge().write_zip(tmp_path / "course.imscc")
    extraction = extract_cartridge(zip_path, tmp_path / "ws")
    catalog = parse_course_catalog(extraction)
    graph = reconstruct_course_graph(catalog)

    # Secrets never leak into sanitized HTML or serialized graph
    serialized = graph.model_dump_json()
    assert "SUPERSECRETTOKEN" not in serialized
    assert "SECRET99" not in serialized
    assert "123456789" not in serialized
    assert "<script>" not in graph.sanitized_html_by_resource["wiki:gwiki_w1"]

    redaction_kinds = {r.kind for r in graph.redactions}
    assert {"conferencing_url", "shared_link_token", "quiz_access_code"} <= redaction_kinds

    # Outlook Safe Link unwrapped to docs.python.org
    unwrapped = [ext for ext in graph.external_links.values() if ext.was_safe_link_unwrapped]
    assert len(unwrapped) == 1
    assert unwrapped[0].url == "https://docs.python.org/3/"

    # Unresolved references categorized accurately
    reasons = {u.reason for u in graph.unresolved_refs}
    assert "missing_canvas_object:assignments" in reasons
    assert "stale_cross_course_ref" in reasons
    assert "unrewritten_same_course_ref" in reasons

    same_course = next(u for u in graph.unresolved_refs if u.reason == "unrewritten_same_course_ref")
    assert same_course.candidate_archive_relpath == "web_resources/Uploaded Media 2/Quiz_4.ipynb"


def test_sibling_version_edges_and_files_only_layout(tmp_path: Path) -> None:
    # 1. Sibling versions (-2 copy linked with unsuffixed older copy)
    zip_path = build_rich_synthetic_cartridge().write_zip(tmp_path / "course.imscc")
    graph = reconstruct_course_graph(
        parse_course_catalog(extract_cartridge(zip_path, tmp_path / "ws1"))
    )
    sibling_edges = [e for e in graph.edges if e.edge_type == EdgeType.SIBLING_VERSION]
    assert len(sibling_edges) >= 2  # Week 1 Slides + ProjectSpec

    # 2. Course with zero modules is detected as files_only
    b = SyntheticCartridgeBuilder()
    b.add_file("web_resources/Lecture1.pdf", make_minimal_pdf("Lec 1"))
    b.add_resource("gf1", "webcontent", ["web_resources/Lecture1.pdf"], href="web_resources/Lecture1.pdf")
    z2 = b.write_zip(tmp_path / "files_only.imscc")
    graph2 = reconstruct_course_graph(
        parse_course_catalog(extract_cartridge(z2, tmp_path / "ws2"))
    )
    assert graph2.course_layout_profile == "files_only"
    assert graph2.reachability["file:gf1"] == ReachabilityTier.TIER_4_ORPHAN_FILE


def test_noop_classifier_conforms_to_protocol() -> None:
    classifier = NoOpClassifier()
    assert isinstance(classifier, ContentClassifier)
    signal = classifier.classify(
        ClassificationInput(
            resource_id="file:gf1",
            resource_type=ResourceType.FILE_ASSET,
            title="Lecture1.pdf",
            reachability_tier=ReachabilityTier.TIER_4_ORPHAN_FILE,
        )
    )
    assert signal.suggested_role == "ambiguous"
    assert signal.confidence == 0.0
    assert signal.provider == "noop"


def test_bare_text_secret_urls_are_redacted(tmp_path: Path) -> None:
    b = SyntheticCartridgeBuilder()
    b.add_file(
        "wiki_content/page.html",
        """<html><head>
<title>Office Hours</title>
<meta name="identifier" content="gw1"/>
<meta name="workflow_state" content="active"/>
<meta name="front_page" content="true"/>
</head><body>
<p>Join at https://uni.zoom.us/j/987654321?pwd=RAWTEXTPWD and invite https://app.datacamp.com/groups/shared_links/BAREKEY</p>
</body></html>""",
    )
    b.add_resource("gw1", "webcontent", ["wiki_content/page.html"], href="wiki_content/page.html")
    zpath = b.write_zip(tmp_path / "bare_secrets.imscc")
    graph = reconstruct_course_graph(
        parse_course_catalog(extract_cartridge(zpath, tmp_path / "ws"))
    )
    sanitized = graph.sanitized_html_by_resource["wiki:gw1"]
    assert "987654321" not in sanitized
    assert "RAWTEXTPWD" not in sanitized
    assert "BAREKEY" not in sanitized
    assert any(r.field == "text_node" and r.kind == "conferencing_url" for r in graph.redactions)
    assert any(r.field == "text_node" and r.kind == "shared_link_token" for r in graph.redactions)
