"""Stage 1: Safe archive extraction and content-addressed blob staging.

Accepts either a Canvas ``.imscc`` ZIP archive or a pre-extracted directory,
neutralizes archive security hazards (zip slip, symlinks, zip bombs), preserves
exact Unicode archive paths (including ``U+202F`` and trailing spaces), performs
read-only central-directory inspection of nested ``.zip`` files, and writes
immutable file blobs keyed by SHA-256.
"""

from __future__ import annotations

import hashlib
import mimetypes
import os
import re
import stat
import tempfile
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

import filetype

from cognita.ingestion.canvas.models import (
    DiagnosticEvent,
    DiagnosticSeverity,
    ExtractionLimits,
    ExtractionResult,
    NestedArchiveSummary,
    StagedFileRecord,
)

_CHUNK_SIZE = 64 * 1024
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_SAFETY_KEYWORD_RE = re.compile(
    r"(?:^|[_\-\s/.])(key|keys|answer|answers|solution|solutions|soln|completed|exam|midterm|final)(?:$|[_\-\s/.])",
    re.IGNORECASE,
)

_OOXML_MIMES: dict[str, str] = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

_LEGACY_OFFICE_MIMES: dict[str, str] = {
    ".doc": "application/msword",
    ".ppt": "application/vnd.ms-powerpoint",
    ".xls": "application/vnd.ms-excel",
}

_TEXT_EXTENSION_MIMES: dict[str, str] = {
    ".html": "text/html",
    ".htm": "text/html",
    ".xml": "application/xml",
    ".qti": "application/xml",
    ".ipynb": "application/x-ipynb+json",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".txt": "text/plain",
    ".json": "application/json",
    ".py": "text/x-python",
}


class ArchiveSecurityError(ValueError):
    """Raised when an archive violates extraction safety constraints."""


def validate_member_path(raw_name: str) -> str:
    """Validate and normalize a ZIP member path, blocking traversal attacks.

    Exact Unicode characters (e.g., U+202F) and whitespace (e.g., trailing
    spaces before extensions) are intentionally preserved.
    """
    if not raw_name or "\x00" in raw_name:
        raise ArchiveSecurityError(f"Invalid archive member path: {raw_name!r}")
    if "\\" in raw_name:
        raise ArchiveSecurityError(
            f"Backslash path separator rejected in archive member: {raw_name!r}"
        )
    if raw_name.startswith("/") or _WINDOWS_DRIVE_RE.match(raw_name):
        raise ArchiveSecurityError(
            f"Absolute or drive-prefixed path rejected: {raw_name!r}"
        )

    parts = raw_name.split("/")
    cleaned_parts: list[str] = []
    for part in parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise ArchiveSecurityError(
                f"Path traversal segment '..' rejected in archive member: {raw_name!r}"
            )
        cleaned_parts.append(part)

    if not cleaned_parts:
        raise ArchiveSecurityError(f"Empty normalized archive member path: {raw_name!r}")

    return "/".join(cleaned_parts)


def _check_zip_member_mode(info: zipfile.ZipInfo) -> None:
    """Reject symlinks and special non-regular files stored in ZIP UNIX attrs."""
    unix_mode = info.external_attr >> 16
    if unix_mode == 0:
        return
    file_type = stat.S_IFMT(unix_mode)
    if file_type == 0:
        return
    if stat.S_ISLNK(unix_mode):
        raise ArchiveSecurityError(
            f"Symlink entry rejected in archive: {info.filename!r}"
        )
    if not stat.S_ISREG(unix_mode):
        raise ArchiveSecurityError(
            f"Non-regular file entry rejected in archive (mode={oct(unix_mode)}): {info.filename!r}"
        )


def _is_os_junk_path(relpath: str) -> bool:
    parts = PurePosixPath(relpath).parts
    return any(p in ("__MACOSX", ".DS_Store") for p in parts)


