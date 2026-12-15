"""Tests for Stage 1: safe archive extraction and content-addressed blob staging."""

from __future__ import annotations

import stat
import unicodedata
import zipfile
from pathlib import Path

import pytest

from cognita.ingestion.canvas import (
    ArchiveSecurityError,
    ExtractionLimits,
    extract_cartridge,
    read_staged_bytes,
    resolve_staged_file,
    validate_member_path,
)
from tests.canvas_ingestion.conftest import (
    build_rich_synthetic_cartridge,
    make_minimal_pdf,
    make_nested_zip,
)


def test_extract_zip_and_directory_parity(tmp_path: Path) -> None:
    builder = build_rich_synthetic_cartridge()
    zip_path = builder.write_zip(tmp_path / "course.imscc")
    dir_path = builder.write_dir(tmp_path / "extracted_dir")

    res_zip = extract_cartridge(zip_path, tmp_path / "ws_zip")
    res_dir = extract_cartridge(dir_path, tmp_path / "ws_dir")

    assert res_zip.source_kind == "zip"
    assert res_dir.source_kind == "directory"
    assert set(res_zip.files.keys()) == set(res_dir.files.keys())
    assert res_zip.unique_blob_count == res_dir.unique_blob_count
    # ProjectSpec.pdf and ProjectSpec-1.pdf share identical bytes
    assert res_zip.duplicate_file_count >= 1


def test_preserves_unicode_u202f_and_trailing_spaces(tmp_path: Path) -> None:
    builder = build_rich_synthetic_cartridge()
    zip_path = builder.write_zip(tmp_path / "course.imscc")
    res = extract_cartridge(zip_path, tmp_path / "ws")

    u202f_path = "web_resources/Uploaded Media 2/Screenshot 2026-01-15 at 5.01.46\u202fPM.png"
    trailing_space_path = "web_resources/Uploaded Media 2/Week 1 Slides .pdf"

    assert resolve_staged_file(res, u202f_path) is not None
    # Normal ASCII space must NOT falsely match U+202F
    assert resolve_staged_file(res, u202f_path.replace("\u202f", " ")) is None

    assert resolve_staged_file(res, trailing_space_path) is not None
    assert resolve_staged_file(res, "web_resources/Uploaded Media 2/Week 1 Slides.pdf") is None

    # NFD query resolves to NFC-indexed staged path
    nfd_name = unicodedata.normalize("NFD", "web_resources/café.pdf")
    nfc_name = unicodedata.normalize("NFC", "web_resources/café.pdf")
    z2 = tmp_path / "unicode.imscc"
    with zipfile.ZipFile(z2, "w") as zf:
        zf.writestr(nfc_name, make_minimal_pdf("cafe"))
    res2 = extract_cartridge(z2, tmp_path / "ws2")
    assert resolve_staged_file(res2, nfd_name) is not None
    assert read_staged_bytes(res2, nfd_name).startswith(b"%PDF-1.4")


def test_nested_zip_read_only_peek_without_unpacking(tmp_path: Path) -> None:
    builder = build_rich_synthetic_cartridge()
    zip_path = builder.write_zip(tmp_path / "course.imscc")
    ws = tmp_path / "ws"
    res = extract_cartridge(zip_path, ws)

    rec = resolve_staged_file(res, "web_resources/Uploaded Media 2/starter.zip")
    assert rec is not None
    assert rec.nested_archive is not None
    assert rec.nested_archive.entry_count == 3
    assert rec.nested_archive.junk_entry_count == 1
    assert ".ipynb" in rec.nested_archive.extensions
    assert ".pdf" in rec.nested_archive.extensions
    assert rec.nested_archive.contains_safety_keywords is True
    # Confirm nested archive was NOT unpacked into workspace
    assert not any(ws.rglob("solution_key.pdf"))


def test_corrupt_nested_zip_records_error_without_crashing(tmp_path: Path) -> None:
    zpath = tmp_path / "bad_nested.imscc"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("web_resources/broken.zip", b"not-a-valid-zip-stream")
    res = extract_cartridge(zpath, tmp_path / "ws")
    rec = resolve_staged_file(res, "web_resources/broken.zip")
    assert rec is not None
    assert rec.nested_archive is not None
    assert rec.nested_archive.error is not None


@pytest.mark.parametrize(
    "bad_path",
    [
        "../evil.txt",
        "web_resources/../../etc/passwd",
        "/etc/passwd",
        "C:/Windows/System32/cmd.exe",
        "web_resources\\evil.txt",
        "file\x00name.txt",
        "",
    ],
)
def test_validate_member_path_blocks_traversal(bad_path: str) -> None:
    with pytest.raises(ArchiveSecurityError):
        validate_member_path(bad_path)


def test_zip_slip_archive_rejected(tmp_path: Path) -> None:
    zpath = tmp_path / "slip.imscc"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("../escape.txt", b"boom")
    with pytest.raises(ArchiveSecurityError, match="traversal"):
        extract_cartridge(zpath, tmp_path / "ws")


def test_zip_symlink_rejected(tmp_path: Path) -> None:
    zpath = tmp_path / "symlink.imscc"
    with zipfile.ZipFile(zpath, "w") as zf:
        info = zipfile.ZipInfo("web_resources/link.txt")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, b"/etc/passwd")
    with pytest.raises(ArchiveSecurityError, match="Symlink"):
        extract_cartridge(zpath, tmp_path / "ws")


def test_zip_bomb_limits_enforced(tmp_path: Path) -> None:
    # 1. File-size limit
    zpath = tmp_path / "big.imscc"
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("web_resources/zeros.bin", b"\x00" * 50_000)

    with pytest.raises(ArchiveSecurityError, match="exceeds limit"):
        extract_cartridge(
            zpath,
            tmp_path / "ws_size",
            limits=ExtractionLimits(max_file_bytes=10_000),
        )

    # 2. Compression-ratio guard
    zpath2 = tmp_path / "bomb.imscc"
    with zipfile.ZipFile(zpath2, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("web_resources/ratio.bin", b"A" * 200_000)

    with pytest.raises(ArchiveSecurityError, match="compression ratio"):
        extract_cartridge(
            zpath2,
            tmp_path / "ws_ratio",
            limits=ExtractionLimits(
                max_compression_ratio=20.0,
                compression_ratio_min_bytes=10_000,
            ),
        )

    # 3. Entry count cap
    zpath3 = tmp_path / "many.imscc"
    with zipfile.ZipFile(zpath3, "w") as zf:
        for i in range(6):
            zf.writestr(f"f{i}.txt", b"x")

    with pytest.raises(ArchiveSecurityError, match="entry count"):
        extract_cartridge(
            zpath3,
            tmp_path / "ws_entries",
            limits=ExtractionLimits(max_entries=5),
        )


def test_mime_detection_preserves_ooxml_docx(tmp_path: Path) -> None:
    # A valid ZIP with .docx extension should be classified as Word MIME, not generic application/zip
    zpath = tmp_path / "ooxml.imscc"
    docx_bytes = make_nested_zip({"[Content_Types].xml": b"<Types/>"})
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("web_resources/handout.docx", docx_bytes)
    res = extract_cartridge(zpath, tmp_path / "ws")
    rec = resolve_staged_file(res, "web_resources/handout.docx")
    assert rec is not None
    assert (
        rec.mime_type
        == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert rec.nested_archive is None
