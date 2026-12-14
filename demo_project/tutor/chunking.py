"""Split course documents into retrieval chunks.

Documents are parsed into Markdown blocks (headings, paragraphs, lists,
tables, fenced code, display math) and grouped into heading sections.
Neighbouring sections are merged only when they belong together: the same
slide or PDF page, slides whose titles share a topic, or a section-divider
slide followed by the slide it introduces. Oversized sections are split
between blocks, then lines, sentences, and words, with a small overlap when
the previous piece ends in a short block.

Every chunk's ``content`` is an exact slice of the source document, so
coverage can be checked with ``find_coverage_issues``. YAML front matter is
parsed into ``front_matter`` and left out of chunk content.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace

from tutor.ingestion import Document

# Measured against qwen3.5:4b on the course corpus: 3.5-4.2 characters per token.
CHARS_PER_TOKEN = 3.9


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


@dataclass(frozen=True)
class ChunkConfig:
    """Token budgets for a chunk's full ``text``, including its heading context."""

    target_tokens: int = 500
    max_tokens: int = 600
    min_tokens: int = 150
    overlap_tokens: int = 80
    count_tokens: Callable[[str], int] = estimate_tokens


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    chunk_index: int
    content: str
    context: str
    filename: str
    relative_path: str
    source_type: str
    document_title: str
    section_heading: str
    heading_path: tuple[str, ...]
    section_headings: tuple[str, ...]
    page_label: str | None
    page_start: int | None
    page_end: int | None
    char_start: int
    char_end: int
    token_count: int
    source_pdf: str | None = None
    overlap_chars: int = 0
    oversized: bool = False
    fence_open: str = ""
    fence_close: str = ""
    front_matter: dict[str, str | int] = field(default_factory=dict, compare=False)

    @property
    def text(self) -> str:
        """Content with its heading context, for embedding and prompting.

        A chunk cut from inside a fenced code block or display equation gets
        the missing fence lines here, so the text stays valid Markdown while
        ``content`` remains an exact source slice.
        """
        body = self.content
        if self.fence_open:
            body = f"{self.fence_open}\n{body}"
        if self.fence_close:
            body = f"{body}\n{self.fence_close}"
        return f"{self.context}\n\n{body}" if self.context else body


_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*))?$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_RULE = re.compile(r"^ {0,3}(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})$")
_TABLE_SEPARATOR = re.compile(r"^\|?[ \t]*:?-+:?[ \t]*(\|[ \t]*:?-+:?[ \t]*)*\|?$")
_PAGE_HEADING = re.compile(r"^(?:PDF\s+)?(Slide|Page)s?\s+(\d+)\b", re.IGNORECASE)
_PAGE_PREFIX = re.compile(r"^(?:PDF\s+)?(?:Slide|Page)s?\s+\d+\s*[—–:-]?\s*", re.IGNORECASE)
_DIVIDER = re.compile(r"\((?:section divider|transition)\)", re.IGNORECASE)
_CONTINUED = re.compile(r"\bcontinued\b", re.IGNORECASE)
_STOPWORDS = {"a", "an", "and", "the", "of", "versus", "vs", "for", "to", "in", "on"}
_TABLE_HEADER_LABEL = "Table header (continued):"
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"\S+\s*")


@dataclass
class _Block:
    kind: str
    start: int
    end: int
    level: int = 0
    title: str = ""
    opener: str = ""
    closer: str = ""
    body_start: int = 0
    body_end: int = 0


@dataclass
class _Span:
    start: int
    end: int
    kind: str = "text"
    context: str = ""


@dataclass
class _Section:
    path: tuple[str, ...]
    start: int
    end: int
    atoms: list[list[_Block]]
    page: tuple[str, int] | None
    page_title: str | None
    starts_page: bool


@dataclass
class _Unit:
    section: _Section
    start: int
    end: int
    continues: bool = False
    context: str = ""


