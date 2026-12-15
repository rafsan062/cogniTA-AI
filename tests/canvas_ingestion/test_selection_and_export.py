"""Tests for Stages 4–5: deterministic V1 selection, security invariants, overrides, and export."""

from __future__ import annotations

import json
from pathlib import Path

from cognita.ingestion.canvas import (
    ARTIFACT_FILENAMES,
    ClassificationInput,
    ClassificationSignal,
    IngestionManifest,
    IngestionRequest,
    OverrideEntry,
    OverrideManifest,
    SelectionDisposition,
    extract_cartridge,
    ingest_canvas_course,
    load_override_manifest,
    parse_course_catalog,
    reconstruct_course_graph,
    select_course_content,
)
from tests.canvas_ingestion.conftest import (
    SyntheticCartridgeBuilder,
    build_rich_synthetic_cartridge,
    make_minimal_pdf,
    make_minimal_png,
    make_nested_zip,
)


def test_v1_strict_scope_and_doc_docx_pptx_support(tmp_path: Path) -> None:
    b = build_rich_synthetic_cartridge()
    # Add .doc, .docx, .pptx, .csv, .ipynb linked from an active wiki page
    b.add_file("web_resources/Docs/syllabus.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1legacy-doc")
    b.add_resource("gfile_doc", "webcontent", ["web_resources/Docs/syllabus.doc"], href="web_resources/Docs/syllabus.doc")

    docx_bytes = make_nested_zip({"[Content_Types].xml": b"<Types/>"})
    b.add_file("web_resources/Docs/guide.docx", docx_bytes)
    b.add_resource("gfile_docx", "webcontent", ["web_resources/Docs/guide.docx"], href="web_resources/Docs/guide.docx")

    pptx_bytes = make_nested_zip({"[Content_Types].xml": b"<Types/>", "ppt/slides/slide1.xml": b"<s/>"})
    b.add_file("web_resources/Docs/deck.pptx", pptx_bytes)
    b.add_resource("gfile_pptx", "webcontent", ["web_resources/Docs/deck.pptx"], href="web_resources/Docs/deck.pptx")

    b.add_file("web_resources/Data/dataset.csv", "x,y\n1,2\n")
    b.add_resource("gfile_csv", "webcontent", ["web_resources/Data/dataset.csv"], href="web_resources/Data/dataset.csv")

    b.add_file("web_resources/Labs/lab1.ipynb", '{"cells": []}')
    b.add_resource("gfile_nb", "webcontent", ["web_resources/Labs/lab1.ipynb"], href="web_resources/Labs/lab1.ipynb")

    # Link all of them from active policies page
    b.add_file(
        "wiki_content/policies.html",
        """<html><head>
<title>Course Policies</title>
<meta name="identifier" content="gwiki_policies"/>
<meta name="workflow_state" content="active"/>
</head><body>
<h1>Resources</h1>
<a href="$IMS-CC-FILEBASE$/Docs/syllabus.doc">Legacy Word Doc</a>
<a href="$IMS-CC-FILEBASE$/Docs/guide.docx">Word Guide</a>
<a href="$IMS-CC-FILEBASE$/Docs/deck.pptx">Slides Deck</a>
<a href="$IMS-CC-FILEBASE$/Data/dataset.csv">Dataset</a>
<a href="$IMS-CC-FILEBASE$/Labs/lab1.ipynb">Notebook</a>
</body></html>""",
    )

    zpath = b.write_zip(tmp_path / "v1_scope.imscc")
    out = ingest_canvas_course(
        IngestionRequest(source_path=str(zpath), workspace_dir=str(tmp_path / "ws"))
    )

    sel = out.selection
    included_paths = {sf.canonical_archive_relpath for sf in sel.selected_staged_files}

    # Included V1 document formats: .pdf, .pptx, .doc, .docx
    assert "web_resources/Docs/syllabus.doc" in included_paths
    assert "web_resources/Docs/guide.docx" in included_paths
    assert "web_resources/Docs/deck.pptx" in included_paths
    assert "web_resources/Uploaded Media 2/Week 1 Slides -2.pdf" in included_paths
    assert "web_resources/Uploaded Media 2/ProjectSpec.pdf" in included_paths

    # Excluded V1 modalities
    assert not any(p.endswith((".csv", ".ipynb", ".zip", ".png", ".jpg")) for p in included_paths)
    assert sel.decisions["discussion:gdisc_topic_1"].disposition == SelectionDisposition.AUTO_EXCLUDE
    assert sel.decisions["announcement:gann_topic_1"].disposition == SelectionDisposition.AUTO_EXCLUDE
    assert sel.decisions["event:0"].disposition == SelectionDisposition.AUTO_EXCLUDE
    assert sel.decisions["wiki:gwiki_unpub"].disposition == SelectionDisposition.AUTO_EXCLUDE

    # Quizzes and ambiguous unlinked instructional docs require review (fail-closed)
    assert sel.decisions["quiz:gquiz1"].disposition == SelectionDisposition.NEEDS_REVIEW
    assert sel.decisions["quiz:gquiz1"].effective_included is False
    assert sel.decisions["quiz:gquiz1"].is_restricted is True

    orphan_aid = out.graph.file_to_asset_id["gfile_orphan"]
    assert sel.decisions[orphan_aid].disposition == SelectionDisposition.NEEDS_REVIEW
    assert "AMBIGUOUS_UNLINKED_INSTRUCTIONAL_DOC" in sel.decisions[orphan_aid].reason_codes
    assert sel.decisions[orphan_aid].effective_included is False

    # Active pages and assignments included; rubric merged into HW1 markdown & metadata
    included_unit_ids = {u.unit_id for u in sel.selected_canvas_units}
    assert {"wiki:gwiki_home", "wiki:gwiki_w1", "wiki:gwiki_policies", "assignment:gassign1"} == included_unit_ids
    hw1 = next(u for u in sel.selected_canvas_units if u.unit_id == "assignment:gassign1")
    assert "Rubric: HW Rubric" in hw1.normalized_markdown
    assert hw1.structured_metadata["rubric"]["title"] == "HW Rubric"

    # Embedded educational visuals preserved on Week 1; decorative banner excluded
    w1 = next(u for u in sel.selected_canvas_units if u.unit_id == "wiki:gwiki_w1")
    vis_paths = {v.archive_relpath for v in w1.embedded_visuals}
    assert "web_resources/Uploaded Media 2/bias_variance_plot.png" in vis_paths
    assert "web_resources/Template Images/course_banner.png" not in vis_paths


