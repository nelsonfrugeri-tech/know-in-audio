# CLAUDE.md — kindle2audio

Conventions and guardrails for working in this repo. Read alongside
`docs/ARCHITECTURE.md` (contracts) and `docs/TASKS.md` (issues, in order).

## The ethical boundary (non-negotiable)

Only ever capture what the screen **is already rendering** and OCR that image.
Never decrypt the book file, never touch DRM, never extract `.azw`/`.kfx`, never
redistribute output. If a task seems to require crossing this line — even if it
"makes things easier" — stop and flag it. This is strictly personal use of
content the user already owns, on their own hardware.

## Conventions

- **Python 3.11+**, complete type hints on all public functions.
- **uv** for the environment, **ruff** for lint/format, **pytest** for tests,
  **structlog** instead of `print`.
- **Late imports of macOS-only libs.** `Quartz`, `ocrmac`, and any
  `screencapture`/AppleScript shelling live *inside* the functions that use them,
  never at module top level, so the package imports and the base suite runs on
  Linux CI. New macOS code must follow this.
- **Stages are decoupled and persist their artifact.** Respect the contract each
  stage consumes and produces (see ARCHITECTURE.md). Before writing a stage,
  confirm you understand its input artifact and its output artifact.
- **Backends sit behind `Protocol`s.** OCR default is local Apple Vision; keep the
  OpenRouter vision-LLM fallback pluggable. TTS model/voice are **parameters**,
  not hard-coded — validate any slug/voice against the Models API
  (`output_modalities=speech`).
- **Do not regress green tests.** Add tests with new behavior; keep the base
  suite passing on Linux.

## Layout

```
src/kindle2audio/
  cli.py         # argument parsing → RunPlan → run_pipeline
  config.py      # Settings (pydantic-settings, K2A_* env)
  logging.py     # structlog configuration
  pipeline.py    # Stage enum, ordering, PipelineContext, run_pipeline
  artifacts.py   # Workspace — resolves every stage's artifact path
  protocols.py   # OcrBackend / TtsBackend Protocols
  stages/        # capture, ocr, clean, tts, stitch (one module per stage)
tests/           # Linux-safe base suite (uses fake stages/backends)
```

## Workflow

Evolve the project through `docs/TASKS.md` in order. Each stage stub raises
`NotImplementedError` pointing at its issue until implemented. The pipeline
orchestration, `Workspace`, config, logging, and CLI are already wired — a stage
issue is about filling in that one module and its tests, not re-plumbing.
