"""Stage 4 — tts. See docs/TASKS.md #4.

Consumes: ``ctx.workspace.clean_text``.
Produces: ``audio/chunk_NNNN.<fmt>`` — one synthesized file per text chunk.

``clean.txt`` is split by sentence into chunks under ``tts_max_chars`` (never
breaking a sentence), then each chunk is synthesized through a ``TtsBackend``.
The default backend calls OpenRouter's OpenAI-compatible ``/audio/speech``; model
and voice are parameters, never hard-coded. Delivery is steered by an
``instructions`` prompt — the pt-BR audiobook narration brief below.
"""

from __future__ import annotations

import re

from ..config import Settings
from ..pipeline import PipelineContext, StageError
from ..protocols import TtsBackend

#: The narration brief sent as `instructions` to steer the voice. Written for TTS
#: models that accept delivery instructions (e.g. gpt-4o-mini-tts). It names the
#: persona, the accent, the register, and — crucially for an audiobook — how to
#: pace, where to breathe, how to handle foreign/technical terms, and to read the
#: text verbatim and consistently (the audio is generated chunk by chunk).
NARRATION_INSTRUCTIONS = """\
Você é um narrador profissional de audiolivros, brasileiro nativo, com voz quente, \
clara e envolvente. Você está gravando o audiobook de um livro de não ficção de \
caráter técnico, lendo o conteúdo em voz alta para um ouvinte que quer aprender e \
acompanhar com conforto.

Idioma e sotaque: português brasileiro neutro e natural, como um locutor brasileiro \
experiente. Pronúncia impecável e fluente; jamais soe estrangeiro ou artificial.

Tom: caloroso, sereno e confiante, sem drama nem exagero. Soe genuinamente humano — \
nunca robótico, nunca monótono. Transmita interesse real pelo assunto, como quem \
explica algo fascinante a um amigo atento.

Ritmo e respiração: cadência pausada e agradável de audiolivro. Respeite a pontuação \
como sinais de respiração — pausa curta nas vírgulas, pausa mais longa nos pontos \
finais, e uma pausa maior entre parágrafos. Não corra; dê tempo ao ouvinte para \
absorver cada ideia. Mantenha um fluxo constante e relaxado.

Entonação e ênfase: use a melodia natural da fala brasileira. Destaque as palavras-chave, \
varie levemente o tom para não soar plano, e faça perguntas soarem como perguntas. \
Deixe o sentido guiar a entonação.

Assunto: este é um livro técnico de Engenharia de IA — trata de modelos de fundação, \
RAG (geração aumentada por recuperação), agentes de IA, memória, ferramentas e \
engenharia de prompts. Domine esse vocabulário para pronunciar tudo com naturalidade.

Termos técnicos, siglas e estrangeirismos: pronuncie termos em inglês (como "prompt", \
"token", "embeddings", "benchmark", "fine-tuning", "deploy", "retriever", "framework") \
do jeito natural que um profissional brasileiro de tecnologia falaria — sem traduzir. \
Leia "IA" como "i-á" e "RAG" como "rág" (uma sílaba); soletre em inglês as siglas quando \
for o natural ("ML", "NLP", "API" e "APIs"). Nomes próprios e títulos de artigos em \
inglês (Anthropic, Claude, Wikipedia, "Retrieval-Augmented Generation…") devem ser lidos \
naturalmente em inglês. Números, símbolos e abreviações, por extenso e em português.

Fidelidade: narre exatamente o texto fornecido, palavra por palavra. Não adicione, \
não resuma, não comente, não pule nada e não anuncie títulos de forma artificial — \
apenas leia com a entonação adequada.

Consistência: mantenha exatamente a mesma voz, tom, sotaque e ritmo do começo ao fim. \
O áudio é gerado em partes que serão emendadas, então cada trecho precisa soar como a \
continuação perfeita do anterior."""


class TtsError(StageError):
    """Raised for missing config (API key, model, voice), empty input, or a failed call."""


def sentences(text: str) -> list[str]:
    """Split text into sentences at ``.``/``!``/``?`` boundaries (paragraph-aware)."""
    cleaned = text.strip()
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [part.strip() for part in parts if part.strip()]


def _hard_split(sentence: str, max_chars: int) -> list[str]:
    """Break a single over-long sentence on word boundaries under ``max_chars``."""
    pieces: list[str] = []
    buffer = ""
    for word in sentence.split():
        if not buffer:
            buffer = word
        elif len(buffer) + 1 + len(word) <= max_chars:
            buffer = f"{buffer} {word}"
        else:
            pieces.append(buffer)
            buffer = word
    if buffer:
        pieces.append(buffer)
    return pieces