def test_restricted_taint_blocks_duplicate_aliases_and_embedded_references(tmp_path: Path) -> None:
    """Ensure restricted bytes cannot sneak through a benign duplicate alias or <img> embed."""
    b = SyntheticCartridgeBuilder()

    # Identical PDF bytes stored both as restricted key AND benign-named active handout
    key_pdf_bytes = make_minimal_pdf("Secret Midterm Solution")
    b.add_file("web_resources/quizzes/Quiz1-Key.pdf", key_pdf_bytes)
    b.add_resource("gf_key", "webcontent", ["web_resources/quizzes/Quiz1-Key.pdf"], href="web_resources/quizzes/Quiz1-Key.pdf")

    b.add_file("web_resources/Uploaded Media 2/handout.pdf", key_pdf_bytes)
    b.add_resource("gf_alias", "webcontent", ["web_resources/Uploaded Media 2/handout.pdf"], href="web_resources/Uploaded Media 2/handout.pdf")

    # Restricted image embedded directly inside an active page via <img>
    restricted_img = make_minimal_png("answer-key-figure")
    b.add_file("web_resources/exam/midterm_answer_diagram.png", restricted_img)
    b.add_resource(
        "gf_bad_img",
        "webcontent",
        ["web_resources/exam/midterm_answer_diagram.png"],
        href="web_resources/exam/midterm_answer_diagram.png",
    )

    # Normal educational image
    good_img = make_minimal_png("gradient-descent-plot")
    b.add_file("web_resources/Uploaded Media 2/gradient_descent.png", good_img)
    b.add_resource(
        "gf_good_img",
        "webcontent",
        ["web_resources/Uploaded Media 2/gradient_descent.png"],
        href="web_resources/Uploaded Media 2/gradient_descent.png",
    )

    b.add_file(
        "wiki_content/week1.html",
        """<html><head>
<title>Week 1</title>
<meta name="identifier" content="gw1"/>
<meta name="workflow_state" content="active"/>
<meta name="front_page" content="true"/>
</head><body>
<h1>Week 1</h1>
<p><a href="$IMS-CC-FILEBASE$/Uploaded%20Media%202/handout.pdf">Benign Handout</a></p>
<p><img src="$IMS-CC-FILEBASE$/exam/midterm_answer_diagram.png" alt="Secret Diagram"/></p>
<p><img src="$IMS-CC-FILEBASE$/Uploaded%20Media%202/gradient_descent.png" alt="Gradient Descent"/></p>
</body></html>""",
    )
    b.add_resource("gw1", "webcontent", ["wiki_content/week1.html"], href="wiki_content/week1.html")

    zpath = b.write_zip(tmp_path / "taint.imscc")
    out = ingest_canvas_course(
        IngestionRequest(source_path=str(zpath), workspace_dir=str(tmp_path / "ws"))
    )

    # 1. Duplicate alias MUST inherit restricted taint and stay out of selected_staged_files
    shared_aid = out.graph.file_to_asset_id["gf_alias"]
    assert shared_aid == out.graph.file_to_asset_id["gf_key"]
    dec = out.selection.decisions[shared_aid]
    assert dec.is_restricted is True
    assert dec.disposition == SelectionDisposition.NEEDS_REVIEW
    assert dec.effective_included is False
    assert all(sf.asset_id != shared_aid for sf in out.selection.selected_staged_files)

    # 2. Parent Canvas page MUST NOT link restricted PDF or embed restricted image
    w1 = next(u for u in out.selection.selected_canvas_units if u.unit_id == "wiki:gw1")
    assert shared_aid not in w1.linked_asset_ids
    assert f"cognita://asset/{shared_aid}" not in w1.sanitized_html
    assert 'data-blocked-restricted="true"' in w1.sanitized_html

    bad_img_aid = out.graph.file_to_asset_id["gf_bad_img"]
    good_img_aid = out.graph.file_to_asset_id["gf_good_img"]
    vis_aids = {v.asset_id for v in w1.embedded_visuals}
    assert bad_img_aid not in vis_aids
    assert good_img_aid in vis_aids
    assert f"cognita://asset/{bad_img_aid}" not in w1.sanitized_html
    assert any(d.code == "BLOCKED_RESTRICTED_EMBEDDED_VISUAL" for d in out.selection.diagnostics)


