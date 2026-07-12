"""Stage 5 — stitch. See docs/TASKS.md #5.

Consumes: ``audio/chunk_NNNN.*`` files.
Produces: ``ctx.workspace.output_audio`` (a single ``output.mp3``).

Concatenates the chunks **strictly in numeric order** into one file. Order and
completeness are enforced before anything is written: chunks are sorted by their
parsed number and verified to be a gap-free ``1..N`` sequence, so the final audio
can never come out reordered or missing a piece. ffmpeg is shelled lazily (its
concat demuxer reads the list in exactly the order we give it) and its absence is
reported with an actionable message.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from ..artifacts import Workspace
from ..pipeline import PipelineContext, StageError

#: A runner concatenates the ordered chunk paths into ``output``. Injectable for tests.
Runner = Callable[[Sequence[Path], Path], None]

_CHUNK_SUFFIXES = {".wav", ".mp3", ".opus", ".pcm"}


class StitchError(StageError):
    """Raised for missing chunks, a non-contiguous sequence, or an ffmpeg failure."""


def chunk_number(path: Path) -> int:
    """Parse the number from a ``chunk_NNNN.*`` filename."""
    return int(path.stem.split("_")[1])


def discover_chunks(workspace: Workspace) -> list[Path]:
    """All audio chunks, sorted by their numeric index (not lexicographically)."""
    candidates = [
        p for p in workspace.audio_dir.glob("chunk_*") if p.suffix.lower() in _CHUNK_SUFFIXES
    ]
    return sorted(candidates, key=chunk_number)


def verify_contiguous(chunks: Sequence[Path]) -> None:
    """Fail unless the chunks are exactly ``chunk_0001..chunk_000N`` with no gaps."""
    numbers = [chunk_number(p) for p in chunks]
    expected = list(range(1, len(numbers) + 1))
    if numbers != expected:
        missing = sorted(set(expected) - set(numbers))
        duplicates = sorted({n for n in numbers if numbers.count(n) > 1})
        raise StitchError(
            "audio chunks are not a contiguous 1..N sequence "
            f"(found {len(numbers)} files; missing={missing[:10]} duplicates={duplicates[:10]}). "
            "Re-run the tts stage so every chunk is present."
        )


def build_concat_list(chunks: Sequence[Path]) -> str:
    """The ffmpeg concat-demuxer list, one absolute path per line, in order."""
    lines = []
    for path in chunks:
        escaped = str(path.resolve()).replace("'", r"'\''")  # single-quote for ffmpeg
        lines.append(f"file '{escaped}'")
    return "\n".join(lines) + "\n"


def _ffmpeg_runner(chunks: Sequence[Path], output: Path) -> None:
    import shutil
    import subprocess

    if shutil.which("ffmpeg") is None:
        raise StitchError(
            "ffmpeg is not installed — needed to stitch the final audio. "
            "Install it (macOS: `brew install ffmpeg`) and re-run the stitch stage."
        )
    list_file = output.parent / "concat_list.txt"
    list_file.write_text(build_concat_list(chunks), encoding="utf-8")
    result = subprocess.run(
        # -f concat reads the list in the given order; re-encode to a compact mp3.
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c:a",
            "libmp3lame",
            "-q:a",
            "2",
            str(output),
        ],
        capture_output=True,
        text=True,
    )
    list_file.unlink(missing_ok=True)
    if result.returncode != 0 or not output.exists():
        raise StitchError(f"ffmpeg concat failed: {result.stderr.strip()[-500:]}")


def run(ctx: PipelineContext, *, runner: Runner | None = None) -> None:
    chunks = discover_chunks(ctx.workspace)
    if not chunks:
        raise StitchError(
            f"no audio chunks in {ctx.workspace.audio_dir} — run the tts stage first."
        )
    verify_contiguous(chunks)

    (runner or _ffmpeg_runner)(chunks, ctx.workspace.output_audio)
    ctx.log.info(
        "stitch.done",
        chunks=len(chunks),
        first=chunks[0].name,
        last=chunks[-1].name,
        output=str(ctx.workspace.output_audio),
    )