@dataclass
class _Chunker:
    document: Document
    config: ChunkConfig
    _sections: list[_Section] = field(default_factory=list)
    _wrapped: list[_Block] = field(default_factory=list)
    _front_matter: dict[str, str | int] = field(default_factory=dict)
    _title: str = ""
    _source_pdf: str | None = None

    @property
    def content(self) -> str:
        return self.document.content

    def tokens(self, start: int, end: int) -> int:
        return self.config.count_tokens(self.content[start:end])

    def run(self) -> list[Chunk]:
        self._front_matter, body_start = parse_front_matter(self.content)
        source_pdf = self._front_matter.get("source_pdf")
        self._source_pdf = str(source_pdf) if source_pdf else None
        blocks = _parse_blocks(self.content, body_start)
        self._wrapped = [block for block in blocks if block.opener]
        self._sections = self._build_sections(blocks)
        self._title = _document_title(self._sections, self.document)
        units = [unit for section in self._sections for unit in self._section_units(section)]
        groups = self._merge_small(self._pack(units))
        return self._build_chunks(groups)

    def _render(self, units: list[_Unit]) -> tuple[int, int, str, str, str]:
        """Source span, heading context, and fence repairs for a group of units."""
        start, end = _trim(self.content, units[0].start, units[-1].end)
        path = next((unit.section.path for unit in units if unit.section.path), ())
        page_label = _page_range(unit.section.page for unit in units)[0]
        context = _context(
            self._title, self._source_pdf or self.document.filename, path, page_label, units[0].context
        )
        return start, end, context, *self._fences(start, end)

    def _text_tokens(self, units: list[_Unit]) -> int:
        start, end, context, fence_open, fence_close = self._render(units)
        text = "\n".join(part for part in (fence_open, self.content[start:end], fence_close) if part)
        return self.config.count_tokens(f"{context}\n\n{text}")

    def _build_sections(self, blocks: list[_Block]) -> list[_Section]:
        sections: list[_Section] = []
        stack: list[tuple[int, str]] = []
        heading_indexes = [i for i, block in enumerate(blocks) if block.kind == "heading"]
        bounds = [0, *heading_indexes, len(blocks)]

        for first, last in zip(bounds, bounds[1:]):
            section_blocks = blocks[first:last]
            if not section_blocks:
                continue
            head = section_blocks[0]
            if head.kind == "heading":
                while stack and stack[-1][0] >= head.level:
                    stack.pop()
                stack.append((head.level, head.title))
            path = tuple(title for _, title in stack)
            end = blocks[last].start if last < len(blocks) else len(self.content)
            page, page_title = _page_ref(path)
            sections.append(
                _Section(
                    path=path,
                    start=section_blocks[0].start,
                    end=end,
                    atoms=_group_atoms(section_blocks, self.content),
                    page=page,
                    page_title=page_title,
                    starts_page=head.kind == "heading" and page_title == head.title,
                )
            )
        return sections

    def _section_units(self, section: _Section) -> list[_Unit]:
        whole = _Unit(section, section.start, section.end)
        if self._text_tokens([whole]) <= self.config.max_tokens:
            return [whole]

        limit = self.config.max_tokens - self.config.count_tokens(self._render([whole])[2] + "\n\n")
        spans = [span for atom in section.atoms for span in self._atom_spans(atom, limit)]

        def fits(first: _Span, last: _Span) -> bool:
            unit = _Unit(section, first.start, last.end, context=first.context)
            return self._text_tokens([unit]) <= self.config.max_tokens

        pieces: list[list[_Span]] = []
        piece: list[_Span] = []
        for span in spans:
            if piece and not fits(piece[0], span):
                pieces.append(piece)
                carry = piece[-1]
                piece = []
                if (
                    len(pieces[-1]) > 1
                    and carry.kind != "heading"
                    and self.tokens(carry.start, carry.end) <= self.config.overlap_tokens
                    and fits(carry, span)
                ):
                    piece.append(carry)
            piece.append(span)
        pieces.append(piece)

        units = []
        for index, piece in enumerate(pieces):
            start = section.start if index == 0 else piece[0].start
            end = section.end if index == len(pieces) - 1 else piece[-1].end
            units.append(_Unit(section, start, end, continues=index > 0, context=piece[0].context))
        return units

    def _atom_spans(self, atom: list[_Block], limit: int) -> list[_Span]:
        start, end = atom[0].start, atom[-1].end
        if self.tokens(start, end) <= limit:
            return [_Span(start, end, atom[0].kind)]
        spans = []
        for block in atom:
            if self.tokens(block.start, block.end) <= limit:
                spans.append(_Span(block.start, block.end, block.kind))
            else:
                spans.extend(self._split_block(block, limit))
        return spans

    def _split_block(self, block: _Block, limit: int) -> list[_Span]:
        """Split one oversized block; a single unsplittable line is kept whole."""
        lines = _line_spans(self.content, block.start, block.end)

        if block.kind == "table" and len(lines) > 2:
            separator = self.content[lines[1].start : lines[1].end].strip()
            if _TABLE_SEPARATOR.match(separator):
                header = self.content[lines[0].start : lines[1].end].rstrip()
                repeated = self.config.count_tokens(f"{_TABLE_HEADER_LABEL}\n{header}")
                groups = self._group_spans(lines[2:], limit - repeated)
                groups[0].start = lines[0].start
                for group in groups[1:]:
                    group.context = header
                return groups

        if block.opener:
            if len(lines) <= 3:
                return [_Span(block.start, block.end, block.kind)]
            limit -= self.config.count_tokens(f"{block.opener}\n{block.closer}")
            lines = [
                _Span(lines[0].start, lines[1].end),
                *lines[2:-2],
                _Span(lines[-2].start, lines[-1].end),
            ]

        pieces: list[_Span] = []
        for line in lines:
            if block.kind == "text" and self.tokens(line.start, line.end) > limit:
                for sentence in _sentence_spans(self.content, line):
                    if self.tokens(sentence.start, sentence.end) > limit:
                        pieces.extend(self._group_spans(_word_spans(self.content, sentence), limit))
                    else:
                        pieces.append(sentence)
            else:
                pieces.append(line)
        return self._group_spans(pieces, limit, block.kind)

    def _group_spans(self, spans: list[_Span], limit: int, kind: str = "text") -> list[_Span]:
        groups: list[_Span] = []
        for span in spans:
            if groups and self.tokens(groups[-1].start, span.end) <= limit:
                groups[-1].end = span.end
            else:
                groups.append(_Span(span.start, span.end, kind))
        return groups

    def _belongs_with(self, previous: _Unit, unit: _Unit) -> bool:
        """Whether ``unit`` continues the topic of the chunk ending in ``previous``."""
        if unit.continues:
            return False
        before, section = previous.section, unit.section
        if not section.starts_page:
            return before.page_title == section.page_title
        if before.page_title is None:
            return section is self._first_page_section()
        return _related_titles(before.page_title, section.page_title or "")

    def _first_page_section(self) -> _Section | None:
        return next((section for section in self._sections if section.starts_page), None)

    def _pack(self, units: list[_Unit]) -> list[list[_Unit]]:
        groups: list[list[_Unit]] = []
        for unit in units:
            if groups and self._belongs_with(groups[-1][-1], unit):
                group = groups[-1]
                if (
                    self._text_tokens(group) < self.config.target_tokens
                    and self._text_tokens([*group, unit]) <= self.config.max_tokens
                ):
                    group.append(unit)
                    continue
            groups.append([unit])
        return groups

    def _merge_small(self, groups: list[list[_Unit]]) -> list[list[_Unit]]:
        merged: list[list[_Unit]] = []
        for group in groups:
            if (
                merged
                and self._text_tokens(group) < self.config.min_tokens
                and self._belongs_with(merged[-1][-1], group[0])
                and self._text_tokens([*merged[-1], *group]) <= self.config.max_tokens
            ):
                merged[-1].extend(group)
            else:
                merged.append(group)
        return merged

    def _fences(self, start: int, end: int) -> tuple[str, str]:
        opening = closing = ""
        for block in self._wrapped:
            if block.body_start <= start < block.body_end:
                opening = block.opener
            if block.start < end <= block.body_end and start < block.body_end:
                closing = block.closer
        return opening, closing

    def _build_chunks(self, groups: list[list[_Unit]]) -> list[Chunk]:
        doc = self.document
        title = self._title
        chunks: list[Chunk] = []
        seen: dict[str, int] = {}

        for group in groups:
            start, end, context, fence_open, fence_close = self._render(group)
            if start >= end:
                continue
            content = self.content[start:end]
            path = next((unit.section.path for unit in group if unit.section.path), ())
            headings = tuple(
                dict.fromkeys(unit.section.path[-1] for unit in group if unit.section.path)
            )
            page_label, page_start, page_end = _page_range(unit.section.page for unit in group)

            occurrence = seen.get(content, 0)
            seen[content] = occurrence + 1
            digest = hashlib.sha256(f"{doc.doc_id}\0{occurrence}\0{content}".encode()).hexdigest()

            overlap = max(0, chunks[-1].char_end - start) if chunks else 0
            chunk = Chunk(
                chunk_id=f"{doc.doc_id}-{digest[:12]}",
                doc_id=doc.doc_id,
                chunk_index=len(chunks),
                content=content,
                context=context,
                filename=doc.filename,
                relative_path=doc.relative_path,
                source_type=doc.source_type,
                document_title=title,
                section_heading=path[-1] if path else title,
                heading_path=path,
                section_headings=headings,
                page_label=page_label,
                page_start=page_start,
                page_end=page_end,
                char_start=start,
                char_end=end,
                token_count=0,
                source_pdf=self._source_pdf,
                overlap_chars=overlap,
                fence_open=fence_open,
                fence_close=fence_close,
                front_matter=dict(self._front_matter),
            )
            token_count = self.config.count_tokens(chunk.text)
            chunks.append(
                replace(chunk, token_count=token_count, oversized=token_count > self.config.max_tokens)
            )
        return chunks


