"""Backend contracts. Concrete implementations are injected via PipelineContext."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class OcrBackend(Protocol):
    """Recognizes text from a single page image.

    Default implementation is local Apple Vision (via ``ocrmac``); an OpenRouter
    vision-LLM backend is a pluggable fallback. Kept behind this Protocol so the
    ``ocr`` stage never depends on a concrete engine.
    """

    name: str

    def recognize_page(self, image_path: Path) -> str:
        """Return the recognized text for one page image."""
        ...


@runtime_checkable
class TtsBackend(Protocol):
    """Synthesizes speech audio bytes from text.

    Default implementation calls OpenRouter's OpenAI-compatible ``/audio/speech``.
    ``model`` and ``voice`` are always parameters, never hard-coded.
    """

    name: str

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
        """Return encoded audio bytes for ``text`` in the given format.

        ``instructions`` steers delivery (accent, tone, pace) on models that
        support it (e.g. ``gpt-4o-mini-tts``); it is ignored by models that don't.
        """
        ...
