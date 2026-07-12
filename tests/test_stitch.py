from __future__ import annotations

from pathlib import Path

import pytest

from kindle2audio.artifacts import Workspace
from kindle2audio.config import Settings
from kindle2audio.logging import get_logger
from kindle2audio.pipeline import PipelineContext
from kindle2audio.stages.stitch import (
    StitchError,
    build_concat_list,
    chunk_number,
    discover_chunks,
    run,
    verify_contiguous,
)


def _make_chunks(ws: Workspace, numbers: list[int]) -> None:
    ws.ensure()
    for n in numbers:
        ws.audio_chunk(n, "wav").write_bytes(b"AUDIO")


def _ctx(ws: Workspace) -> PipelineContext:
    return PipelineContext(workspace=ws, settings=Settings(), log=get_logger())


# --- discovery / ordering ------------------------------------------------------


def test_chunk_number_parses_filename() -> None:
    assert chunk_number(Path("audio/chunk_0139.wav")) == 139


def test_discover_chunks_sorts_numerically_not_lexically(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    _make_chunks(ws, [10, 2, 1, 9])  # lexical order would put 10 before 2
    assert [chunk_number(p) for p in discover_chunks(ws)] == [1, 2, 9, 10]


# --- contiguity guard ----------------------------------------------------------


def test_verify_contiguous_accepts_full_sequence(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    _make_chunks(ws, [1, 2, 3])
    verify_contiguous(discover_chunks(ws))  # no raise


def test_verify_contiguous_raises_on_gap(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    _make_chunks(ws, [1, 3])  # missing 2
    with pytest.raises(StitchError):
        verify_contiguous(discover_chunks(ws))


# --- concat list ---------------------------------------------------------------


def test_build_concat_list_is_ordered_and_quoted(tmp_path: Path) -> None:
    chunks = [tmp_path / "chunk_0001.wav", tmp_path / "chunk_0002.wav"]
    lines = build_concat_list(chunks).strip().splitlines()
    assert lines == [
        f"file '{(tmp_path / 'chunk_0001.wav').resolve()}'",
        f"file '{(tmp_path / 'chunk_0002.wav').resolve()}'",
    ]


# --- run() with a fake runner --------------------------------------------------


def test_run_passes_chunks_to_runner_in_order(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    _make_chunks(ws, [3, 1, 2])  # created out of order on disk
    seen: dict[str, object] = {}

    def fake_runner(chunks: list[Path], output: Path) -> None:
        seen["order"] = [chunk_number(p) for p in chunks]
        seen["output"] = output

    run(_ctx(ws), runner=fake_runner)

    assert seen["order"] == [1, 2, 3]  # strictly ascending
    assert seen["output"] == ws.output_audio


def test_run_aborts_before_running_when_chunks_have_a_gap(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    _make_chunks(ws, [1, 2, 4])  # missing 3
    called = False

    def fake_runner(chunks: list[Path], output: Path) -> None:
        nonlocal called
        called = True

    with pytest.raises(StitchError):
        run(_ctx(ws), runner=fake_runner)
    assert called is False  # never concatenates a broken sequence


def test_run_raises_without_chunks(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    with pytest.raises(StitchError):
        run(_ctx(ws), runner=lambda chunks, output: None)
