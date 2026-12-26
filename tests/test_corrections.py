"""Test delle correzioni fatte dall'utente nell'Excel o spostando i documenti."""

import json
from datetime import date, datetime

import pytest
from openpyxl import load_workbook

from document_pipeline.config import Config
from document_pipeline.corrections import apply_corrections, parse_cell
from document_pipeline.models import Confidence, RegistryEntry
from document_pipeline.pipeline import REVIEW_FOLDER
from document_pipeline.registry import Registry
from document_pipeline.summary import (
    FIX_CATEGORY_COLUMN, ID_COLUMN, NOTE_COLUMN, SUMMARY_NAME, write_summary,
)

CONFIG = Config.model_validate({"categorie": [
    {
        "nome": "fatture",
        "descrizione": "fatture",
        "campi": [
            {"nome": "numero", "tipo": "testo", "obbligatorio": True},
            {"nome": "data", "tipo": "data"},
            {"nome": "totale", "tipo": "importo", "obbligatorio": True},
            {"nome": "righe", "tipo": "numero"},
            {"nome": "articoli", "tipo": "elenco"},
            {"nome": "pagata", "tipo": "si_no"},
        ],
    },
    {
        "nome": "preventivi",
        "descrizione": "preventivi",
        "campi": [{"nome": "totale", "tipo": "importo", "obbligatorio": True}],
    },
]})

DATA = {
    "numero": "312", "data": "2026-11-28", "totale": 414.8, "righe": 2.0,
    "articoli": ["penne", "carta"], "pagata": False,
}


@pytest.fixture
def archive(tmp_path):
    """Un archivio con una fattura e un documento da controllare, e il suo Excel."""
    archive = tmp_path / "archivio"
    for folder, name, text in [
        ("fatture", "fattura.txt", "Fattura nr. 312"),
        (REVIEW_FOLDER, "dubbio.txt", "Offerta o fattura?"),
    ]:
        (archive / folder).mkdir(parents=True)
        (archive / folder / name).write_text(text, encoding="utf-8")

    registry = Registry(tmp_path / "registro.json")
    registry.add("h-fattura", RegistryEntry(
        file="fattura.txt", folder="fatture", category="fatture",
        confidence=Confidence.ALTA, reason="test", extracted=dict(DATA),
        calculated=["totale"], processed_at=datetime(2026, 12, 26, 10, 0),
    ))
    registry.add("h-dubbio", RegistryEntry(
        file="dubbio.txt", folder=REVIEW_FOLDER, category="fatture",
        confidence=Confidence.MEDIA, reason="test", extracted=dict(DATA),
        failed_checks=["imponibile + iva diverso da totale"],
        processed_at=datetime(2026, 12, 26, 10, 0),
    ))
    registry.save()
    write_summary(registry, CONFIG, archive / SUMMARY_NAME)
    return archive


def edit_excel(archive, sheet_name: str, file_hash: str, changes: dict) -> None:
    """Modifica le celle di una riga dell'Excel, come farebbe l'utente."""
    path = archive / SUMMARY_NAME
    workbook = load_workbook(path)
    sheet = workbook[sheet_name]
    headers = [cell.value for cell in sheet[1]]
    for row in sheet.iter_rows(min_row=2):
        if row[headers.index(ID_COLUMN)].value == file_hash:
            for header, value in changes.items():
                row[headers.index(header)].value = value
    workbook.save(path)


def run(archive):
    """Applica le correzioni e restituisce il registro riletto dal file."""
    log = archive.parent / "correzioni.jsonl"
    count = apply_corrections(archive, Registry(archive.parent / "registro.json"), CONFIG, log)
    return count, Registry(archive.parent / "registro.json"), log


# --- Lettura delle celle ------------------------------------------------------

@pytest.mark.parametrize("value, tipo, atteso", [
    (None, "testo", None),
    ("  ", "importo", None),
    (datetime(2026, 12, 31), "data", "2026-12-31"),
    ("31/12/2026", "data", "2026-12-31"),
    ("1.234,50", "importo", 1234.5),
    ("€ 99,90", "importo", 99.9),
    (12, "numero", 12.0),
    ("penne; carta ;", "elenco", ["penne", "carta"]),
    ("Sì", "si_no", True),
    ("no", "si_no", False),
    (312, "testo", "312"),
])
def test_valori_delle_celle(value, tipo, atteso):
    assert parse_cell(value, tipo) == atteso


@pytest.mark.parametrize("value, tipo", [
    ("boh", "importo"), ("domani", "data"), ("forse", "si_no"),
])
def test_valori_non_validi(value, tipo):
    with pytest.raises(ValueError):
        parse_cell(value, tipo)


# --- Correzioni nell'Excel -----------------------------------------------------

def test_excel_non_modificato_nessuna_correzione(archive):
    count, registry, log = run(archive)

    assert count == 0
    assert registry.entries["h-fattura"].extracted == DATA
    assert not log.exists()


