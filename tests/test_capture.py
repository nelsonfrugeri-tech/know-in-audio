from __future__ import annotations

from pathlib import Path

import pytest

from kindle2audio.artifacts import Workspace
from kindle2audio.logging import get_logger
from kindle2audio.stages.capture import (
    CaptureError,
    WindowSpec,
    capture_pages,
    find_reading_window,
)


class FakeDriver:
    """Feeds a scripted sequence of page "images" and records page turns.

    Each entry in ``contents`` is the bytes ``capture_window`` writes for the
    current page; ``turn_page`` advances the cursor. Repeat a value to simulate the
    reader refusing to advance (end of chapter).
    """

    def __init__(self, contents: list[bytes], windows: list[WindowSpec] | None = None):
        self.contents = contents
        self.cursor = 0
        self.turns = 0
        self.permissions_checked = False
        self.windows = windows or [
            WindowSpec(window_id=42, owner="Kindle", title="A Book", width=800, height=1200)
        ]

    def ensure_permissions(self) -> None:
        self.permissions_checked = True

    def list_windows(self) -> list[WindowSpec]:
        return self.windows

    def capture_window(self, window_id: int, out_path: Path) -> None:
        idx = min(self.cursor, len(self.contents) - 1)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(self.contents[idx])

    def turn_page(self, key_code: int) -> None:
        self.turns += 1
        self.cursor += 1


# --- find_reading_window -------------------------------------------------------


def test_find_reading_window_picks_largest_kindle_window() -> None:
    windows = [
        WindowSpec(1, "Kindle", "toolbar", 200, 40),
        WindowSpec(2, "Kindle", "A Book", 800, 1200),  # the reader
        WindowSpec(3, "Safari", "web", 1000, 1000),
    ]
    assert find_reading_window(windows, "Kindle").window_id == 2


def test_find_reading_window_raises_when_app_absent() -> None:
    windows = [WindowSpec(3, "Safari", "web", 1000, 1000)]
    with pytest.raises(CaptureError):
        find_reading_window(windows, "Kindle")


# --- capture_pages -------------------------------------------------------------


def _run(driver: FakeDriver, ws: Workspace, **kw: object) -> int:
    defaults: dict[str, object] = dict(
        driver=driver,
        app_name="Kindle",
        key_code=124,
        delay_seconds=0.0,
        max_pages=100,
        log=get_logger(),
        sleep=lambda _: None,
    )
    defaults.update(kw)
    return capture_pages(ws.page_image, **defaults)  # type: ignore[arg-type]


def test_capture_stops_on_duplicate_and_removes_it(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    # three distinct pages, then a repeat of the last → end of chapter
    driver = FakeDriver([b"p1", b"p2", b"p3", b"p3"])

    saved = _run(driver, ws)

    assert saved == 3
    assert driver.permissions_checked
    assert ws.page_image(1).exists()
    assert ws.page_image(2).exists()
    assert ws.page_image(3).exists()
    assert not ws.page_image(4).exists()  # duplicate was removed
    assert driver.turns == 3  # turned after each of the 3 saved pages


def test_capture_respects_max_pages(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    # every page distinct → never ends on its own; cap must stop it
    driver = FakeDriver([b"a", b"b", b"c", b"d", b"e", b"f"])

    saved = _run(driver, ws, max_pages=3)

    assert saved == 3
    assert ws.page_image(3).exists()
    assert not ws.page_image(4).exists()


def test_capture_numbers_files_by_real_page_range(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    driver = FakeDriver([b"a", b"b", b"c"])

    saved = _run(driver, ws, from_page=10, to_page=12)

    assert saved == 3
    # files are named by their real page number, not 1..3
    assert ws.page_image(10).exists()
    assert ws.page_image(11).exists()
    assert ws.page_image(12).exists()
    assert not ws.page_image(1).exists()
    assert not ws.page_image(13).exists()


def test_capture_range_stops_early_on_duplicate(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    # chapter ends after the 2nd page even though the range asks for 11
    driver = FakeDriver([b"a", b"b", b"b"])

    saved = _run(driver, ws, from_page=10, to_page=20)

    assert saved == 2
    assert ws.page_image(10).exists()
    assert ws.page_image(11).exists()
    assert not ws.page_image(12).exists()  # duplicate removed, range abandoned


class FlakyTurnDriver(FakeDriver):
    """Like FakeDriver, but silently drops the Nth page turn (keystroke lost)."""

    def __init__(self, contents: list[bytes], drop_at_turn: int):
        super().__init__(contents)
        self.drop_at_turn = drop_at_turn

    def turn_page(self, key_code: int) -> None:
        self.turns += 1
        if self.turns == self.drop_at_turn:
            return  # dropped: the reader did not advance
        self.cursor += 1


def test_capture_recovers_dropped_turn_within_explicit_range(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    # The turn after page 11 is dropped; without recovery the range would stop at 11.
    driver = FlakyTurnDriver([b"a", b"b", b"c"], drop_at_turn=2)

    saved = _run(driver, ws, from_page=10, to_page=12)

    assert saved == 3
    assert ws.page_image(10).exists()
    assert ws.page_image(11).exists()
    assert ws.page_image(12).exists()  # recovered by re-sending the turn


def test_open_ended_run_does_not_retry_on_duplicate(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    # No to_page → first duplicate is the end signal, no retries.
    driver = FakeDriver([b"a", b"b", b"b"])

    saved = _run(driver, ws)  # to_page stays None

    assert saved == 2
    assert driver.turns == 2  # one turn per saved page, no retry storms


def test_capture_rejects_reversed_range(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    driver = FakeDriver([b"a"])
    with pytest.raises(CaptureError):
        _run(driver, ws, from_page=20, to_page=10)


def test_capture_raises_when_no_pages(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    # first capture already duplicates a None-ish start? No: a single repeated page
    # means page 1 saved, page 2 duplicate. To get zero pages, max_pages must be 0.
    driver = FakeDriver([b"only"])
    with pytest.raises(CaptureError):
        _run(driver, ws, max_pages=0)
