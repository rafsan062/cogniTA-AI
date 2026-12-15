"""Tests for Stage 2: XXE-safe cartridge and Canvas metadata parsing."""

from __future__ import annotations

import zipfile
from pathlib import Path

from cognita.ingestion.canvas import extract_cartridge, parse_course_catalog
from tests.canvas_ingestion.conftest import build_rich_synthetic_cartridge


def test_parse_rich_synthetic_cartridge(tmp_path: Path) -> None:
    zip_path = build_rich_synthetic_cartridge().write_zip(tmp_path / "course.imscc")
    extraction = extract_cartridge(zip_path, tmp_path / "ws")
    catalog = parse_course_catalog(extraction)

    # Course identity
    assert catalog.course_identity.title == "CS 501 Applied ML"
    assert catalog.course_identity.course_code == "CS 501"
    assert catalog.course_identity.canvas_course_id == "9001"
    assert catalog.course_identity.canvas_domain == "canvas.example.edu"
    assert catalog.course_identity.default_view == "wiki"
    assert catalog.course_identity.license == "private"
    assert catalog.manifest.missing_on_disk == ()

    # Modules
    assert len(catalog.modules) == 1
    assert catalog.modules[0].title == "Week 1: Foundations"
    assert catalog.modules[0].items[0].identifierref == "gwiki_w1"

    # Rubrics (HTML entities unescaped)
    assert "grub1" in catalog.rubrics
    assert catalog.rubrics["grub1"].criteria[0].long_description == "Explain students' findings."

    # Wiki pages (authoritative <meta> workflow_state & front_page)
    assert catalog.wiki_pages["gwiki_home"].is_front_page is True
    assert catalog.wiki_pages["gwiki_unpub"].workflow_state == "unpublished"
    assert catalog.wiki_pages["gwiki_policies"].workflow_state == "active"

    # Assignments
    assign = catalog.assignments["gassign1"]
    assert assign.points_possible == 20.0
    assert assign.rubric_id == "grub1"
    assert assign.submission_types == ("online_text_entry", "online_upload")

    # Discussions vs announcements & tri-ID preservation
    graded = catalog.discussions["gdisc_topic_1"]
    assert graded.kind == "discussion"
    assert graded.is_graded is True
    assert graded.topic_meta_id == "gdisc_meta_1"
    assert graded.nested_assignment_id == "gdisc_assign_1"
    assert "<p>Discuss overfitting.</p>" in graded.raw_html

    ann = catalog.discussions["gann_topic_1"]
    assert ann.kind == "announcement"
    assert ann.is_graded is False

    # Files metadata applies visibility flags without excluding hidden folders
    slides = catalog.file_assets["gfile_lec1_v2"]
    assert slides.visibility.hidden is True
    assert slides.visibility.folder_hidden is True
    assert slides.visibility.display_name == "Week 1 Slides-2.pdf"

    # Calendar events preserve dateless flag
    assert len(catalog.calendar_events) == 1
    assert catalog.calendar_events[0].has_dates is False


def test_quiz_strips_access_code_and_never_exposes_answer_keys(tmp_path: Path) -> None:
    zip_path = build_rich_synthetic_cartridge().write_zip(tmp_path / "course.imscc")
    extraction = extract_cartridge(zip_path, tmp_path / "ws")
    catalog = parse_course_catalog(extraction)

    quiz = catalog.quizzes["gquiz1"]
    # Publication state comes from nested <assignment>, NOT <available>false</available>
    assert quiz.workflow_state == "published"
    assert quiz.available_flag is False
    assert quiz.has_access_code is True
    assert quiz.question_count == 1
    assert quiz.question_types == {"multiple_choice_question": 1}
    assert quiz.contains_answer_key is True
    assert quiz.stripped_answer_key_elements == 2  # respcondition + itemfeedback

    # Verify neither the access code nor the QTI answer key appears anywhere in serialized JSON
    serialized = catalog.model_dump_json()
    assert "SECRETQUIZ123" not in serialized
    assert "CORRECT_ANSWER_SECRET" not in serialized
    assert "Secret explanation" not in serialized


def test_xxe_payload_in_manifest_is_blocked(tmp_path: Path) -> None:
    xxe_xml = b"""<?xml version="1.0"?>
<!DOCTYPE foo [
  <!ENTITY xxe SYSTEM "file:///etc/passwd">
]>
<manifest identifier="gxxe"><metadata><schema>&xxe;</schema></metadata></manifest>
"""
    zpath = tmp_path / "xxe.imscc"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("imsmanifest.xml", xxe_xml)

    extraction = extract_cartridge(zpath, tmp_path / "ws")
    catalog = parse_course_catalog(extraction)
    assert any(d.code == "INVALID_MANIFEST_XML" for d in catalog.diagnostics)
