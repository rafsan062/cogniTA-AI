"""Load course documents for indexing."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_SOURCES: dict[str, Path] = {
    "processed_pdf": Path("course/processed"),
    "canvas": Path("course/raw/canvas"),
}

MARKDOWN_SUFFIXES = {".md", ".markdown"}


@dataclass(frozen=True)
class Document:
    doc_id: str
    content: str
    filename: str
    relative_path: str
    source_type: str


@dataclass
class IngestionResult:
    documents: list[Document] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def make_doc_id(relative_path: str) -> str:
    return hashlib.sha256(relative_path.encode("utf-8")).hexdigest()[:16]


def discover_markdown_files(directory: Path) -> list[Path]:
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file()
        and path.suffix.lower() in MARKDOWN_SUFFIXES
        and not path.name.startswith(".")
    )


def _relative_to_root(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def load_documents(
    sources: dict[str, Path] | None = None,
    root: Path = PROJECT_ROOT,
) -> IngestionResult:
    """Load Markdown files from each source directory.

    Relative source directories are resolved against ``root``. Content is
    decoded exactly as stored, without newline translation, so headings,
    LaTeX, tables, and page markers reach chunking unchanged.
    """
    sources = DEFAULT_SOURCES if sources is None else sources
    result = IngestionResult()
    seen_paths: set[Path] = set()
    seen_content: dict[str, str] = {}

    for source_type, directory in sources.items():
        directory = directory if directory.is_absolute() else root / directory
        if not directory.is_dir():
            result.warnings.append(
                f"Missing source directory for {source_type!r}: "
                f"{_relative_to_root(directory, root)}"
            )
            continue

        for path in discover_markdown_files(directory):
            relative_path = _relative_to_root(path, root)
            resolved = path.resolve()
            if resolved in seen_paths:
                result.warnings.append(f"Skipped duplicate input: {relative_path}")
                continue
            seen_paths.add(resolved)

            try:
                content = path.read_bytes().decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                result.warnings.append(
                    f"Skipped {relative_path}: not valid UTF-8 ({exc.reason})"
                )
                continue
            except OSError as exc:
                result.warnings.append(f"Skipped {relative_path}: {exc.strerror}")
                continue

            if not content.strip():
                result.warnings.append(f"Skipped empty file: {relative_path}")
                continue

            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
            if digest in seen_content:
                result.warnings.append(
                    f"{relative_path} has the same content as {seen_content[digest]}"
                )
            else:
                seen_content[digest] = relative_path

            result.documents.append(
                Document(
                    doc_id=make_doc_id(relative_path),
                    content=content,
                    filename=path.name,
                    relative_path=relative_path,
                    source_type=source_type,
                )
            )

    return result
