from __future__ import annotations

from pathlib import Path

import pytest

from kindle2audio.artifacts import Workspace
from kindle2audio.config import Settings
from kindle2audio.logging import get_logger
from kindle2audio.pipeline import PipelineContext
from kindle2audio.stages.tts import (
    NARRATION_INSTRUCTIONS,
    TtsError,
    chunk_text,
    resolve_backend,
    run,
    sentences,
)


class FakeTtsBackend:
    """Records synth calls and returns deterministic fake audio bytes."""

    name = "fake"

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def synthesize(
        self,
        text: str,
        *,
        model: str,
        voice: str,
        instructions: str | None = None,
        response_format: str = "mp3",
        speed: float = 1.0,
    ) -> bytes:
        self.calls.append(
            {"text": text, "model": model, "voice": voice, "instructions": instructions}
        )
        return b"AUDIO:" + text[:8].encode("utf-8")


def _ctx(ws: Workspace, backend: FakeTtsBackend, **overrides: object) -> PipelineContext:
    settings = Settings(tts_model="some-tts", tts_voice="alloy", **overrides)
    return PipelineContext(workspace=ws, settings=settings, tts_backend=backend, log=get_logger())


# --- sentence splitting + chunking --------------------------------------------


def test_sentences_splits_on_terminal_punctuation() -> None:
    assert sentences("Uma frase. E outra! E mais? Fim.") == [
        "Uma frase.",
        "E outra!",
        "E mais?",
        "Fim.",
    ]


def test_sentences_empty_text_is_empty_list() -> None:
    assert sentences("   \n  ") == []


def test_chunk_text_packs_sentences_without_splitting_them() -> None:
    text = "Frase um. Frase dois. Frase três."
    chunks = chunk_text(text, max_chars=25)
    # sentences are packed together while they fit, never cut mid-sentence
    assert chunks == ["Frase um. Frase dois.", "Frase três."]
    assert all(len(c) <= 25 for c in chunks)


def test_chunk_text_hard_splits_an_oversized_sentence() -> None:
    text = "palavra " * 10  # one 79-char "sentence" with no terminal punctuation
    chunks = chunk_text(text.strip() + ".", max_chars=20)
    assert all(len(c) <= 20 for c in chunks)
    assert "".join(c.replace(" ", "") for c in chunks).startswith("palavra")


def test_chunk_text_empty_is_no_chunks() -> None:
    assert chunk_text("", max_chars=100) == []


# --- run() with a fake backend ------------------------------------------------


def test_run_synthesizes_each_chunk_to_a_file(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    ws.clean_text.write_text("Frase um. Frase dois. Frase três.", encoding="utf-8")
    backend = FakeTtsBackend()

    run(_ctx(ws, backend, tts_max_chars=25))

    # 2 chunks (see chunking test) → 2 .wav files, in order
    assert ws.audio_chunk(1, "wav").exists()
    assert ws.audio_chunk(2, "wav").exists()
    assert not ws.audio_chunk(3, "wav").exists()
    assert ws.audio_chunk(1, "wav").read_bytes().startswith(b"AUDIO:")


def test_run_respects_max_chunks(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    ws.clean_text.write_text("Frase um. Frase dois. Frase três.", encoding="utf-8")
    backend = FakeTtsBackend()

    run(_ctx(ws, backend, tts_max_chars=15, tts_max_chunks=2))

    assert len(backend.calls) == 2  # only the first 2 of 3 chunks
    assert ws.audio_chunk(1, "wav").exists()
    assert ws.audio_chunk(2, "wav").exists()
    assert not ws.audio_chunk(3, "wav").exists()


def test_run_passes_model_voice_and_instructions(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    ws.clean_text.write_text("Uma frase só.", encoding="utf-8")
    backend = FakeTtsBackend()

    run(_ctx(ws, backend))

    call = backend.calls[0]
    assert call["model"] == "some-tts"
    assert call["voice"] == "alloy"
    assert call["instructions"] == NARRATION_INSTRUCTIONS  # default brief used


def test_run_uses_custom_instructions_when_configured(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    ws.clean_text.write_text("Uma frase só.", encoding="utf-8")
    backend = FakeTtsBackend()

    run(_ctx(ws, backend, tts_instructions="fale rápido"))

    assert backend.calls[0]["instructions"] == "fale rápido"


def test_run_requires_model_and_voice(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    ws.clean_text.write_text("Uma frase.", encoding="utf-8")
    # explicitly unset the model (the default is Gemini) to exercise the guard
    ctx = PipelineContext(
        workspace=ws, settings=Settings(tts_model=None), tts_backend=FakeTtsBackend()
    )
    with pytest.raises(TtsError):
        run(ctx)


def test_run_rejects_empty_clean_text(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    ws.clean_text.write_text("   ", encoding="utf-8")
    with pytest.raises(TtsError):
        run(_ctx(ws, FakeTtsBackend()))


# --- backend selection ---------------------------------------------------------


def test_resolve_backend_requires_api_key() -> None:
    with pytest.raises(TtsError):
        resolve_backend(Settings(openrouter_api_key=None))


def test_resolve_backend_builds_openrouter_with_key() -> None:
    backend = resolve_backend(Settings(openrouter_api_key="sk-test"))
    assert backend.name == "openrouter"
