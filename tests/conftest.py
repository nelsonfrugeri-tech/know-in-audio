"""Shared fixtures. The pipeline is exercised with fake stages/backends so the base
suite runs anywhere (no macOS, no network, no ffmpeg)."""

from __future__ import annotations

from pathlib import Path

import pytest

from kindle2audio.artifacts import Workspace
from kindle2audio.config import Settings
from kindle2audio.pipeline import PipelineContext, Stage, StageFn


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    ws = Workspace(tmp_path / "ws")
    ws.ensure()
    return ws


@pytest.fixture
def context(workspace: Workspace) -> PipelineContext:
    return PipelineContext(workspace=workspace, settings=Settings())


@pytest.fixture
def recording_registry() -> tuple[dict[Stage, StageFn], list[Stage]]:
    """A registry whose fake stages append their identity to a shared call log."""
    calls: list[Stage] = []

    def make(stage: Stage) -> StageFn:
        def _run(_ctx: PipelineContext) -> None:
            calls.append(stage)

        return _run

    registry = {stage: make(stage) for stage in Stage}
    return registry, calls
