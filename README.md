# know-in-audio

Turn knowledge you own into audio you can listen to. **know-in-audio** is a home
for small, focused pipelines that transform a source of knowledge into a personal
audio narration — each one a self-contained module.

- **`kindle2audio`** — the first module: capture chapters of a book *you own* from
  the Kindle app on your Mac, OCR them, clean the text, and narrate it as an
  audiobook. *(This is what's built today.)*
- *Planned:* `youtube2audio` and other `*2audio` modules as sibling pipelines.

---

## The boundary that defines the project

Every module stays strictly personal and respects the source. For `kindle2audio`
specifically: it only captures what your screen **is already rendering** (the
"analog hole") and OCRs that image. It **never** decrypts the book file, **never**
touches DRM, **never** extracts the `.azw`/`.kfx`, and the output is **never**
redistributed. Personal use, on content you already own, on your own hardware.

---

## Module: `kindle2audio`

Five decoupled stages, each persisting its artifact to disk so any slice re-runs
on its own:

```
capture (Kindle) → ocr (Apple Vision) → clean → tts (OpenRouter) → stitch (ffmpeg)
   pages/*.png        raw.txt          clean.txt   audio/chunk_*.wav    output.mp3
```

Persisting every stage is deliberate: the expensive, flaky part (driving the
Kindle window page-by-page + OCR) runs **once**; iterating on voice/model reuses
only the cleaned `.txt`.

### Requirements

- **Python 3.11+** and [**uv**](https://docs.astral.sh/uv/).
- **macOS** for `capture`/`ocr` (Quartz + Apple Vision via `ocrmac`), with
  **Screen Recording** and **Accessibility** granted to your terminal.
- **ffmpeg** for `stitch` (`brew install ffmpeg`).
- An **OpenRouter** API key for `tts` (`OPEN_ROUTER_KEY`). Default voice model is
  Google **Gemini 3.1 Flash TTS** (strong native pt-BR); model/voice are config.

### Install

```bash
uv sync --extra dev --extra macos   # drop --extra macos off a Mac
```

### Usage

```bash
# One chapter, page range you choose (position the Kindle on the first page):
uv run --extra macos kindle2audio --workspace workspaces/my-book \
  --from-page 10 --to-page 60

# Run a stage slice (e.g. re-OCR + clean without re-capturing):
uv run --extra macos kindle2audio --workspace workspaces/my-book \
  --from-stage ocr --to-stage clean

# Synthesize the audiobook, then merge chunks into one mp3:
OPEN_ROUTER_KEY=... uv run --extra macos kindle2audio \
  --workspace workspaces/my-book --from-stage tts --to-stage tts
uv run kindle2audio --workspace workspaces/my-book --from-stage stitch --to-stage stitch

# Skip capture/OCR/clean and narrate an existing text file:
uv run kindle2audio --workspace workspaces/my-book --from-text path/to/chapter.txt
```

Configuration is via `K2A_*` env vars, a `.env` file, or CLI flags — see
`.env.example` and `src/kindle2audio/config.py`.

---

## Development

```bash
uv run --extra dev pytest              # test suite (Linux-safe: fakes, no macOS/network)
uv run --extra dev ruff check . && uv run --extra dev ruff format --check .
uv run --extra dev mypy src            # strict
```

macOS-only libraries (`Quartz`, `ocrmac`) are imported **lazily** inside the
functions that use them, so the package imports and the base suite runs on Linux.

See `docs/ARCHITECTURE.md` for the contracts between stages and the design
rationale, and `CLAUDE.md` for conventions.

## What never gets committed

Generated artifacts stay local — the repo holds **only source and docs**.
`workspaces/` (captured pages, OCR text, audio), `scratch/`, `*.mp3`/`*.wav`/
`*.png`, `.env`, and tooling caches are all in `.gitignore`.

## License

MIT — see `pyproject.toml`.