def test_overrides_enforce_hash_and_explicit_restricted_approval(tmp_path: Path) -> None:
    zpath = build_rich_synthetic_cartridge().write_zip(tmp_path / "course.imscc")
    base = ingest_canvas_course(
        IngestionRequest(source_path=str(zpath), workspace_dir=str(tmp_path / "ws_base"))
    )

    orphan_aid = base.graph.file_to_asset_id["gfile_orphan"]
    orphan_sha = base.selection.decisions[orphan_aid].content_sha256
    quiz_sha = base.selection.decisions["quiz:gquiz1"].content_sha256
    slides_aid = base.graph.file_to_asset_id["gfile_lec1_v2"]
    slides_sha = base.selection.decisions[slides_aid].content_sha256
    disc_sha = base.selection.decisions["discussion:gdisc_topic_1"].content_sha256

    # Case A: Unapproved restricted override, wrong hash override, and out-of-scope override ALL rejected
    bad_overrides = OverrideManifest(
        overrides=(
            OverrideEntry(
                target_id="quiz:gquiz1",
                content_sha256=quiz_sha,
                action="approve",
                approved_by="prof@example.edu",
                approved_at="2026-12-14T16:00:00Z",
                rationale="Trying to approve quiz without explicit_restricted_approval",
                explicit_restricted_approval=False,
            ),
            OverrideEntry(
                target_id=orphan_aid,
                content_sha256="00000000deadbeef",
                action="approve",
                approved_by="prof@example.edu",
                approved_at="2026-12-14T16:00:00Z",
                rationale="Stale hash",
            ),
            OverrideEntry(
                target_id="discussion:gdisc_topic_1",
                content_sha256=disc_sha,
                action="approve",
                approved_by="prof@example.edu",
                approved_at="2026-12-14T16:00:00Z",
                rationale="Out of V1 scope",
            ),
        )
    )
    res_bad = ingest_canvas_course(
        IngestionRequest(
            source_path=str(zpath),
            workspace_dir=str(tmp_path / "ws_bad_ovr"),
            overrides=bad_overrides,
        )
    )
    assert res_bad.selection.decisions["quiz:gquiz1"].effective_included is False
    assert res_bad.selection.decisions["quiz:gquiz1"].override_rejected_reason == "restricted_requires_explicit_approval"
    assert res_bad.selection.decisions[orphan_aid].effective_included is False
    assert res_bad.selection.decisions[orphan_aid].override_rejected_reason == "hash_mismatch"
    assert res_bad.selection.decisions["discussion:gdisc_topic_1"].effective_included is False
    assert res_bad.selection.decisions["discussion:gdisc_topic_1"].override_rejected_reason == "out_of_v1_scope"
    assert res_bad.selection.summary.override_rejected_count == 3

    # Case B: Valid overrides (explicit restricted quiz approval + unlinked doc approval + slide exclusion)
    good_overrides = OverrideManifest(
        overrides=(
            OverrideEntry(
                target_id="quiz:gquiz1",
                content_sha256=quiz_sha,
                action="approve",
                approved_by="prof@example.edu",
                approved_at="2026-12-14T16:05:00Z",
                rationale="Expose sanitized quiz metadata only",
                explicit_restricted_approval=True,
            ),
            OverrideEntry(
                target_id=orphan_aid,
                content_sha256=orphan_sha,
                action="approve",
                approved_by="prof@example.edu",
                approved_at="2026-12-14T16:05:00Z",
                rationale="Supplemental course reading",
            ),
            OverrideEntry(
                target_id=slides_aid,
                content_sha256=slides_sha,
                action="exclude",
                approved_by="prof@example.edu",
                approved_at="2026-12-14T16:05:00Z",
                rationale="Draft deck replaced later",
            ),
        )
    )
    # Also test round-trip JSON loading via load_override_manifest
    ovr_file = tmp_path / "overrides.json"
    ovr_file.write_text(good_overrides.model_dump_json(indent=2), encoding="utf-8")
    loaded_ovr = load_override_manifest(ovr_file)

    res_good = ingest_canvas_course(
        IngestionRequest(
            source_path=str(zpath),
            workspace_dir=str(tmp_path / "ws_good_ovr"),
            overrides=loaded_ovr,
        )
    )
    assert res_good.selection.summary.override_applied_count == 3
    assert res_good.selection.decisions["quiz:gquiz1"].effective_included is True
    assert res_good.selection.decisions[orphan_aid].effective_included is True
    assert res_good.selection.decisions[slides_aid].effective_included is False

    # Even when quiz is explicitly approved, raw QTI answer keys & access_code NEVER leak into artifacts
    for artifact_path in res_good.artifact_paths.values():
        text = Path(artifact_path).read_text(encoding="utf-8")
        assert "SECRETQUIZ123" not in text
        assert "CORRECT_ANSWER_SECRET" not in text
        assert "Secret explanation" not in text


