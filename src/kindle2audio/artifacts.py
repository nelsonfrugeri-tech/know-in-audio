"""The workspace layout — the single source of truth for every stage's paths."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Workspace:
    """Resolves the on-disk artifact of every stage under one root directory.

    No stage hard-codes a filename; they all go through this so the pipeline stays
    decoupled and each stage's input/output is unambiguous.
    """

    root: Path

    @property
    def pages_dir(self) -> Path:
        return self.root / "pages"

    @property
    def audio_dir(self) -> Path:
        return self.root / "audio"

    @property
    def raw_text(self) -> Path:
        """OCR output: page texts concatenated with markers."""
        return self.root / "raw.txt"

    @property
    def clean_text(self) -> Path:
        """Cleaned, narration-ready text; also the entry point for --from-text."""
        return self.root / "clean.txt"

    @property
    def output_audio(self) -> Path:
        return self.root / "output.mp3"

    def page_image(self, index: int) -> Path:
        """Path for the Nth captured page image (1-based)."""
        return self.pages_dir / f"page_{index:04d}.png"

    def audio_chunk(self, index: int, ext: str = "mp3") -> Path:
        """Path for the Nth synthesized audio chunk (1-based)."""
        return self.audio_dir / f"chunk_{index:04d}.{ext}"

    def ensure(self) -> None:
        """Create the workspace directory tree if it doesn't exist."""
        for directory in (self.root, self.pages_dir, self.audio_dir):
            directory.mkdir(parents=True, exist_ok=True)
