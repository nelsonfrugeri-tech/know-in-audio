# Architecture

## Premise

Turn chapters of books the user owns and reads in the Kindle app on their Mac
into a personal audiobook. The only content source is what the screen **is
already rendering** — captured as an image and OCR'd. No decryption, no DRM, no
file extraction, no redistribution. That boundary shapes every decision below.

## The pipeline

Five decoupled stages, each reading the previous stage's artifact from disk and
writing its own:

```
capture ──▶ ocr ──▶ clean ──▶ tts ──▶ stitch
 (png)     (txt)    (txt)    (mp3×N)   (mp3)
```

**Why persist every stage.** The expensive, flaky work — driving the Kindle
window page-by-page and OCR'ing each capture — runs once. Iterating on narration
(voice, model) only re-reads the cleaned `.txt`. So any stage slice is runnable
independently, and `--from-text` skips straight to TTS.

## Artifacts and contracts

Everything lives under a **workspace** directory. `artifacts.Workspace` is the
single source of truth for paths — no stage hard-codes a filename.

| Stage     | Consumes                         | Produces                              |
|-----------|----------------------------------|---------------------------------------|
| `capture` | the Kindle reading window (live) | `pages/page_NNNN.png`                 |
| `ocr`     | `pages/page_NNNN.png`            | `raw.txt` (pages concatenated, marked)|
| `clean`   | `raw.txt`                        | `clean.txt`                           |
| `tts`     | `clean.txt`                      | `audio/chunk_NNNN.mp3`                |
| `stitch`  | `audio/chunk_NNNN.mp3`           | `output.mp3`                          |

A stage must not reach past its immediate input artifact. This is what makes the
stages independently runnable and testable.

## Orchestration

`pipeline.py` owns:

- `Stage` — the enum (`CAPTURE`, `OCR`, `CLEAN`, `TTS`, `STITCH`).
- `STAGE_ORDER` — the fixed sequence.
- `PipelineContext` — the workspace, settings, injected backends, and a logger.
- `run_pipeline(ctx, from_stage, to_stage, registry)` — runs the stage slice in
  order, dispatching through a **registry** (`dict[Stage, StageFn]`).

The registry indirection is deliberate: `default_registry()` wires the real stage
functions, but tests inject fakes. That is how the pipeline is exercised
end-to-end on Linux without any macOS/network/ffmpeg dependency.

## Backends behind Protocols

`protocols.py` defines:

- `OcrBackend.recognize_page(image_path) -> str` — default impl is local Apple
  Vision via `ocrmac` (`recognition_level="accurate"`, pt-BR/en-US preference).
  An OpenRouter vision-LLM backend is a pluggable fallback; the default stays
  local (fast, free, and the on-screen text is crisp, not a scan).
- `TtsBackend.synthesize(text, *, model, voice, response_format) -> bytes` —
  default impl calls OpenRouter's OpenAI-compatible `/audio/speech`. Model and
  voice are parameters, never hard-coded, and validated against the Models API
  (`output_modalities=speech`).

Backends are injected through `PipelineContext`, so a stage never news up a
concrete backend itself.

## macOS specifics (capture)

- Locate the reading window by `windowID` via Quartz
  (`CGWindowListCopyWindowInfo`) and capture just it with `screencapture -l` —
  more reliable than full-screen automation and avoids other windows.
- Turn the page by sending a `key code` via AppleScript.
- Detect end-of-chapter by hashing consecutive captures: two identical hashes ⇒
  the app stopped advancing.
- Requires **Screen Recording** and **Accessibility** permissions. Missing
  permissions are the #1 cause of black screenshots / unsent keystrokes — the
  capture stage must detect and report this early with an actionable message.

All of the above is imported and shelled **lazily**, inside the capture
functions, so importing the package never requires macOS.

## Where quality is decided: `clean`

Narration quality is made or lost in `clean`, not TTS. Its heuristics (each
individually testable with synthetic pages):

- undo end-of-line hyphenation,
- remove repeated running headers/footers (book title, page number) by frequency,
- join intra-paragraph line breaks into flowing text,
- de-duplicate the overlap Kindle sometimes creates by repeating the last line at
  the top of the next page.

These are heuristics meant to be reviewed against the produced `.txt` and
calibrated — hence they get dedicated tests.

## Chunking for TTS

`clean.txt` is split by sentence into chunks below the model's context limit
(some are ~4k chars) before synthesis; the resulting `chunk_NNNN.mp3` files are
concatenated with `ffmpeg concat` in `stitch`.