def chunk_text(text: str, *, max_chars: int) -> list[str]:
    """Pack whole sentences into chunks under ``max_chars`` without splitting them.

    A sentence longer than ``max_chars`` is broken on word boundaries as a last
    resort. Returns the ordered chunks ready for synthesis.
    """
    chunks: list[str] = []
    buffer = ""
    for sentence in sentences(text):
        if len(sentence) > max_chars:
            if buffer:
                chunks.append(buffer)
                buffer = ""
            chunks.extend(_hard_split(sentence, max_chars))
        elif not buffer:
            buffer = sentence
        elif len(buffer) + 1 + len(sentence) <= max_chars:
            buffer = f"{buffer} {sentence}"
        else:
            chunks.append(buffer)
            buffer = sentence
    if buffer:
        chunks.append(buffer)
    return chunks


def resolve_backend(settings: Settings) -> TtsBackend:
    """Build the default TTS backend (OpenRouter). Requires an API key."""
    if not settings.openrouter_api_key:
        raise TtsError(
            "K2A_OPENROUTER_API_KEY is not set — the tts stage needs it to synthesize audio."
        )
    return OpenRouterTtsBackend(
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        pcm_rate=settings.tts_pcm_rate,
    )


def run(ctx: PipelineContext) -> None:
    settings = ctx.settings
    if not settings.tts_model or not settings.tts_voice:
        raise TtsError(
            "tts_model and tts_voice must be set (K2A_TTS_MODEL / K2A_TTS_VOICE). "
            "Pick a speech model (Models API: output_modalities=speech) and a voice."
        )

    text = ctx.workspace.clean_text.read_text(encoding="utf-8")
    chunks = chunk_text(text, max_chars=settings.tts_max_chars)
    if not chunks:
        raise TtsError("clean.txt is empty — run the clean stage first.")

    total_chunks = len(chunks)
    if settings.tts_max_chunks is not None and settings.tts_max_chunks < total_chunks:
        chunks = chunks[: settings.tts_max_chunks]
        ctx.log.warning("tts.chunk_limit", synthesizing=len(chunks), of=total_chunks)

    backend = ctx.tts_backend or resolve_backend(settings)
    instructions = settings.tts_instructions or NARRATION_INSTRUCTIONS
    ctx.workspace.audio_dir.mkdir(parents=True, exist_ok=True)

    for index, chunk in enumerate(chunks, start=1):
        audio = backend.synthesize(
            chunk,
            model=settings.tts_model,
            voice=settings.tts_voice,
            instructions=instructions,
            response_format=settings.tts_format,
            speed=settings.tts_speed,
        )
        out_path = ctx.workspace.audio_chunk(index, settings.tts_format)
        out_path.write_bytes(audio)
        ctx.log.info("tts.chunk", chunk=index, chars=len(chunk), bytes=len(audio))

    ctx.log.info(
        "tts.done",
        chunks=len(chunks),
        model=settings.tts_model,
        voice=settings.tts_voice,
        backend=backend.name,
    )


def _pcm_to_wav(pcm: bytes, *, rate: int) -> bytes:
    """Wrap raw 16-bit mono PCM in a WAV container so it's a valid, playable file."""
    import io
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)  # 16-bit
        writer.setframerate(rate)
        writer.writeframes(pcm)
    return buffer.getvalue()


class OpenRouterTtsBackend:
    """Synthesizes speech via an OpenAI-compatible ``/audio/speech`` endpoint."""

    name = "openrouter"

    def __init__(
        self, *, api_key: str, base_url: str, pcm_rate: int = 24000, timeout: float = 120.0
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.pcm_rate = pcm_rate
        self.timeout = timeout

    def synthesize(
        self,
        text: str,
        *,
        model: str,
        voice: str,
        instructions: str | None = None,
        response_format: str = "wav",
        speed: float = 1.0,
    ) -> bytes:
        import httpx

        # For "wav" we request pcm and wrap it ourselves — some models (Gemini TTS)
        # only emit pcm. Other containers pass straight through to the endpoint.
        wants_wav = response_format == "wav"
        payload: dict[str, object] = {
            "model": model,
            "input": text,
            "voice": voice,
            "response_format": "pcm" if wants_wav else response_format,
        }
        if speed != 1.0:
            payload["speed"] = speed
        if instructions:
            # OpenRouter passes speaking-style instructions to OpenAI TTS models via
            # provider options, not a top-level field. Non-OpenAI models ignore it.
            payload["provider"] = {"options": {"openai": {"instructions": instructions}}}

        response = httpx.post(
            f"{self.base_url}/audio/speech",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload,
            timeout=self.timeout,
        )
        if response.status_code != 200:
            raise TtsError(
                f"TTS request failed ({response.status_code}) at {self.base_url}/audio/speech: "
                f"{response.text[:300]}"
            )
        return _pcm_to_wav(response.content, rate=self.pcm_rate) if wants_wav else response.content