def chunk_document(document: Document, config: ChunkConfig | None = None) -> list[Chunk]:
    return _Chunker(document, config or ChunkConfig()).run()


def chunk_documents(
    documents: Iterable[Document], config: ChunkConfig | None = None
) -> list[Chunk]:
    config = config or ChunkConfig()
    return [chunk for document in documents for chunk in chunk_document(document, config)]


def parse_front_matter(content: str) -> tuple[dict[str, str | int], int]:
    """Parse a flat ``key: value`` YAML header.

    Returns the metadata and the offset where the body starts. Headers using
    other YAML features are not parsed and stay in the document body.
    """
    lines = content.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, 0
    metadata: dict[str, str | int] = {}
    offset = len(lines[0])
    for line in lines[1:]:
        offset += len(line)
        stripped = line.strip()
        if stripped in ("---", "..."):
            return metadata, offset
        if not stripped or stripped.startswith("#"):
            continue
        key, separator, value = stripped.partition(":")
        if not separator or not key.strip() or line[0].isspace() or not value.strip():
            return {}, 0
        metadata[key.strip()] = _yaml_scalar(value.strip())
    return {}, 0


def find_coverage_issues(document: Document, chunks: list[Chunk]) -> list[str]:
    """Report body text that is missing, altered, or repeated beyond declared overlap."""
    issues = []
    _, position = parse_front_matter(document.content)
    for chunk in sorted(chunks, key=lambda c: c.char_start):
        if document.content[chunk.char_start : chunk.char_end] != chunk.content:
            issues.append(f"chunk {chunk.chunk_index} does not match its source span")
        gap = document.content[position : chunk.char_start]
        if gap.strip():
            issues.append(f"text dropped before chunk {chunk.chunk_index}: {gap.strip()[:60]!r}")
        repeated = max(0, position - chunk.char_start)
        if repeated != chunk.overlap_chars:
            issues.append(
                f"chunk {chunk.chunk_index} repeats {repeated} chars, declared {chunk.overlap_chars}"
            )
        position = max(position, chunk.char_end)
    if document.content[position:].strip():
        issues.append(f"text dropped at end: {document.content[position:].strip()[:60]!r}")
    return issues