def _extract_extension(relpath: str) -> str:
    name = PurePosixPath(relpath).name
    lower = name.lower()
    if lower.endswith(".xml.qti"):
        return ".xml.qti"
    return PurePosixPath(lower).suffix


def _detect_mime_type(blob_path: Path, relpath: str, extension: str) -> str:
    ext_suffix = PurePosixPath(relpath.lower()).suffix
    guessed = filetype.guess_mime(str(blob_path))

    if guessed == "application/zip" and ext_suffix in _OOXML_MIMES:
        return _OOXML_MIMES[ext_suffix]
    if ext_suffix in _LEGACY_OFFICE_MIMES and guessed in (
        None,
        "application/x-msi",
        "application/octet-stream",
        "application/msword",
    ):
        return _LEGACY_OFFICE_MIMES[ext_suffix]
    if guessed:
        return guessed
    if ext_suffix in _OOXML_MIMES:
        return _OOXML_MIMES[ext_suffix]
    if ext_suffix in _LEGACY_OFFICE_MIMES:
        return _LEGACY_OFFICE_MIMES[ext_suffix]
    if ext_suffix in _TEXT_EXTENSION_MIMES:
        return _TEXT_EXTENSION_MIMES[ext_suffix]

    mime, _ = mimetypes.guess_type(PurePosixPath(relpath).name)
    return mime or "application/octet-stream"


def _peek_nested_zip(blob_path: Path, max_entries: int) -> NestedArchiveSummary:
    """Read-only central-directory inspection of a nested ZIP archive."""
    try:
        with zipfile.ZipFile(blob_path, "r") as zf:
            infos = zf.infolist()
            entry_count = len(infos)
            uncompressed_bytes = 0
            extensions: set[str] = set()
            junk_count = 0
            sample_names: list[str] = []
            has_safety_kw = False

            for info in infos[:max_entries]:
                uncompressed_bytes += info.file_size
                name = info.filename
                is_junk = (
                    "__MACOSX" in name
                    or name.endswith(".DS_Store")
                    or "/.DS_Store" in name
                    or ".ipynb_checkpoints" in name
                )
                if is_junk:
                    junk_count += 1
                    continue
                if info.is_dir():
                    continue
                ext = PurePosixPath(name.lower()).suffix
                if ext:
                    extensions.add(ext)
                if len(sample_names) < 20:
                    sample_names.append(name)
                if _SAFETY_KEYWORD_RE.search(name):
                    has_safety_kw = True

            return NestedArchiveSummary(
                entry_count=entry_count,
                uncompressed_bytes=uncompressed_bytes,
                extensions=tuple(sorted(extensions)),
                junk_entry_count=junk_count,
                member_names_sample=tuple(sample_names),
                contains_safety_keywords=has_safety_kw,
            )
    except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
        return NestedArchiveSummary(
            entry_count=0,
            uncompressed_bytes=0,
            error=f"{type(exc).__name__}: {exc}",
        )


def _commit_temp_blob(temp_path: Path, blobs_dir: Path, digest: str) -> Path:
    """Atomically store a staged blob under blobs/<sha256[:2]>/<sha256>."""
    shard_dir = blobs_dir / digest[:2]
    shard_dir.mkdir(parents=True, exist_ok=True)
    final_path = shard_dir / digest
    if final_path.exists():
        temp_path.unlink(missing_ok=True)
        return final_path
    os.replace(temp_path, final_path)
    return final_path