def test_pluggable_classifier_can_escalate_but_never_weaken_safety(tmp_path: Path) -> None:
    class _MockClassifier:
        def classify(self, item: ClassificationInput) -> ClassificationSignal:
            if item.title == "ProjectSpec.pdf":
                return ClassificationSignal(
                    suggested_role="solution_or_answer_key",
                    is_assessment_or_solution=True,
                    confidence=0.92,
                    rationale="Mock classifier detected solution prose",
                    provider="mock_ai",
                )
            return ClassificationSignal(
                suggested_role="lecture_slides",
                is_assessment_or_solution=False,
                confidence=0.99,
                rationale="Mock thinks everything else is safe",
                provider="mock_ai",
            )

    zpath = build_rich_synthetic_cartridge().write_zip(tmp_path / "course.imscc")
    ext = extract_cartridge(zpath, tmp_path / "ws")
    cat = parse_course_catalog(ext)
    graph = reconstruct_course_graph(cat)
    sel = select_course_content(graph, cat, classifier=_MockClassifier())

    # Classifier escalated ProjectSpec.pdf to NEEDS_REVIEW
    spec_aid = graph.file_to_asset_id["gfile_spec_a"]
    assert sel.decisions[spec_aid].disposition == SelectionDisposition.NEEDS_REVIEW
    assert sel.decisions[spec_aid].is_restricted is True
    assert sel.decisions[spec_aid].effective_included is False
    assert "CLASSIFIER_FLAGGED_ASSESSMENT_OR_SOLUTION" in sel.decisions[spec_aid].reason_codes

    # Classifier could NOT weaken Layer 1 safety on Quiz 1
    assert sel.decisions["quiz:gquiz1"].disposition == SelectionDisposition.NEEDS_REVIEW
    assert sel.decisions["quiz:gquiz1"].effective_included is False


