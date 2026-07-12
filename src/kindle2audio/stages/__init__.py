"""Pipeline stages, one module each: capture, ocr, clean, tts, stitch.

Each exposes ``run(ctx: PipelineContext) -> None`` and persists its artifact under
``ctx.workspace``. Stages are stubs until their issue in docs/TASKS.md is done.
"""

from __future__ import annotations