def _yaml_scalar(value: str) -> str | int:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return int(value) if re.fullmatch(r"-?\d+", value) else value


def _parse_blocks(content: str, body_start: int = 0) -> list[_Block]:
    lines = content.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    text = [line.rstrip("\r\n") for line in lines]
    count = len(lines)
    blocks: list[_Block] = []

    def add(kind: str, first: int, last: int, **fields) -> _Block:
        block = _Block(kind, offsets[first], offsets[last], **fields)
        blocks.append(block)
        return block

    i = next((index for index, offset in enumerate(offsets) if offset >= body_start), count)
    while i < count:
        line = text[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if heading := _HEADING.match(line):
            add("heading", i, i + 1, level=len(heading.group(1)), title=_clean_heading(heading.group(2)))
            i += 1
            continue
        if fence := _FENCE.match(line):
            j, closed = _fence_end(text, i, fence.group(1))
            add(
                "code", i, j,
                opener=stripped, closer=fence.group(1),
                body_start=offsets[i + 1], body_end=offsets[j - 1] if closed else offsets[j],
            )
            i = j
            continue
        if stripped.startswith("$$") and (j := _math_end(text, i)) is not None:
            if j - i > 1:
                add("math", i, j, opener="$$", closer="$$",
                    body_start=offsets[i + 1], body_end=offsets[j - 1])
            else:
                add("math", i, j)
            i = j
            continue
        if stripped.startswith("|"):
            j = i
            while j < count and text[j].strip().startswith("|"):
                j += 1
            add("table", i, j)
            i = j
            continue
        if _RULE.match(line):
            add("rule", i, i + 1)
            i += 1
            continue
        j = i + 1
        while j < count and text[j].strip() and not _starts_block(text[j]):
            j += 1
        add("text", i, j)
        i = j
    return blocks


def _starts_block(line: str) -> bool:
    stripped = line.strip()
    return bool(
        _HEADING.match(line)
        or _FENCE.match(line)
        or stripped.startswith("$$")
        or stripped.startswith("|")
    )


def _fence_end(text: list[str], start: int, marker: str) -> tuple[int, bool]:
    closing = re.compile(rf"^ {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}[ \t]*$")
    for j in range(start + 1, len(text)):
        if closing.match(text[j]):
            return j + 1, True
    return len(text), False


def _math_end(text: list[str], start: int) -> int | None:
    stripped = text[start].strip()
    if len(stripped) >= 4 and stripped.endswith("$$"):
        return start + 1
    for j in range(start + 1, len(text)):
        if "$$" in text[j]:
            return j + 1
    return None


def _clean_heading(title: str | None) -> str:
    return re.sub(r"[ \t]+#+[ \t]*$", "", title or "").strip()


def _group_atoms(blocks: list[_Block], content: str) -> list[list[_Block]]:
    """Group blocks that should stay together: headings and lead-ins ending in ':'."""
    atoms: list[list[_Block]] = []
    glue = False
    for block in blocks:
        if atoms and glue:
            atoms[-1].append(block)
        else:
            atoms.append([block])
        glue = block.kind == "heading" or (
            block.kind == "text" and content[block.start : block.end].rstrip().endswith(":")
        )
    return atoms


def _line_spans(content: str, start: int, end: int) -> list[_Span]:
    spans = []
    position = start
    for line in content[start:end].splitlines(keepends=True):
        spans.append(_Span(position, position + len(line)))
        position += len(line)
    return spans


def _sentence_spans(content: str, line: _Span) -> list[_Span]:
    spans = []
    position = line.start
    for match in _SENTENCE_BREAK.finditer(content, line.start, line.end):
        spans.append(_Span(position, match.end()))
        position = match.end()
    spans.append(_Span(position, line.end))
    return [span for span in spans if span.end > span.start]


def _word_spans(content: str, span: _Span) -> list[_Span]:
    return [_Span(m.start(), m.end()) for m in _WORD.finditer(content, span.start, span.end)]


def _page_ref(path: tuple[str, ...]) -> tuple[tuple[str, int] | None, str | None]:
    for title in reversed(path):
        if match := _PAGE_HEADING.match(title):
            return (match.group(1).capitalize(), int(match.group(2))), title
    return None, None


def _topic_words(title: str) -> frozenset[str]:
    topic = _PAGE_PREFIX.sub("", title)
    topic = re.sub(r"\([^)]*\)", " ", topic).split(":", 1)[0]
    return frozenset(re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", topic.lower())) - _STOPWORDS


def _related_titles(previous: str, current: str) -> bool:
    """Lightweight topic test between consecutive slide or page titles."""
    if _DIVIDER.search(previous) or _CONTINUED.search(current):
        return True
    before, after = _topic_words(previous), _topic_words(current)
    return bool(before and after) and (before <= after or after <= before)


def _page_range(
    refs: Iterable[tuple[str, int] | None],
) -> tuple[str | None, int | None, int | None]:
    found = [ref for ref in refs if ref]
    if not found:
        return None, None, None
    kind = found[0][0]
    numbers = [number for ref_kind, number in found if ref_kind == kind]
    low, high = min(numbers), max(numbers)
    label = f"{kind} {low}" if low == high else f"{kind}s {low}–{high}"
    return label, low, high


def _document_title(sections: list[_Section], document: Document) -> str:
    for section in sections:
        if section.path:
            return section.path[0]
    return document.filename.rsplit(".", 1)[0]


def _context(
    title: str,
    source_file: str,
    path: tuple[str, ...],
    page_label: str | None,
    table_header: str,
) -> str:
    lines = [f"Source: {title}", f"File: {source_file}"]
    section = path[1:] if path and path[0] == title else path
    if section:
        lines.append(f"Section: {' > '.join(section)}")
    if page_label:
        lines.append(f"Location: {page_label}")
    if table_header:
        lines.append(f"{_TABLE_HEADER_LABEL}\n{table_header}")
    return "\n".join(lines)


def _trim(content: str, start: int, end: int) -> tuple[int, int]:
    while start < end and content[start].isspace():
        start += 1
    while end > start and content[end - 1].isspace():
        end -= 1
    return start, end
