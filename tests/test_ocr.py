from __future__ import annotations

from pathlib import Path

import pytest

from kindle2audio.artifacts import Workspace
from kindle2audio.config import Settings
from kindle2audio.logging import get_logger
from kindle2audio.pipeline import PipelineContext
from kindle2audio.stages.ocr import (
    PAGE_MARKER,
    OcrError,
    VisionOcrBackend,
    build_raw_text,
    discover_pages,
    page_number,
    reading_order,
    resolve_backend,
)


class FakeOcrBackend:
    """Returns a canned line per page image; records the order it was called."""

    name = "fake"

    def __init__(self) -> None:
        self.seen: list[str] = []

    def recognize_page(self, image_path: Path) -> str:
        self.seen.append(image_path.name)
        return f"text of {image_path.stem}"


def _write_pages(ws: Workspace, numbers: list[int]) -> None:
    ws.ensure()
    for n in numbers:
        ws.page_image(n).write_bytes(b"\x89PNG fake")


# --- helpers -------------------------------------------------------------------


def test_page_number_parses_filename() -> None:
    assert page_number(Path("pages/page_0429.png")) == 429


def test_discover_pages_is_sorted_by_number(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    _write_pages(ws, [10, 2, 1])  # created out of order
    assert [page_number(p) for p in discover_pages(ws)] == [1, 2, 10]


def test_build_raw_text_marks_each_page() -> None:
    raw = build_raw_text([(429, "hello"), (430, "world")])
    assert raw == (
        f"{PAGE_MARKER.format(page=429)}\nhello\n{PAGE_MARKER.format(page=430)}\nworld\n"
    )


# --- reading order (two-page spread) ------------------------------------------


def test_reading_order_two_columns_reads_left_then_right() -> None:
    # bbox = (x, y, w, h); Vision y grows upward. Two columns, two lines each.
    annotations = [
        ("R-top", 0.9, (0.55, 0.80, 0.3, 0.05)),
        ("L-bottom", 0.9, (0.10, 0.20, 0.3, 0.05)),
        ("R-bottom", 0.9, (0.55, 0.20, 0.3, 0.05)),
        ("L-top", 0.9, (0.10, 0.80, 0.3, 0.05)),
    ]
    assert reading_order(annotations, columns=2) == ["L-top", "L-bottom", "R-top", "R-bottom"]


def test_reading_order_same_line_orders_by_x_despite_y_jitter() -> None:
    # Two fragments on the same visual line; Vision reports a hair of y jitter.
    # Reading order must be left-to-right by x, not scrambled by the tiny y gap.
    annotations = [
        ("mundo", 0.9, (0.50, 0.601, 0.2, 0.03)),  # right fragment, y slightly higher
        ("Olá", 0.9, (0.10, 0.600, 0.2, 0.03)),  # left fragment
    ]
    assert reading_order(annotations, columns=1) == ["Olá", "mundo"]


def test_reading_order_single_column_is_top_to_bottom() -> None:
    annotations = [
        ("second", 0.9, (0.10, 0.40, 0.8, 0.05)),
        ("first", 0.9, (0.10, 0.80, 0.8, 0.05)),
    ]
    assert reading_order(annotations, columns=1) == ["first", "second"]


# --- backend selection ---------------------------------------------------------


def test_resolve_backend_defaults_to_vision() -> None:
    backend = resolve_backend(Settings(ocr_backend="vision"))
    assert isinstance(backend, VisionOcrBackend)
    assert backend.name == "apple-vision"


def test_resolve_backend_openrouter_not_implemented() -> None:
    with pytest.raises(OcrError):
        resolve_backend(Settings(ocr_backend="openrouter"))


def test_resolve_backend_unknown_raises() -> None:
    with pytest.raises(OcrError):
        resolve_backend(Settings(ocr_backend="bogus"))


# --- run() end-to-end with a fake backend -------------------------------------


def test_run_writes_raw_text_in_page_order(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    _write_pages(ws, [1, 2, 3])
    backend = FakeOcrBackend()
    ctx = PipelineContext(workspace=ws, settings=Settings(), ocr_backend=backend, log=get_logger())

    from kindle2audio.stages.ocr import run

    run(ctx)

    assert backend.seen == ["page_0001.png", "page_0002.png", "page_0003.png"]
    raw = ws.raw_text.read_text(encoding="utf-8")
    assert raw == (
        f"{PAGE_MARKER.format(page=1)}\ntext of page_0001\n"
        f"{PAGE_MARKER.format(page=2)}\ntext of page_0002\n"
        f"{PAGE_MARKER.format(page=3)}\ntext of page_0003\n"
    )


def test_run_raises_without_pages(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    ctx = PipelineContext(workspace=ws, settings=Settings(), ocr_backend=FakeOcrBackend())

    from kindle2audio.stages.ocr import run

    with pytest.raises(OcrError):
        run(ctx)
