"""Stage 1 — capture. See docs/TASKS.md #1.

Consumes: the live Kindle reading window (the "analog hole").
Produces: page images at ``ctx.workspace.page_image(i)``.

Only ever captures what the screen is already rendering. The macOS-specific
pieces — Quartz window discovery, ``screencapture -l``, AppleScript ``key code``
page turns, and permission preflight — live in ``MacCaptureDriver`` and import
their frameworks lazily, so this module imports on Linux and the pure loop below
(``capture_pages``) is testable with a fake driver.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from ..pipeline import PipelineContext, StageError


class CaptureError(StageError):
    """Raised for missing permissions, no reading window, or capture failure."""


@dataclass(frozen=True, slots=True)
class WindowSpec:
    """A candidate on-screen window."""

    window_id: int
    owner: str
    title: str
    width: float
    height: float

    @property
    def area(self) -> float:
        return self.width * self.height


class CaptureDriver(Protocol):
    """The system calls the capture loop needs. ``MacCaptureDriver`` is the real one."""

    def ensure_permissions(self) -> None:
        """Raise CaptureError if Screen Recording / Accessibility aren't granted."""
        ...

    def list_windows(self) -> list[WindowSpec]:
        """All on-screen windows (layer 0), across apps."""
        ...

    def capture_window(self, window_id: int, out_path: Path) -> None:
        """Screenshot just the given window to ``out_path``."""
        ...

    def turn_page(self, key_code: int) -> None:
        """Focus the reader and send a page-turn keystroke."""
        ...


def find_reading_window(windows: Sequence[WindowSpec], app_name: str) -> WindowSpec:
    """Pick the Kindle reading window: the largest window owned by ``app_name``.

    The reader is the biggest window the app owns; toolbars/palettes are smaller.
    """
    candidates = [w for w in windows if w.owner == app_name and w.area > 0]
    if not candidates:
        raise CaptureError(
            f"no on-screen window owned by {app_name!r} was found. "
            "Open the Kindle app with the chapter's first page visible, and make "
            "sure Screen Recording is granted (System Settings > Privacy & Security)."
        )
    return max(candidates, key=lambda w: w.area)


