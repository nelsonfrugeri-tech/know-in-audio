from __future__ import annotations

import pytest

from kindle2audio.pipeline import (
    STAGE_ORDER,
    PipelineContext,
    Stage,
    StageFn,
    run_pipeline,
    stages_between,
)


def test_stage_order_is_the_documented_pipeline() -> None:
    assert STAGE_ORDER == (
        Stage.CAPTURE,
        Stage.OCR,
        Stage.CLEAN,
        Stage.TTS,
        Stage.STITCH,
    )


def test_stages_between_inclusive_slice() -> None:
    assert stages_between(Stage.OCR, Stage.TTS) == [Stage.OCR, Stage.CLEAN, Stage.TTS]
    assert stages_between(Stage.CLEAN, Stage.CLEAN) == [Stage.CLEAN]


def test_stages_between_rejects_reversed_range() -> None:
    with pytest.raises(ValueError):
        stages_between(Stage.TTS, Stage.OCR)


def test_run_pipeline_runs_full_slice_in_order(
    context: PipelineContext,
    recording_registry: tuple[dict[Stage, StageFn], list[Stage]],
) -> None:
    registry, calls = recording_registry
    run_pipeline(context, registry=registry)
    assert calls == list(STAGE_ORDER)


def test_run_pipeline_respects_from_and_to(
    context: PipelineContext,
    recording_registry: tuple[dict[Stage, StageFn], list[Stage]],
) -> None:
    registry, calls = recording_registry
    run_pipeline(context, from_stage=Stage.CLEAN, to_stage=Stage.TTS, registry=registry)
    assert calls == [Stage.CLEAN, Stage.TTS]


def test_default_registry_covers_every_stage() -> None:
    from kindle2audio.pipeline import default_registry

    registry = default_registry()
    assert set(registry) == set(Stage)
