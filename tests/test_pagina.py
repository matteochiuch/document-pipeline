"""Test della pagina, con lo strumento di prova di Streamlit (senza browser).

Streamlit è una dipendenza facoltativa: senza, questi test vengono saltati.
"""

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from document_pipeline.ai_classifier import TokenUsage  # noqa: E402
from document_pipeline.costs import record_spending  # noqa: E402
from document_pipeline.registry import Registry  # noqa: E402

CONFIG = Path(__file__).parent.parent / "categorie.yaml"
FATTURA = "FATTURA N. 45/2026\nImponibile 300,00 - IVA 22% 66,00\nTotale: 366,00 EUR"


def open_page(data_dir: Path, config: Path = CONFIG) -> AppTest:
    page = AppTest.from_string(
        "from document_pipeline.pagina import app\napp()", default_timeout=30,
    )
    page.run()
    page.sidebar.text_input[0].set_value(str(data_dir))
    page.sidebar.text_input[2].set_value(str(config))
    page.run()
    assert not page.exception
    return page


def texts(page: AppTest) -> str:
    return " ".join(e.value for e in [*page.markdown, *page.info, *page.warning, *page.error])


def test_pagina_con_archivio_vuoto(tmp_path):
    page = open_page(tmp_path)
    assert [tab.label for tab in page.tabs] == ["Elabora", "Archivio", "Costi", "Correzioni"]
    assert "0 documenti" in texts(page)
    assert "L'archivio è vuoto" in texts(page)
    assert "Ancora nessuna spesa" in texts(page)
    assert "Nessuna correzione registrata" in page.code[0].value


def test_file_delle_categorie_non_valido(tmp_path):
    broken = tmp_path / "categorie.yaml"
    broken.write_text("categorie: [", encoding="utf-8")
    page = open_page(tmp_path, broken)
    assert page.error and not page.tabs


def test_elabora_con_le_regole(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    page = open_page(tmp_path)
    assert "1 documenti" in texts(page)
    assert page.metric[0].value == "1"  # la stima: un documento

    elabora = next(b for b in page.button if b.label == "Elabora")
    elabora.click().run()

    assert not page.exception
    assert not list(inbox.iterdir())
    assert len(Registry(tmp_path / "registro.json").entries) == 1
    # Dopo l'elaborazione l'archivio mostra il documento.
    assert page.dataframe and len(page.dataframe[0].value) == 1


def test_il_modello_ai_senza_chiave_non_parte(tmp_path, monkeypatch):
    monkeypatch.setattr("document_pipeline.pagina.api_key_ready", lambda: False)
    (tmp_path / "inbox").mkdir()
    (tmp_path / "inbox" / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    page = open_page(tmp_path)
    page.radio[0].set_value(page.radio[0].options[1]).run()
    assert "serve la chiave API" in texts(page)
    assert not any(b.label == "Elabora" for b in page.button)


def test_costi(tmp_path):
    usage = TokenUsage(calls=4, input=4000, cache_write=2000, cache_read=6000, output=1300)
    record_spending(tmp_path / "costi.jsonl", usage, "claude-haiku-5-5")
    page = open_page(tmp_path)
    labels = {m.label: m.value for m in page.metric}
    assert labels["Documenti letti dal modello"] == "4"
    assert labels["Spesa totale"].startswith("$")
