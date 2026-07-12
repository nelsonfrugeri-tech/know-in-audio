"""Runtime settings. Overridable via ``K2A_*`` env vars, a ``.env`` file, or CLI."""

from __future__ import annotations

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration for every stage. See ``.env.example`` for the env surface."""

    model_config = SettingsConfigDict(
        env_prefix="K2A_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # --- OpenRouter (TTS, and optional OCR LLM fallback) ---
    # Read from OPEN_ROUTER_KEY (preferred) or K2A_OPENROUTER_API_KEY.
    openrouter_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("OPEN_ROUTER_KEY", "K2A_OPENROUTER_API_KEY"),
    )
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    # --- capture (macOS) ---
    kindle_app_name: str = "Kindle"
    page_turn_key_code: int = 124  # right arrow
    capture_delay_seconds: float = 0.6
    # Capture one chapter as a page range: position the reader on ``from_page``,
    # and capture through ``to_page`` (inclusive). Output files are numbered by the
    # real page number. ``to_page = None`` → capture until the chapter stops
    # advancing, bounded by ``max_pages`` as a safety cap.
    from_page: int = 1
    to_page: int | None = None
    max_pages: int = 2000
    # Explicit-range only: retries when the screen didn't advance (dropped
    # page-turn or a frame grabbed mid-render) before concluding the book ended.
    capture_turn_retries: int = 3

    # --- ocr ---
    ocr_backend: str = "vision"  # "vision" (local) | "openrouter"
    ocr_languages: list[str] = Field(default_factory=lambda: ["pt-BR", "en-US"])
    ocr_llm_model: str | None = None  # required only when ocr_backend == "openrouter"
    # Reading-order columns per capture. Kindle two-page spreads are 2 columns;
    # set 1 if you capture single-page mode. See VisionOcrBackend / reading_order.
    ocr_columns: int = 2

    # --- tts ---
    # Default to Gemini 3.1 Flash TTS (strong native pt-BR). Still overridable via
    # K2A_TTS_MODEL / K2A_TTS_VOICE; validate new slugs against the Models API
    # (output_modalities=speech) and compare candidates via --from-text.
    tts_model: str | None = "google/gemini-3.1-flash-tts-preview"
    tts_voice: str | None = "Kore"
    # Gemini TTS caps output at ~90s per request and silently drops the rest, so
    # chunks must narrate in full within that (~15 chars/s → ~1350 chars; 1000
    # leaves margin). Raise this only for models without such a cap.
    tts_max_chars: int = 1000
    # Chunk container. "wav" makes the backend request pcm and wrap it (needed for
    # Gemini TTS, which only emits pcm); "mp3"/"opus" pass through for models that
    # support them. stitch (#5) re-encodes the chunks into the final mp3.
    tts_format: str = "wav"
    tts_pcm_rate: int = 24000  # sample rate of the model's pcm (Gemini = 24 kHz)
    tts_speed: float = 1.0
    # Cap how many chunks a run synthesizes — a cheap smoke test. None = all.
    tts_max_chunks: int | None = None
    # Delivery steering (accent/tone/pace) for models that accept `instructions`.
    # None → the built-in pt-BR audiobook narration prompt (see stages/tts.py).
    tts_instructions: str | None = None

    # --- logging ---
    log_level: str = "INFO"
    log_json: bool = False
