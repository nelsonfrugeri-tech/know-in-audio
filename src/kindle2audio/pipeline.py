"""Stage ordering and the orchestrator that runs a slice of the pipeline."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .artifacts import Workspace
from .config import Settings
from .logging import get_logger
from .protocols import OcrBackend, TtsBackend


class StageError(RuntimeError):
    """Base for errors a stage raises to abort the run with an actionable message.

    The CLI catches these and prints the message cleanly (no traceback), so stages
    can fail on bad state — missing permissions, no pages, no API key — with guidance.
    """


class Stage(StrEnum):
    """The ordered pipeline stages. Values double as CLI names."""

    CAPTURE = "capture"
    OCR = "ocr"
    CLEAN = "clean"
    TTS = "tts"
    STITCH = "stitch"


STAGE_ORDER: tuple[Stage, ...] = (
    Stage.CAPTURE,
    Stage.OCR,
    Stage.CLEAN,
    Stage.TTS,
    Stage.STITCH,
)


@dataclass(slots=True)
class PipelineContext:
    """Everything a stage needs: paths, settings, injected backends, a logger."""

    workspace: Workspace
    settings: Settings
    ocr_backend: OcrBackend | None = None
    tts_backend: TtsBackend | None = None
    log: Any = field(default_factory=get_logger)


#: A stage is a callable that performs its work and persists its artifact.
StageFn = Callable[[PipelineContext], None]


def default_registry() -> dict[Stage, StageFn]:
    """Wire the real stage implementations.

    Imported lazily so that pulling in a single stage (which may carry macOS or
    network specifics) is deferred until the pipeline actually runs.
    """
    from .stages import capture, clean, ocr, stitch, tts

    return {
        Stage.CAPTURE: capture.run,
        Stage.OCR: ocr.run,
        Stage.CLEAN: clean.run,
        Stage.TTS: tts.run,
        Stage.STITCH: stitch.run,
    }


def stages_between(start: Stage, end: Stage) -> list[Stage]:
    """The inclusive stage slice from ``start`` to ``end``, in pipeline order."""
    i, j = STAGE_ORDER.index(start), STAGE_ORDER.index(end)
    if i > j:
        raise ValueError(f"from-stage {start.value!r} comes after to-stage {end.value!r}")
    return list(STAGE_ORDER[i : j + 1])


def run_pipeline(
    ctx: PipelineContext,
    *,
    from_stage: Stage = Stage.CAPTURE,
    to_stage: Stage = Stage.STITCH,
    registry: Mapping[Stage, StageFn] | None = None,
) -> None:
    """Run the stage slice ``[from_stage, to_stage]`` in order.

    Dispatch goes through ``registry`` (defaulting to the real stages) so tests can
    inject fakes and exercise the whole pipeline without macOS/network/ffmpeg.
    """
    registry = registry if registry is not None else default_registry()
    for stage in stages_between(from_stage, to_stage):
        ctx.log.info("stage.start", stage=stage.value)
        registry[stage](ctx)
        ctx.log.info("stage.done", stage=stage.value)
