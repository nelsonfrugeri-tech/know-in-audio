"""Stage 2 — ocr. See docs/TASKS.md #2.

Consumes: ``pages/page_NNNN.png``.
Produces: ``ctx.workspace.raw_text`` — every page's text concatenated with a
per-page marker line so ``clean`` can reason about page boundaries (headers,
footers, page-overlap).

Uses ``ctx.ocr_backend`` (an ``OcrBackend``); the default is local Apple Vision
via ``ocrmac``, imported lazily so this module loads on Linux and the stage's
assembly logic stays testable with a fake backend.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from ..artifacts import Workspace
from ..config import Settings
from ..pipeline import PipelineContext, StageError
from ..protocols import OcrBackend

#: One marker line per page in ``raw.txt``. ``clean`` (see #3) splits on this to
#: recover page boundaries. Kept ASCII and distinctive to avoid colliding with body text.
PAGE_MARKER = "===== PAGE {page:04d} ====="
PAGE_MARKER_RE = re.compile(r"^===== PAGE (\d+) =====$")

#: A single Vision text observation: (text, confidence, (x, y, w, h)) with the
#: bounding box normalized to 0..1 and origin at the bottom-left (Vision's convention).
Annotation = tuple[str, float, tuple[float, float, float, float]]


class OcrError(StageError):
    """Raised when there are no pages to read or a backend can't be resolved."""


def page_number(path: Path) -> int:
    """Extract the page number from a ``page_NNNN.png`` filename."""
    return int(path.stem.split("_")[1])


def discover_pages(workspace: Workspace) -> list[Path]:
    """All captured page images under the workspace, in page order."""
    return sorted(workspace.pages_dir.glob("page_*.png"), key=page_number)


def build_raw_text(pages: Sequence[tuple[int, str]]) -> str:
    """Assemble the ``raw.txt`` body: a marker line then the text, per page."""
    blocks: list[str] = []
    for number, text in pages:
        blocks.append(PAGE_MARKER.format(page=number))
        blocks.append(text.strip("\n"))
    return "\n".join(blocks) + "\n"


def reading_order(annotations: Sequence[Annotation], *, columns: int) -> list[str]:
    """Order Vision observations into human reading order across ``columns``.

    Captures are often a two-page spread, so a naive top-to-bottom sort interleaves
    the two columns. Bucket each observation by the horizontal position of its
    center into ``columns`` columns (left to right), then read each column
    top-to-bottom, left-to-right. ``columns=1`` is a single-column page.

    Crucially, the vertical position is quantized into line-height *bands* before
    sorting: fragments on the same visual line have jittery ``y`` values, so sorting
    by raw ``y`` would scramble them — banding groups a line, then ``x`` orders it.
    """
    if not annotations:
        return []
    columns = max(1, columns)
    heights = sorted(bbox[3] for _text, _conf, bbox in annotations)
    band = max(heights[len(heights) // 2], 1e-6)  # median line height groups one row

    def sort_key(ann: Annotation) -> tuple[int, int, float]:
        _text, _conf, (x, y, w, h) = ann
        x_center = x + w / 2
        bucket = min(int(x_center * columns), columns - 1)
        row = round((1.0 - (y + h / 2)) / band)  # 0 at the top, increasing downward
        return (bucket, row, x_center)

    return [text for text, _conf, _bbox in sorted(annotations, key=sort_key)]


def resolve_backend(settings: Settings) -> OcrBackend:
    """Pick the OCR backend from config. Default is local Apple Vision."""
    if settings.ocr_backend == "vision":
        return VisionOcrBackend(languages=settings.ocr_languages, columns=settings.ocr_columns)
    if settings.ocr_backend == "openrouter":
        raise OcrError(
            "ocr_backend='openrouter' is not implemented yet (pluggable fallback, see "
            "docs/TASKS.md #2). Use the default local Vision backend (K2A_OCR_BACKEND=vision)."
        )
    raise OcrError(
        f"unknown ocr_backend {settings.ocr_backend!r} (expected 'vision' or 'openrouter')"
    )


def run(ctx: PipelineContext) -> None:
    backend = ctx.ocr_backend or resolve_backend(ctx.settings)
    images = discover_pages(ctx.workspace)
    if not images:
        raise OcrError(
            f"no page images in {ctx.workspace.pages_dir} — run the capture stage first."
        )

    recognized: list[tuple[int, str]] = []
    for path in images:
        number = page_number(path)
        text = backend.recognize_page(path)
        recognized.append((number, text))
        ctx.log.info("ocr.page", page=number, chars=len(text), backend=backend.name)

    ctx.workspace.raw_text.write_text(build_raw_text(recognized), encoding="utf-8")
    ctx.log.info("ocr.done", pages=len(recognized), backend=backend.name)


class VisionOcrBackend:
    """Local OCR via Apple Vision (``ocrmac``). Frameworks import lazily."""

    name = "apple-vision"

    def __init__(
        self,
        *,
        languages: Sequence[str],
        columns: int = 2,
        recognition_level: str = "accurate",
    ) -> None:
        self.languages = list(languages)
        self.columns = columns
        self.recognition_level = recognition_level

    def recognize_page(self, image_path: Path) -> str:
        from ocrmac import ocrmac

        annotations: list[Annotation] = ocrmac.OCR(
            str(image_path),
            recognition_level=self.recognition_level,
            language_preference=self.languages,
        ).recognize()
        return "\n".join(reading_order(annotations, columns=self.columns))
