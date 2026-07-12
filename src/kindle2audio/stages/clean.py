"""Stage 3 — clean. See docs/TASKS.md #3.

Consumes: ``ctx.workspace.raw_text``.
Produces: ``ctx.workspace.clean_text``.

This is where narration quality is decided. The OCR output is text as it appears
on screen — wrapped at the layout's line width, hyphenated across lines, with
page numbers and running headers mixed in. None of that reads well aloud. Each
heuristic below is a small, independently testable function:

- ``strip_running_headers`` — drop bare page numbers and lines that repeat on most
  pages (book title / running header/footer), detected by frequency.
- ``dedupe_page_overlap`` — Kindle sometimes repeats a page's last line at the top
  of the next; drop the duplicate.
- ``flow_text`` — undo end-of-line hyphenation and join wrapped lines into flowing
  sentences, breaking only at sentence boundaries (never mid-sentence).
- ``apply_ocr_fixes`` — repair recurring OCR artifacts (e.g. Vision reads "IA" as
  "lA" on this rendered text).
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from ..pipeline import PipelineContext
from .ocr import PAGE_MARKER_RE

#: Line ends a sentence when it terminates with one of these (after trailing quotes).
_TERMINAL_PUNCT = ".!?:"
_TRAILING_CLOSERS = "\"'’”»)]"  # noqa: RUF001 (typographic closers are intentional)
_BULLET_RE = re.compile(r"^[•▪◦‣·]\s*")

#: Recurring OCR artifacts on this rendered text. Applied whole-word.
OCR_FIXES: dict[str, str] = {"lA": "IA"}


@dataclass(slots=True)
class Page:
    """A page's recognized text, split into lines. Mutated by the strip passes."""

    number: int
    lines: list[str] = field(default_factory=list)


def _normalize(line: str) -> str:
    """Collapse runs of whitespace and strip ends."""
    return " ".join(line.split())


def parse_pages(raw: str) -> list[Page]:
    """Split ``raw.txt`` back into pages on the ``===== PAGE NNNN =====`` markers."""
    pages: list[Page] = []
    current: Page | None = None
    for line in raw.splitlines():
        marker = PAGE_MARKER_RE.match(line)
        if marker is not None:
            current = Page(number=int(marker.group(1)))
            pages.append(current)
        elif current is not None:
            text = _normalize(line)
            if text:
                current.lines.append(text)
    return pages


def _header_key(line: str) -> str:
    """Frequency key: lowercase, digits masked, so 'Page 12'/'Page 13' collapse."""
    return re.sub(r"\d+", "#", line.lower())


def _is_shout_header(line: str) -> bool:
    """A long, multi-word, mostly-UPPERCASE line — a running book-title header.

    Vision captures these only on some pages, so frequency alone misses them, yet
    they get OCR'd into the text flow (often mid-sentence on two-page spreads).
    Short all-caps like "CAPÍTULO 6" are kept (few letters / words).
    """
    letters = [c for c in line if c.isalpha()]
    if len(letters) < 12 or len(line.split()) < 3:
        return False
    uppercase = sum(1 for c in letters if c.isupper())
    return uppercase / len(letters) >= 0.8


def strip_running_headers(pages: Sequence[Page], *, min_pages: int = 3, ratio: float = 0.5) -> None:
    """Remove bare page numbers and lines repeating across most pages (in place)."""
    seen_on_pages: Counter[str] = Counter()
    for page in pages:
        for key in {_header_key(line) for line in page.lines}:
            seen_on_pages[key] += 1

    threshold = max(min_pages, round(ratio * len(pages)))
    running = {key for key, count in seen_on_pages.items() if count >= threshold}

    for page in pages:
        page.lines = [
            line
            for line in page.lines
            if not re.fullmatch(r"\d+", line)
            and not _is_shout_header(line)
            and _header_key(line) not in running
        ]


def dedupe_page_overlap(pages: Sequence[Page]) -> None:
    """Drop a line at a page's top that just repeats the previous page's last line."""
    for prev, current in pairwise(pages):
        if prev.lines and current.lines and prev.lines[-1].lower() == current.lines[0].lower():
            current.lines = current.lines[1:]


def _ends_sentence(line: str) -> bool:
    stripped = line.rstrip()
    while stripped and stripped[-1] in _TRAILING_CLOSERS:
        stripped = stripped[:-1]
    return bool(stripped) and stripped[-1] in _TERMINAL_PUNCT


def flow_text(lines: Iterable[str]) -> str:
    """Join wrapped lines and undo hyphenation into paragraphs of flowing sentences.

    A line ending in ``-`` (after a letter) is a hyphenated word split across the
    line break: join with no space and drop the hyphen. Otherwise join with a
    space, and flush the paragraph when a line ends a sentence — so the output
    never breaks mid-sentence, which is what makes narration read naturally.
    """
    paragraphs: list[str] = []
    buffer = ""
    for raw_line in lines:
        line = _BULLET_RE.sub("", _normalize(raw_line))
        if not line:
            continue
        if not buffer:
            buffer = line
        elif buffer.endswith("-") and len(buffer) >= 2 and buffer[-2].isalpha():
            buffer = buffer[:-1] + line
        else:
            buffer = f"{buffer} {line}"
        if _ends_sentence(line):
            paragraphs.append(buffer)
            buffer = ""
    if buffer:
        paragraphs.append(buffer)
    return "\n\n".join(paragraphs)


def apply_ocr_fixes(text: str, fixes: Mapping[str, str] = OCR_FIXES) -> str:
    """Replace recurring OCR artifacts, matched as whole words."""
    for wrong, right in fixes.items():
        text = re.sub(rf"\b{re.escape(wrong)}\b", right, text)
    return text


def clean_document(raw: str, *, from_page: int = 1, to_page: int | None = None) -> str:
    """Run every heuristic over a ``raw.txt`` body and return the narration text.

    Only pages whose number falls in ``[from_page, to_page]`` are included, so a run
    can narrate a sub-range of what was captured. ``to_page=None`` means no upper
    bound; the default range keeps every page.
    """
    pages = [
        page
        for page in parse_pages(raw)
        if page.number >= from_page and (to_page is None or page.number <= to_page)
    ]
    strip_running_headers(pages)
    dedupe_page_overlap(pages)
    flowing = flow_text(line for page in pages for line in page.lines)
    result = apply_ocr_fixes(flowing)
    return result + "\n" if result else ""


def run(ctx: PipelineContext) -> None:
    raw = ctx.workspace.raw_text.read_text(encoding="utf-8")
    text = clean_document(raw, from_page=ctx.settings.from_page, to_page=ctx.settings.to_page)
    ctx.workspace.clean_text.write_text(text, encoding="utf-8")
    ctx.log.info(
        "clean.done",
        chars=len(text),
        from_page=ctx.settings.from_page,
        to_page=ctx.settings.to_page,
    )