def _stage_from_zip(
    source_path: Path,
    workspace_dir: Path,
    blobs_dir: Path,
    limits: ExtractionLimits,
) -> ExtractionResult:
    diagnostics: list[DiagnosticEvent] = []
    files: dict[str, StagedFileRecord] = {}
    nfc_index: dict[str, str] = {}
    blob_paths_map: dict[str, list[str]] = {}
    total_bytes = 0

    try:
        zf = zipfile.ZipFile(source_path, "r")
    except zipfile.BadZipFile as exc:
        raise ArchiveSecurityError(f"Not a valid ZIP/IMSCC archive: {exc}") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > limits.max_entries:
            raise ArchiveSecurityError(
                f"Archive entry count {len(infos)} exceeds limit {limits.max_entries}"
            )

        # Pre-check declared sizes (streaming enforcement follows below)
        declared_total = 0
        for info in infos:
            if info.is_dir():
                continue
            if info.file_size > limits.max_file_bytes:
                raise ArchiveSecurityError(
                    f"Declared size {info.file_size} for {info.filename!r} exceeds limit {limits.max_file_bytes}"
                )
            declared_total += info.file_size
        if declared_total > limits.max_total_bytes:
            raise ArchiveSecurityError(
                f"Declared total size {declared_total} exceeds limit {limits.max_total_bytes}"
            )

        for info in infos:
            if info.is_dir():
                continue

            _check_zip_member_mode(info)
            relpath = validate_member_path(info.filename)

            if _is_os_junk_path(relpath):
                diagnostics.append(
                    DiagnosticEvent(
                        stage="extraction",
                        severity=DiagnosticSeverity.INFO,
                        code="SKIPPED_OS_JUNK",
                        message=f"Skipped OS metadata entry: {relpath}",
                        archive_relpath=relpath,
                    )
                )
                continue

            if relpath in files:
                diagnostics.append(
                    DiagnosticEvent(
                        stage="extraction",
                        severity=DiagnosticSeverity.WARNING,
                        code="DUPLICATE_ZIP_MEMBER",
                        message=f"Duplicate member path in archive; keeping latest entry: {relpath}",
                        archive_relpath=relpath,
                    )
                )

            hasher = hashlib.sha256()
            written = 0
            fd, tmp_name = tempfile.mkstemp(prefix=".stage-", dir=blobs_dir)
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as out_f, zf.open(info, "r") as in_f:
                    while True:
                        chunk = in_f.read(_CHUNK_SIZE)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > limits.max_file_bytes:
                            raise ArchiveSecurityError(
                                f"Streamed size for {relpath!r} exceeded limit {limits.max_file_bytes}"
                            )
                        if total_bytes + written > limits.max_total_bytes:
                            raise ArchiveSecurityError(
                                f"Cumulative extracted size exceeded limit {limits.max_total_bytes}"
                            )
                        if (
                            written >= limits.compression_ratio_min_bytes
                            and info.compress_size > 0
                            and (written / info.compress_size) > limits.max_compression_ratio
                        ):
                            raise ArchiveSecurityError(
                                f"Suspicious compression ratio ({written / info.compress_size:.1f}x) "
                                f"for {relpath!r} exceeds limit {limits.max_compression_ratio}x"
                            )
                        hasher.update(chunk)
                        out_f.write(chunk)
            except BaseException:
                tmp_path.unlink(missing_ok=True)
                raise

            digest = hasher.hexdigest()
            final_blob = _commit_temp_blob(tmp_path, blobs_dir, digest)
            total_bytes += written

            record = _build_staged_record(
                relpath=relpath,
                digest=digest,
                byte_size=written,
                final_blob=final_blob,
                workspace_dir=workspace_dir,
                limits=limits,
            )
            files[relpath] = record
            nfc_index.setdefault(record.nfc_relpath, relpath)
            blob_paths_map.setdefault(digest, []).append(relpath)

    return _finalize_extraction_result(
        source_kind="zip",
        source_path=source_path,
        workspace_dir=workspace_dir,
        blobs_dir=blobs_dir,
        files=files,
        nfc_index=nfc_index,
        blob_paths_map=blob_paths_map,
        total_bytes=total_bytes,
        diagnostics=diagnostics,
    )


