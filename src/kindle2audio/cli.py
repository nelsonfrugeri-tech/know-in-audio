"""Command-line entry point: parse args into a RunPlan, then run the pipeline."""

from __future__ import annotations

import argparse
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .artifacts import Workspace
from .config import Settings
from .logging import configure_logging, get_logger
from .pipeline import STAGE_ORDER, PipelineContext, Stage, StageError, run_pipeline

_STAGE_NAMES = [s.value for s in STAGE_ORDER]


@dataclass(slots=True)
class RunPlan:
    """A resolved intent to run: which workspace, which stage slice, optional seed."""

    workspace: Path
    from_stage: Stage
    to_stage: Stage
    from_text: Path | None = None
    from_page: int | None = None
    to_page: int | None = None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kindle2audio",
        description=(
            "Personal pipeline: capture your own Kindle pages on screen, OCR, "
            "clean, and narrate them as audio."
        ),
    )
    parser.add_argument(
        "--workspace",
        required=True,
        type=Path,
        help="Directory holding this run's artifacts (pages/, raw.txt, clean.txt, audio/).",
    )
    parser.add_argument(
        "--from-stage",
        choices=_STAGE_NAMES,
        default=Stage.CAPTURE.value,
        help="First stage to run (default: capture).",
    )
    parser.add_argument(
        "--to-stage",
        choices=_STAGE_NAMES,
        default=Stage.STITCH.value,
        help="Last stage to run (default: stitch).",
    )
    parser.add_argument(
        "--from-text",
        type=Path,
        default=None,
        help=(
            "Skip capture/OCR/clean: seed clean.txt from this file and start at tts. "
            "Overrides --from-stage."
        ),
    )
    parser.add_argument(
        "--from-page",
        type=int,
        default=None,
        help=(
            "Real page number of the FIRST capture — position the Kindle on this "
            "page before running. Output images are numbered from here (default: 1)."
        ),
    )
    parser.add_argument(
        "--to-page",
        type=int,
        default=None,
        help=(
            "Last page number to capture (inclusive) — e.g. capture one chapter with "
            "--from-page 10 --to-page 60. Omit to capture until the chapter stops "
            "advancing (bounded by max_pages)."
        ),
    )
    return parser


def plan_from_args(args: argparse.Namespace, parser: argparse.ArgumentParser) -> RunPlan:
    """Turn parsed args into a validated RunPlan (does not touch disk)."""
    from_stage = Stage(args.from_stage)
    to_stage = Stage(args.to_stage)

    if args.from_text is not None:
        # --from-text is the "iterate on narration only" path.
        from_stage = Stage.TTS

    if STAGE_ORDER.index(from_stage) > STAGE_ORDER.index(to_stage):
        parser.error(f"--from-stage {from_stage.value!r} comes after --to-stage {to_stage.value!r}")

    if args.from_page is not None and args.from_page < 1:
        parser.error(f"--from-page must be >= 1, got {args.from_page}")
    if args.to_page is not None:
        effective_from = args.from_page if args.from_page is not None else 1
        if args.to_page < effective_from:
            parser.error(f"--to-page ({args.to_page}) must be >= --from-page ({effective_from})")

    return RunPlan(
        workspace=args.workspace,
        from_stage=from_stage,
        to_stage=to_stage,
        from_text=args.from_text,
        from_page=args.from_page,
        to_page=args.to_page,
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    plan = plan_from_args(args, parser)

    # CLI page-range flags override the config/env defaults for this run.
    overrides: dict[str, Any] = {}
    if plan.from_page is not None:
        overrides["from_page"] = plan.from_page
    if plan.to_page is not None:
        overrides["to_page"] = plan.to_page
    settings = Settings(**overrides)
    configure_logging(level=settings.log_level, json=settings.log_json)
    log = get_logger()

    workspace = Workspace(plan.workspace)
    workspace.ensure()

    if plan.from_text is not None:
        if not plan.from_text.is_file():
            parser.error(f"--from-text file not found: {plan.from_text}")
        shutil.copyfile(plan.from_text, workspace.clean_text)
        log.info("seed.clean_text", source=str(plan.from_text))

    ctx = PipelineContext(workspace=workspace, settings=settings, log=log)

    try:
        run_pipeline(ctx, from_stage=plan.from_stage, to_stage=plan.to_stage)
    except NotImplementedError as exc:
        log.error("stage.not_implemented", detail=str(exc))
        return 2
    except StageError as exc:
        log.error("stage.failed", detail=str(exc))
        return 1

    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
