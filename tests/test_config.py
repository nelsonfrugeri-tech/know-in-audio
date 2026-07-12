from __future__ import annotations

import pytest

from kindle2audio.config import Settings


def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    # Ignore any real .env / K2A_* in the dev environment.
    monkeypatch.delenv("K2A_TTS_MODEL", raising=False)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.ocr_backend == "vision"
    assert settings.ocr_languages == ["pt-BR", "en-US"]
    assert settings.tts_model == "google/gemini-3.1-flash-tts-preview"  # default
    assert settings.tts_voice == "Kore"
    assert settings.tts_max_chars == 1000
    assert settings.page_turn_key_code == 124


def test_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("K2A_TTS_MODEL", "some/voice-model")
    monkeypatch.setenv("K2A_TTS_MAX_CHARS", "1500")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.tts_model == "some/voice-model"
    assert settings.tts_max_chars == 1500
