from __future__ import annotations

from pathlib import Path

from kindle2audio.artifacts import Workspace
from kindle2audio.config import Settings
from kindle2audio.logging import get_logger
from kindle2audio.pipeline import PipelineContext
from kindle2audio.stages.clean import (
    Page,
    apply_ocr_fixes,
    clean_document,
    dedupe_page_overlap,
    flow_text,
    parse_pages,
    strip_running_headers,
)
from kindle2audio.stages.ocr import PAGE_MARKER


def _raw(*pages: tuple[int, list[str]]) -> str:
    blocks: list[str] = []
    for number, lines in pages:
        blocks.append(PAGE_MARKER.format(page=number))
        blocks.extend(lines)
    return "\n".join(blocks) + "\n"


# --- parse ---------------------------------------------------------------------


def test_parse_pages_splits_on_markers_and_drops_blanks() -> None:
    pages = parse_pages(_raw((1, ["hello", "", "world"]), (2, [])))
    assert [(p.number, p.lines) for p in pages] == [(1, ["hello", "world"]), (2, [])]


# --- dehyphenation + line joining ---------------------------------------------


def test_flow_text_undoes_end_of_line_hyphenation() -> None:
    out = flow_text(["poder inspe-", "cioná-las e avaliá-las."])
    assert out == "poder inspecioná-las e avaliá-las."


def test_flow_text_joins_wrapped_lines_into_one_sentence() -> None:
    out = flow_text(
        [
            "Um agente pode gerar um plano válido usando as ferramentas para realizar uma",
            "tarefa, mas isso pode ser ineficiente.",
        ]
    )
    assert out == (
        "Um agente pode gerar um plano válido usando as ferramentas para realizar uma "
        "tarefa, mas isso pode ser ineficiente."
    )


def test_flow_text_breaks_paragraphs_only_at_sentence_end() -> None:
    out = flow_text(["Primeira frase termina aqui.", "Segunda frase separada."])
    assert out == "Primeira frase termina aqui.\n\nSegunda frase separada."


def test_flow_text_strips_leading_bullets() -> None:
    assert flow_text(["• De quantas etapas o agente precisa?"]) == (
        "De quantas etapas o agente precisa?"
    )


def test_flow_text_hyphen_join_works_across_page_boundary() -> None:
    # last line of one page + first line of the next, once flattened
    assert flow_text(["seu contexto de arma-", "zenamento externo."]) == (
        "seu contexto de armazenamento externo."
    )


# --- running headers / page numbers -------------------------------------------


def test_strip_running_headers_removes_repeated_title_and_page_numbers() -> None:
    title = "ENGENHARIA DE IA (PORTUGUESE EDITION)"
    bodies = ["alfa", "beta", "gama", "delta", "épsilon"]
    pages = [Page(n, [title, f"parágrafo {bodies[n - 1]}.", str(n)]) for n in range(1, 6)]
    strip_running_headers(pages)
    for page in pages:
        assert page.lines == [f"parágrafo {bodies[page.number - 1]}."]


def test_strip_running_headers_removes_shouting_title_even_on_one_page() -> None:
    # A long ALL-CAPS running header appears on a single page — frequency misses it,
    # the shout heuristic catches it. Short all-caps ("CAPÍTULO 6") is kept.
    title = "ENGENHARIA DE IA: CONSTRUINDO APLICAÇÕES COM MODELOS DE FUNDAÇÃO"
    pages = [Page(1, ["CAPÍTULO 6", title, "corpo normal da página."])]
    strip_running_headers(pages)
    assert pages[0].lines == ["CAPÍTULO 6", "corpo normal da página."]


def test_strip_running_headers_keeps_unique_body_lines() -> None:
    pages = [Page(1, ["linha única um."]), Page(2, ["linha única dois."])]
    strip_running_headers(pages)
    assert [p.lines for p in pages] == [["linha única um."], ["linha única dois."]]


# --- page overlap --------------------------------------------------------------


def test_dedupe_page_overlap_drops_repeated_boundary_line() -> None:
    pages = [Page(1, ["a.", "shared line."]), Page(2, ["shared line.", "b."])]
    dedupe_page_overlap(pages)
    assert pages[1].lines == ["b."]


# --- ocr fixes -----------------------------------------------------------------


def test_apply_ocr_fixes_repairs_ia_artifact() -> None:
    assert apply_ocr_fixes("os agentes de lA são úteis") == "os agentes de IA são úteis"
    # only whole words are touched
    assert apply_ocr_fixes("palavra") == "palavra"


# --- end to end ----------------------------------------------------------------


def test_clean_document_combines_every_heuristic() -> None:
    # Exercises: page-number removal (42/43), cross-page dehyphenation
    # (arma-/zenamento), page-overlap dedup (the repeated line), sentence
    # paragraphing, and the lA→IA OCR fix — all in one pass.
    raw = _raw(
        (1, ["O sistema de lA usa arma-", "zenamento externo.", "42"]),
        (2, ["zenamento externo.", "Fim do capítulo.", "43"]),
    )
    out = clean_document(raw)
    assert out == "O sistema de IA usa armazenamento externo.\n\nFim do capítulo.\n"


def test_clean_document_filters_by_page_range() -> None:
    raw = _raw((1, ["Página um."]), (2, ["Página dois."]), (3, ["Página três."]))
    assert clean_document(raw, from_page=2, to_page=2) == "Página dois.\n"
    assert clean_document(raw, from_page=2) == "Página dois.\n\nPágina três.\n"


def test_run_writes_clean_text(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    ws.ensure()
    ws.raw_text.write_text(_raw((1, ["Uma frase só."])), encoding="utf-8")
    ctx = PipelineContext(workspace=ws, settings=Settings(), log=get_logger())

    from kindle2audio.stages.clean import run

    run(ctx)
    assert ws.clean_text.read_text(encoding="utf-8") == "Uma frase só.\n"
