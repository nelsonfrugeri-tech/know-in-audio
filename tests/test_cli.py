from __future__ import annotations

from pathlib import Path

import pytest

from kindle2audio.cli import build_parser, main, plan_from_args
from kindle2audio.pipeline import Stage


def _plan(argv: list[str]):
    parser = build_parser()
    args = parser.parse_args(argv)
    return plan_from_args(args, parser)


def test_default_plan_is_full_pipeline(tmp_path: Path) -> None:
    plan = _plan(["--workspace", str(tmp_path)])
    assert plan.from_stage is Stage.CAPTURE
    assert plan.to_stage is Stage.STITCH
    assert plan.from_text is None


def test_explicit_stage_slice(tmp_path: Path) -> None:
    plan = _plan(["--workspace", str(tmp_path), "--from-stage", "clean", "--to-stage", "tts"])
    assert plan.from_stage is Stage.CLEAN
    assert plan.to_stage is Stage.TTS


def test_from_text_forces_start_at_tts(tmp_path: Path) -> None:
    text = tmp_path / "chapter.txt"
    plan = _plan(["--workspace", str(tmp_path), "--from-text", str(text)])
    assert plan.from_stage is Stage.TTS
    assert plan.from_text == text


def test_reversed_range_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        _plan(["--workspace", str(tmp_path), "--from-stage", "tts", "--to-stage", "ocr"])


def test_page_range_flows_into_plan(tmp_path: Path) -> None:
    plan = _plan(["--workspace", str(tmp_path), "--from-page", "10", "--to-page", "60"])
    assert plan.from_page == 10
    assert plan.to_page == 60


def test_page_range_defaults_to_none(tmp_path: Path) -> None:
    plan = _plan(["--workspace", str(tmp_path)])
    assert plan.from_page is None
    assert plan.to_page is None


def test_reversed_page_range_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        _plan(["--workspace", str(tmp_path), "--from-page", "60", "--to-page", "10"])


def test_zero_from_page_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        _plan(["--workspace", str(tmp_path), "--from-page", "0"])


def test_from_text_seeds_clean_and_starts_at_tts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # End-to-end through main(): clean.txt is seeded from the source, then tts runs.
    # With no API key configured, tts fails cleanly (StageError → exit code 1).
    monkeypatch.delenv("OPEN_ROUTER_KEY", raising=False)
    monkeypatch.delenv("K2A_OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("K2A_TTS_MODEL", "some-tts")
    monkeypatch.setenv("K2A_TTS_VOICE", "alloy")
    source = tmp_path / "chapter.txt"
    source.write_text("Era uma vez.", encoding="utf-8")
    ws = tmp_path / "ws"

    rc = main(["--workspace", str(ws), "--from-text", str(source)])

    assert rc == 1  # tts aborts cleanly: no OPEN_ROUTER_KEY
    assert (ws / "clean.txt").read_text(encoding="utf-8") == "Era uma vez."
