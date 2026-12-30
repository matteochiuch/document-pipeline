"""Test dei dati della pagina, del registro delle spese e dell'esecuzione condivisa."""

from datetime import datetime

import pytest

from document_pipeline.ai_classifier import TokenUsage
from document_pipeline.costs import load_spending, record_spending
from document_pipeline.dashboard import (
    ARCHIVED, INCOMPLETE, REVIEW, archive_rows, save_uploads, spending_summary, status,
    status_counts,
)
from document_pipeline.main import run
from document_pipeline.models import Confidence, RegistryEntry
from document_pipeline.registry import Registry

FATTURA = "FATTURA N. 45/2026\nImponibile 300,00 - IVA 66,00\nTotale: 366,00 EUR"


def entry(file: str, folder: str, day: int, **extra) -> RegistryEntry:
    return RegistryEntry(
        file=file, folder=folder, category=extra.pop("category", folder),
        confidence=Confidence.ALTA, reason="prova",
        processed_at=datetime(2026, 12, day, 10, 0), **extra,
    )


@pytest.fixture
def registry(tmp_path):
    registry = Registry(tmp_path / "registro.json")
    registry.add("a", entry("fattura.txt", "fatture", 1, extracted={"numero": "45", "totale": 366.0}))
    registry.add("b", entry("fattura_2.txt", "fatture", 2, missing=["totale"]))
    registry.add("c", entry("cv.txt", "cv", 3, extracted={"competenze": ["Python", "SQL"]}))
    registry.add("d", entry("strano.txt", "da_controllare", 4, category="contratti"))
    return registry


# --- L'archivio --------------------------------------------------------------------

def test_lo_stato_di_un_documento(registry):
    assert status(registry.entries["a"]) == ARCHIVED
    assert status(registry.entries["b"]) == INCOMPLETE
    assert status(registry.entries["d"]) == REVIEW
    assert status_counts(registry) == {ARCHIVED: 2, INCOMPLETE: 1, REVIEW: 1}


def test_tutte_le_righe_dalla_piu_recente(registry, config):
    rows = archive_rows(registry, config)
    assert [r["File"] for r in rows] == ["strano.txt", "cv.txt", "fattura_2.txt", "fattura.txt"]
    assert "numero" not in rows[0]  # senza categoria, solo le colonne comuni


def test_una_categoria_ha_le_colonne_dei_suoi_campi(registry, config):
    rows = archive_rows(registry, config, "fatture")
    assert [r["File"] for r in rows] == ["fattura_2.txt", "fattura.txt"]
    assert rows[1]["numero"] == "45" and rows[1]["totale"] == 366.0
    assert rows[0]["Mancano"] == "totale"
    cv = archive_rows(registry, config, "cv")
    assert cv[0]["competenze"] == "Python; SQL"


def test_filtro_per_stato_e_cartella_da_controllare(registry, config):
    rows = archive_rows(registry, config, statuses=(INCOMPLETE, REVIEW))
    assert {r["File"] for r in rows} == {"fattura_2.txt", "strano.txt"}
    review = archive_rows(registry, config, "da_controllare")
    assert [(r["File"], r["Categoria"]) for r in review] == [("strano.txt", "contratti")]


# --- I file caricati ------------------------------------------------------------

def test_i_file_caricati_non_sovrascrivono_e_non_escono_dalla_inbox(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "fattura.txt").write_text("vecchia", encoding="utf-8")

    saved = save_uploads([("fattura.txt", b"nuova"), ("../registro.json", b"{}")], inbox)

    assert [p.name for p in saved] == ["fattura_2.txt", "registro.json"]
    assert all(p.parent == inbox for p in saved)
    assert (inbox / "fattura.txt").read_text(encoding="utf-8") == "vecchia"
    assert not (tmp_path / "registro.json").exists()


# --- Le spese ----------------------------------------------------------------------

def test_registro_delle_spese(tmp_path):
    path = tmp_path / "costi.jsonl"
    usage = TokenUsage(calls=2, input=1000, cache_write=2000, cache_read=2000, output=600)

    assert record_spending(path, TokenUsage(), "claude-haiku-5-5") == 0.0
    assert not path.exists()  # niente chiamate, niente riga

    cost = record_spending(path, usage, "claude-haiku-5-5")
    batch_cost = record_spending(path, usage, "claude-haiku-5-5", batch=True)
    record_spending(path, usage, "modello-sconosciuto")

    records = load_spending(path)
    assert [r["lotti"] for r in records] == [False, True, False]
    assert records[0]["costo"] == pytest.approx(cost) and batch_cost < cost
    assert records[2]["costo"] is None

    totals = spending_summary(records)
    assert totals["costo"] == pytest.approx(cost + batch_cost)
    assert totals["documenti"] == 4
    assert totals["per_documento"] == pytest.approx((cost + batch_cost) / 4)
    assert totals["senza_prezzo"] == 1
    assert len(totals["mesi"]) == 1 and totals["mesi"][0]["documenti"] == 4


def test_spese_vuote():
    totals = spending_summary([])
    assert totals["costo"] == 0 and totals["per_documento"] is None and totals["mesi"] == []


# --- L'esecuzione condivisa da riga di comando e pagina ---------------------------

def test_esecuzione_con_le_regole(tmp_path, config):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")

    result = run(tmp_path, inbox, config, "regole")

    assert result.summary["elaborati"] == 1
    assert result.usage is None and result.cost is None
    assert (tmp_path / "archive" / "fatture" / "fattura.txt").exists()
    assert (tmp_path / "archive" / "riepilogo.xlsx").exists()
    assert not (tmp_path / "costi.jsonl").exists()  # le regole non costano


def test_modo_sconosciuto(tmp_path, config):
    with pytest.raises(ValueError):
        run(tmp_path, tmp_path / "inbox", config, "veloce")