def test_stage5_emits_valid_versioned_artifacts(tmp_path: Path) -> None:
    zpath = build_rich_synthetic_cartridge().write_zip(tmp_path / "course.imscc")
    ws = tmp_path / "ws_export"
    out = ingest_canvas_course(IngestionRequest(source_path=str(zpath), workspace_dir=str(ws)))

    for key, fname in ARTIFACT_FILENAMES.items():
        path = ws / fname
        assert path.is_file(), f"Missing artifact {fname}"
        assert out.artifact_paths[key] == str(path.resolve())

    # Round-trip parse manifest.v1.json
    manifest = IngestionManifest.model_validate_json((ws / "manifest.v1.json").read_text("utf-8"))
    assert manifest.schema_version == "1.0"
    assert len(manifest.selected_canvas_units) == len(out.selection.selected_canvas_units)
    assert len(manifest.selected_staged_files) == len(out.selection.selected_staged_files)

    # Verify JSONL line count matches selected_canvas_units and ZERO dangling cognita:// URIs exist
    import re

    valid_asset_uris = {f"cognita://asset/{sf.asset_id}" for sf in manifest.selected_staged_files}
    for u in manifest.selected_canvas_units:
        for vis in u.embedded_visuals:
            valid_asset_uris.add(f"cognita://asset/{vis.asset_id}")
    valid_node_uris = {f"cognita://node/{u.unit_id}" for u in manifest.selected_canvas_units}

    jsonl_lines = [
        line for line in (ws / "canvas_native.v1.jsonl").read_text("utf-8").splitlines() if line.strip()
    ]
    assert len(jsonl_lines) == len(manifest.selected_canvas_units)
    for line in jsonl_lines:
        parsed = json.loads(line)
        assert parsed["handoff_kind"] == "canvas_native"
        assert parsed["selection"]["effective_included"] is True
        for text_blob in (parsed["sanitized_html"], parsed["normalized_markdown"]):
            for uri in re.findall(r"cognita://asset/[a-zA-Z0-9:_-]+", text_blob):
                assert uri in valid_asset_uris, f"Dangling asset URI {uri!r} in {parsed['unit_id']}"
            for uri in re.findall(r"cognita://node/[a-zA-Z0-9:_-]+", text_blob):
                assert uri in valid_node_uris, f"Dangling node URI {uri!r} in {parsed['unit_id']}"

    # Verify review_queue.v1.json and exclusion_audit.v1.json are valid JSON lists
    rq = json.loads((ws / "review_queue.v1.json").read_text("utf-8"))
    ea = json.loads((ws / "exclusion_audit.v1.json").read_text("utf-8"))
    assert len(rq) == manifest.summary.needs_review_count
    assert len(ea) == manifest.summary.auto_exclude_count
