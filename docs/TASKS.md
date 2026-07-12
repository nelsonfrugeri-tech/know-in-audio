# Tasks

Work these in order. Each builds one stage (or cross-cutting concern) against the
contracts in `docs/ARCHITECTURE.md`. Before writing a stage, confirm you
understand the artifact it consumes and the artifact it produces. Don't regress
the green base suite.

Every stage module currently ships a stub that raises `NotImplementedError`
pointing back to its issue here. Implementing an issue = filling in that module +
its tests; the orchestration, workspace, config, logging, and CLI are already
wired.

---

## #1 — `capture`: drive the Kindle window and save page images

**Consumes:** the live Kindle reading window · **Produces:** `pages/page_NNNN.png`

- Locate the reading window by `windowID` via Quartz (`CGWindowListCopyWindowInfo`);
  match by owner app name / title. Fail with an actionable error if not found.
- Capture just that window with `screencapture -l <windowID>`.
- Turn the page by sending `key code` (config `page_turn_key_code`) via AppleScript,
  honoring `capture_delay_seconds` between turns.
- Detect end-of-chapter: hash consecutive captures; stop when two are identical
  (cap at `max_pages`).
- Detect missing **Screen Recording** / **Accessibility** permissions early and
  report how to grant them (black-screenshot / unsent-key symptom).
- All macOS imports/shelling stay lazy inside functions. Tests: window-selection
  and end-detection logic with fakes (no real screen); guard the permission path.

## #2 — `ocr`: recognize text from page images

**Consumes:** `pages/page_NNNN.png` · **Produces:** `raw.txt`

- Define/confirm `OcrBackend` Protocol usage; default `VisionOcrBackend` via
  `ocrmac` (`recognition_level="accurate"`, languages from `ocr_languages`).
- Iterate page images in order; write `raw.txt` with clear per-page markers so
  `clean` can reason about page boundaries (needed for header/footer + overlap).
- Add a pluggable OpenRouter vision-LLM backend as fallback (`ocr_backend` config).
- Tests: backend selection + `raw.txt` assembly with a fake `OcrBackend`.

## #3 — `clean`: heuristics that decide narration quality

**Consumes:** `raw.txt` · **Produces:** `clean.txt`

- Undo end-of-line hyphenation.
- Remove repeated running headers/footers by frequency across pages.
- Join intra-paragraph line breaks; preserve paragraph boundaries.
- De-duplicate page-top/bottom overlap lines.
- Each heuristic is a small, independently testable function. Ship synthetic-page
  fixtures covering every case above.

## #4 — `tts`: synthesize audio chunks via OpenRouter

**Consumes:** `clean.txt` · **Produces:** `audio/chunk_NNNN.mp3`

- Split by sentence into chunks under `tts_max_chars` (respect model context).
- `OpenRouterTtsBackend.synthesize` → OpenAI-compatible `/audio/speech`; write one
  file per chunk. Model/voice are parameters, not hard-coded.
- Validate the model slug/voice against the Models API (`output_modalities=speech`)
  and fail early with a clear message if invalid.
- Tests: sentence chunking (boundaries, long sentences, char cap) with a fake
  `TtsBackend`; no network in tests.

## #5 — `stitch`: concatenate chunks into one file

**Consumes:** `audio/chunk_NNNN.mp3` · **Produces:** `output.mp3`

- Concatenate ordered chunks with `ffmpeg concat`. Late-import/shell ffmpeg;
  detect its absence with an actionable error.
- Tests: concat list assembly + ordering with a fake runner (no real ffmpeg).

## #6 — polish: `--from-text`, resumability, config surface

- Confirm `--from-text` seeds `clean.txt` and starts at `tts`; document resuming
  from any stage. Round out `Settings` and structlog output. Extend CLI tests.

## #7 — CI: keep the base suite green on Linux

- GitHub Actions: `uv sync --extra dev`, `ruff check`, `ruff format --check`,
  `mypy`, `pytest`. No macOS/network deps in the base job.