def test_valore_corretto_passa_nel_registro(archive):
    edit_excel(archive, "fatture", "h-fattura", {"totale": 420.0, "data": date(2026, 11, 29)})

    count, registry, log = run(archive)

    entry = registry.entries["h-fattura"]
    assert count == 2
    assert entry.extracted["totale"] == 420.0
    assert entry.extracted["data"] == "2026-11-29"
    assert entry.calculated == []  # ora il totale l'ha scritto una persona
    lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert {(l["campo"], l["prima"], l["dopo"]) for l in lines} == {
        ("totale", 414.8, 420.0), ("data", "2026-11-28", "2026-11-29"),
    }
    sidecar = json.loads((archive / "fatture" / "fattura.json").read_text(encoding="utf-8"))
    assert sidecar["extracted"]["totale"] == 420.0


def test_dato_mancante_completato(archive):
    edit_excel(archive, "fatture", "h-fattura", {"numero": None})
    _, registry, _ = run(archive)
    assert registry.entries["h-fattura"].missing == ["numero"]

    write_summary(registry, CONFIG, archive / SUMMARY_NAME)
    edit_excel(archive, "fatture", "h-fattura", {"numero": "312/B"})
    _, registry, _ = run(archive)
    assert registry.entries["h-fattura"].missing == []


def test_valore_non_valido_ignorato(archive, caplog):
    edit_excel(archive, "fatture", "h-fattura", {"totale": "boh"})

    count, registry, _ = run(archive)

    assert count == 0
    assert registry.entries["h-fattura"].extracted["totale"] == 414.8
    assert "valore 'boh' ignorato" in caplog.text


def test_la_nota_resta(archive):
    edit_excel(archive, "fatture", "h-fattura", {NOTE_COLUMN: "chiesto duplicato"})

    count, registry, _ = run(archive)

    assert count == 0  # una nota non è una correzione dei dati
    assert registry.entries["h-fattura"].note == "chiesto duplicato"
    write_summary(registry, CONFIG, archive / SUMMARY_NAME)
    headers = [c.value for c in load_workbook(archive / SUMMARY_NAME)["fatture"][1]]
    row = load_workbook(archive / SUMMARY_NAME)["fatture"][2]
    assert row[headers.index(NOTE_COLUMN)].value == "chiesto duplicato"


# --- Revisione: la categoria corretta ----------------------------------------

def test_categoria_confermata_i_dati_restano(archive):
    edit_excel(archive, REVIEW_FOLDER, "h-dubbio", {FIX_CATEGORY_COLUMN: "fatture"})

    _, registry, _ = run(archive)

    entry = registry.entries["h-dubbio"]
    assert entry.folder == "fatture"
    assert entry.extracted == DATA
    assert entry.failed_checks == []
    assert (archive / "fatture" / "dubbio.txt").exists()
    assert not (archive / REVIEW_FOLDER / "dubbio.txt").exists()


def test_categoria_cambiata_dati_da_completare(archive):
    edit_excel(archive, REVIEW_FOLDER, "h-dubbio", {FIX_CATEGORY_COLUMN: "Preventivi"})

    count, registry, log = run(archive)

    entry = registry.entries["h-dubbio"]
    assert count == 1
    assert (entry.folder, entry.category) == ("preventivi", "preventivi")
    assert entry.extracted == {}
    assert entry.missing == ["totale"]
    assert (archive / "preventivi" / "dubbio.txt").exists()
    assert '"campo": "categoria"' in log.read_text(encoding="utf-8")


def test_categoria_sconosciuta_non_sposta(archive, caplog):
    edit_excel(archive, REVIEW_FOLDER, "h-dubbio", {FIX_CATEGORY_COLUMN: "ricette"})

    _, registry, _ = run(archive)

    assert registry.entries["h-dubbio"].folder == REVIEW_FOLDER
    assert "sconosciuta" in caplog.text


# --- Documenti spostati a mano ------------------------------------------------

def test_documento_spostato_a_mano(tmp_path):
    archive = tmp_path / "archivio"
    (archive / "preventivi").mkdir(parents=True)
    (archive / "fatture").mkdir()
    moved = archive / "preventivi" / "offerta.txt"
    moved.write_text("Offerta n. 5", encoding="utf-8")
    from document_pipeline.pipeline import file_hash

    registry = Registry(tmp_path / "registro.json")
    registry.add(file_hash(moved), RegistryEntry(
        file="offerta.txt", folder="fatture", category="fatture",
        confidence=Confidence.ALTA, reason="test", extracted=dict(DATA),
        processed_at=datetime(2026, 12, 26, 10, 0),
    ))
    registry.save()

    count, registry, _ = run(archive)

    entry = registry.entries[file_hash(moved)]
    assert count == 1
    assert (entry.folder, entry.category) == ("preventivi", "preventivi")
    assert entry.missing == ["totale"]
    assert (archive / "preventivi" / "offerta.json").exists()