def _stage_from_directory(
    source_path: Path,
    workspace_dir: Path,
    blobs_dir: Path,
    limits: ExtractionLimits,
) -> ExtractionResult:
    diagnostics: list[DiagnosticEvent] = []
    files: dict[str, StagedFileRecord] = {}
    nfc_index: dict[str, str] = {}
    blob_paths_map: dict[str, list[str]] = {}
    total_bytes = 0
    root_resolved = source_path.resolve()

    entry_count = 0
    for dirpath, dirnames, filenames in os.walk(source_path, followlinks=False):
        dirnames.sort()
        filenames.sort()
        current_dir = Path(dirpath)

        # Prune symlinked subdirectories
        safe_dirs: list[str] = []
        for dname in dirnames:
            dpath = current_dir / dname
            if dpath.is_symlink():
                diagnostics.append(
                    DiagnosticEvent(
                        stage="extraction",
                        severity=DiagnosticSeverity.WARNING,
                        code="SKIPPED_SYMLINK_DIR",
                        message=f"Skipped symlinked directory: {dpath}",
                    )
                )
                continue
            safe_dirs.append(dname)
        dirnames[:] = safe_dirs

        for fname in filenames:
            fpath = current_dir / fname
            if fpath.is_symlink():
                diagnostics.append(
                    DiagnosticEvent(
                        stage="extraction",
                        severity=DiagnosticSeverity.WARNING,
                        code="SKIPPED_SYMLINK_FILE",
                        message=f"Skipped symlinked file: {fpath}",
                    )
                )
                continue

            resolved = fpath.resolve()
            try:
                resolved.relative_to(root_resolved)
            except ValueError as exc:
                raise ArchiveSecurityError(
                    f"File escapes source directory boundary: {fpath}"
                ) from exc

            relpath = fpath.relative_to(source_path).as_posix()
            if _is_os_junk_path(relpath):
                diagnostics.append(
                    DiagnosticEvent(
                        stage="extraction",
                        severity=DiagnosticSeverity.INFO,
                        code="SKIPPED_OS_JUNK",
                        message=f"Skipped OS metadata file: {relpath}",
                        archive_relpath=relpath,
                    )
                )
                continue

            entry_count += 1
            if entry_count > limits.max_entries:
                raise ArchiveSecurityError(
                    f"Directory entry count exceeded limit {limits.max_entries}"
                )

            hasher = hashlib.sha256()
            written = 0
            fd, tmp_name = tempfile.mkstemp(prefix=".stage-", dir=blobs_dir)
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as out_f, fpath.open("rb") as in_f:
                    while True:
                        chunk = in_f.read(_CHUNK_SIZE)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > limits.max_file_bytes:
                            raise ArchiveSecurityError(
                                f"File size for {relpath!r} exceeded limit {limits.max_file_bytes}"
                            )
                        if total_bytes + written > limits.max_total_bytes:
                            raise ArchiveSecurityError(
                                f"Cumulative staged size exceeded limit {limits.max_total_bytes}"
                            )
                        hasher.update(chunk)
                        out_f.write(chunk)
            except BaseException:
                tmp_path.unlink(missing_ok=True)
                raise

            digest = hasher.hexdigest()
            final_blob = _commit_temp_blob(tmp_path, blobs_dir, digest)
            total_bytes += written

            record = _build_staged_record(
                relpath=relpath,
                digest=digest,
                byte_size=written,
                final_blob=final_blob,
                workspace_dir=workspace_dir,
                limits=limits,
            )
            files[relpath] = record
            nfc_index.setdefault(record.nfc_relpath, relpath)
            blob_paths_map.setdefault(digest, []).append(relpath)

    return _finalize_extraction_result(
        source_kind="directory",
        source_path=source_path,
        workspace_dir=workspace_dir,
        blobs_dir=blobs_dir,
        files=files,
        nfc_index=nfc_index,
        blob_paths_map=blob_paths_map,
        total_bytes=total_bytes,
        diagnostics=diagnostics,
    )