def capture_pages(
    workspace_page_image: Callable[[int], Path],
    *,
    driver: CaptureDriver,
    app_name: str,
    key_code: int,
    delay_seconds: float,
    from_page: int = 1,
    to_page: int | None = None,
    max_pages: int = 2000,
    turn_retries: int = 3,
    log: Any,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Capture one chapter as the page range ``[from_page, to_page]``.

    The reader can't jump pages — it only shows the current screen and advances.
    So the caller positions the reader on ``from_page``; the first capture *is*
    ``from_page``, and each output image is named by its real page number.

    Consecutive captures are hashed to notice when the screen didn't advance. With
    an **explicit** ``to_page`` the caller asserted those pages exist, so a stuck
    screen is treated as a recoverable glitch — a frame grabbed mid-render or a
    dropped page-turn — and retried up to ``turn_retries`` times before concluding
    the book won't advance. With an **open-ended** run (``to_page is None``) the
    first stuck screen *is* the end-of-chapter signal, so the duplicate is removed
    and the loop stops (bounded by ``max_pages``). Returns the number of pages saved.
    """
    if from_page < 1:
        raise CaptureError(f"from_page must be >= 1, got {from_page}")
    if to_page is not None and to_page < from_page:
        raise CaptureError(f"to_page ({to_page}) must be >= from_page ({from_page})")

    driver.ensure_permissions()
    window = find_reading_window(driver.list_windows(), app_name)
    log.info("capture.window", window_id=window.window_id, title=window.title)

    def snapshot(path: Path) -> str:
        driver.capture_window(window.window_id, path)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    last_page = to_page if to_page is not None else from_page + max_pages - 1

    prev_hash: str | None = None
    saved = 0
    for page in range(from_page, last_page + 1):
        out_path = workspace_page_image(page)
        digest = snapshot(out_path)

        if digest == prev_hash and to_page is not None:
            # Explicit range: the screen didn't advance, but the user says this page
            # exists. Recover before giving up — first wait and re-grab (the render
            # may just have lagged, no page skipped), then re-send the turn (the
            # keystroke likely didn't land).
            for attempt in range(1, turn_retries + 1):
                sleep(delay_seconds)
                digest = snapshot(out_path)
                if digest != prev_hash:
                    log.info("capture.recovered", page=page, attempt=attempt, how="rerender")
                    break
                log.warning("capture.retry_turn", page=page, attempt=attempt)
                driver.turn_page(key_code)
                sleep(delay_seconds)
                digest = snapshot(out_path)
                if digest != prev_hash:
                    log.info("capture.recovered", page=page, attempt=attempt, how="return")
                    break

        if digest == prev_hash:
            out_path.unlink()  # never advanced → end of chapter / book
            log.info("capture.end", reason="page_did_not_advance", pages=saved)
            break

        prev_hash = digest
        saved += 1
        log.info("capture.page", page=page)
        driver.turn_page(key_code)
        sleep(delay_seconds)
    else:
        if to_page is not None:
            log.info("capture.range_done", from_page=from_page, to_page=to_page, pages=saved)
        else:
            log.warning("capture.max_pages", max_pages=max_pages)

    if saved == 0:
        raise CaptureError("captured no pages — is the reading window visible?")
    return saved


def run(ctx: PipelineContext) -> None:
    driver = MacCaptureDriver(app_name=ctx.settings.kindle_app_name)
    ctx.workspace.ensure()
    count = capture_pages(
        ctx.workspace.page_image,
        driver=driver,
        app_name=ctx.settings.kindle_app_name,
        key_code=ctx.settings.page_turn_key_code,
        delay_seconds=ctx.settings.capture_delay_seconds,
        from_page=ctx.settings.from_page,
        to_page=ctx.settings.to_page,
        max_pages=ctx.settings.max_pages,
        turn_retries=ctx.settings.capture_turn_retries,
        log=ctx.log,
    )
    ctx.log.info("capture.done", pages=count)


class MacCaptureDriver:
    """Real macOS driver. Frameworks are imported lazily so this file loads on Linux."""

    def __init__(self, app_name: str) -> None:
        self.app_name = app_name

    def ensure_permissions(self) -> None:
        from ApplicationServices import AXIsProcessTrusted
        from Quartz import CGPreflightScreenCaptureAccess

        if not CGPreflightScreenCaptureAccess():
            raise CaptureError(
                "Screen Recording permission is not granted. Enable it for your "
                "terminal in System Settings > Privacy & Security > Screen Recording, "
                "then restart the terminal. (Symptom otherwise: black screenshots.)"
            )
        if not AXIsProcessTrusted():
            raise CaptureError(
                "Accessibility permission is not granted. Enable it for your terminal "
                "in System Settings > Privacy & Security > Accessibility. "
                "(Symptom otherwise: page-turn keystrokes are silently dropped.)"
            )

    def list_windows(self) -> list[WindowSpec]:
        from Quartz import (
            CGWindowListCopyWindowInfo,
            kCGNullWindowID,
            kCGWindowListOptionOnScreenOnly,
        )

        infos = CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, kCGNullWindowID)
        windows: list[WindowSpec] = []
        for info in infos or []:
            if info.get("kCGWindowLayer", 0) != 0:
                continue  # skip menus, docks, overlays
            bounds = info.get("kCGWindowBounds", {})
            windows.append(
                WindowSpec(
                    window_id=int(info.get("kCGWindowNumber", 0)),
                    owner=str(info.get("kCGWindowOwnerName", "")),
                    title=str(info.get("kCGWindowName", "") or ""),
                    width=float(bounds.get("Width", 0.0)),
                    height=float(bounds.get("Height", 0.0)),
                )
            )
        return windows

    def capture_window(self, window_id: int, out_path: Path) -> None:
        import subprocess

        out_path.parent.mkdir(parents=True, exist_ok=True)
        # -x: silent (no shutter sound), -o: no window shadow, -l: capture window id.
        result = subprocess.run(
            ["screencapture", "-x", "-o", "-l", str(window_id), str(out_path)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0 or not out_path.exists():
            raise CaptureError(
                f"screencapture failed for window {window_id}: {result.stderr.strip()}"
            )

    def turn_page(self, key_code: int) -> None:
        import subprocess

        # System Events sends the keystroke to whatever app is frontmost. So bring
        # the Kindle process to front and POLL until it actually is frontmost before
        # pressing the key — a fixed delay isn't reliable, and if the key fires early
        # it leaks to whatever had focus (e.g. the terminal, seen as a stray "^[[C").
        # Focus by *process* name (the Quartz window owner "Kindle"), not
        # `tell application` (which resolves the bundle "Amazon Kindle" → error -1728).
        #
        # Frontmost alone is not enough: Kindle often leaves keyboard focus on chrome
        # (toolbar / library), and arrow keys are then silently ignored. Click the
        # center of the reading window first so the content view owns the keystroke.
        # Center (not the side tap-zones) avoids accidentally turning the page twice.
        script = (
            f'tell application "System Events"\n'
            f'    set proc to first process whose name is "{self.app_name}"\n'
            f"    set frontmost of proc to true\n"
            f"    set waited to 0.0\n"
            f"    repeat until frontmost of proc\n"
            f"        delay 0.05\n"
            f"        set waited to waited + 0.05\n"
            f"        if waited > 2.0 then exit repeat\n"
            f"    end repeat\n"
            f"    if not frontmost of proc then error "
            f'"Kindle process did not become frontmost"\n'
            f"    tell proc\n"
            f"        set b to position of window 1\n"
            f"        set s to size of window 1\n"
            f"        set cx to (item 1 of b) + (item 1 of s) / 2\n"
            f"        set cy to (item 2 of b) + (item 2 of s) * 0.55\n"
            f"        click at {{cx, cy}}\n"
            f"    end tell\n"
            f"    delay 0.15\n"
            f"    key code {key_code}\n"
            f"end tell"
        )
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if result.returncode != 0:
            raise CaptureError(f"failed to send page-turn keystroke: {result.stderr.strip()}")
