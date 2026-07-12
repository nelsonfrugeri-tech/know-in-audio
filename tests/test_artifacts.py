from __future__ import annotations

from pathlib import Path

from kindle2audio.artifacts import Workspace


def test_page_and_chunk_paths_are_zero_padded(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    assert ws.page_image(1).name == "page_0001.png"
    assert ws.page_image(42).name == "page_0042.png"
    assert ws.audio_chunk(7).name == "chunk_0007.mp3"
    assert ws.audio_chunk(7, ext="wav").name == "chunk_0007.wav"


def test_artifact_paths_live_under_root(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    assert ws.raw_text == tmp_path / "raw.txt"
    assert ws.clean_text == tmp_path / "clean.txt"
    assert ws.output_audio == tmp_path / "output.mp3"
    assert ws.page_image(1).parent == ws.pages_dir
    assert ws.audio_chunk(1).parent == ws.audio_dir


def test_ensure_creates_the_tree(tmp_path: Path) -> None:
    ws = Workspace(tmp_path / "ws")
    ws.ensure()
    assert ws.root.is_dir()
    assert ws.pages_dir.is_dir()
    assert ws.audio_dir.is_dir()
    # idempotent
    ws.ensure()
    assert ws.root.is_dir()