def _build_staged_record(
    *,
    relpath: str,
    digest: str,
    byte_size: int,
    final_blob: Path,
    workspace_dir: Path,
    limits: ExtractionLimits,
) -> StagedFileRecord:
    extension = _extract_extension(relpath)
    mime_type = _detect_mime_type(final_blob, relpath, extension)
    nested_summary: NestedArchiveSummary | None = None
    if extension == ".zip" or mime_type == "application/zip":
        nested_summary = _peek_nested_zip(final_blob, limits.nested_zip_max_peek_entries)

    return StagedFileRecord(
        archive_relpath=relpath,
        nfc_relpath=unicodedata.normalize("NFC", relpath),
        sha256=digest,
        byte_size=byte_size,
        extension=extension,
        mime_type=mime_type,
        staged_blob_relpath=final_blob.relative_to(workspace_dir).as_posix(),
        nested_archive=nested_summary,
    )


def _finalize_extraction_result(
    *,
    source_kind: str,
    source_path: Path,
    workspace_dir: Path,
    blobs_dir: Path,
    files: dict[str, StagedFileRecord],
    nfc_index: dict[str, str],
    blob_paths_map: dict[str, list[str]],
    total_bytes: int,
    diagnostics: list[DiagnosticEvent],
) -> ExtractionResult:
    unique_blobs = len(blob_paths_map)
    duplicate_files = len(files) - unique_blobs
    return ExtractionResult(
        source_kind=source_kind,  # type: ignore[arg-type]
        source_path=str(source_path.resolve()),
        workspace_dir=str(workspace_dir.resolve()),
        blobs_dir=str(blobs_dir.resolve()),
        files=files,
        nfc_index=nfc_index,
        blob_to_paths={k: tuple(sorted(v)) for k, v in blob_paths_map.items()},
        total_bytes=total_bytes,
        unique_blob_count=unique_blobs,
        duplicate_file_count=duplicate_files,
        diagnostics=tuple(diagnostics),
    )


def extract_cartridge(
    source_path: Path | str,
    workspace_dir: Path | str,
    limits: ExtractionLimits | None = None,
) -> ExtractionResult:
    """Safely extract or stage a Canvas IMSCC archive or extracted directory.

    Files are written immutably to ``<workspace_dir>/blobs/<sha256[:2]>/<sha256>``.
    Exact Unicode archive paths are preserved in the returned ``ExtractionResult``.
    """
    src = Path(source_path)
    if not src.exists():
        raise FileNotFoundError(f"Cartridge source does not exist: {src}")

    ws = Path(workspace_dir)
    blobs_dir = ws / "blobs"
    blobs_dir.mkdir(parents=True, exist_ok=True)
    effective_limits = limits or ExtractionLimits()

    if src.is_dir():
        return _stage_from_directory(src, ws, blobs_dir, effective_limits)
    if src.is_file():
        return _stage_from_zip(src, ws, blobs_dir, effective_limits)
    raise ArchiveSecurityError(f"Unsupported cartridge source type: {src}")


def resolve_staged_file(
    extraction: ExtractionResult,
    archive_relpath: str,
) -> StagedFileRecord | None:
    """Look up a staged file by exact path first, then NFC-normalized path.

    Intentionally does NOT fold U+202F to U+0020 or strip trailing whitespace.
    """
    normalized = archive_relpath.lstrip("/")
    if normalized in extraction.files:
        return extraction.files[normalized]
    nfc = unicodedata.normalize("NFC", normalized)
    mapped = extraction.nfc_index.get(nfc)
    if mapped is not None:
        return extraction.files[mapped]
    return None


def read_staged_bytes(extraction: ExtractionResult, archive_relpath: str) -> bytes:
    """Read immutable staged bytes for an archive relative path."""
    record = resolve_staged_file(extraction, archive_relpath)
    if record is None:
        raise FileNotFoundError(f"Path not found in staged extraction: {archive_relpath!r}")
    blob_path = Path(extraction.workspace_dir) / record.staged_blob_relpath
    return blob_path.read_bytes()


def read_staged_text(extraction: ExtractionResult, archive_relpath: str) -> str:
    """Read staged file as UTF-8 text (tolerating BOM and minor encoding quirks)."""
    return read_staged_bytes(extraction, archive_relpath).decode("utf-8-sig", errors="replace")
