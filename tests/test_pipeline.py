"""Test della pipeline completa, su cartelle temporanee."""

import json
import logging
from pathlib import Path

import pytest

from document_pipeline.classifier import RulesClassifier
from document_pipeline.models import ClassificationResult, Confidence
from document_pipeline.pipeline import process_inbox
from document_pipeline.registry import Registry


def write(folder: Path, name: str, content: bytes) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(content)


@pytest.fixture
def rules(config):
    return RulesClassifier(config)


def test_documenti_archiviati_per_categoria(tmp_path, rules):
    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    write(inbox, "fattura.txt", b"FATTURA N. 1 - Totale 10 EUR")
    write(inbox, "appunti.txt", b"lista della spesa")

    summary = process_inbox(inbox, archive, Registry(tmp_path / "registro.json"), rules)

    assert summary == {
        "elaborati": 1, "da_controllare": 1, "da_completare": 0,
        "duplicati": 0, "errori": 0, "in_attesa": 0,
    }
    assert (archive / "fatture" / "fattura.txt").exists()
    assert (archive / "da_controllare" / "appunti.txt").exists()
    assert list(inbox.iterdir()) == []


def test_duplicato_riconosciuto_dal_contenuto(tmp_path, rules):
    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    registry = Registry(tmp_path / "registro.json")

    write(inbox, "fattura.txt", b"FATTURA N. 1 - Totale 10 EUR")
    process_inbox(inbox, archive, registry, rules)

    write(inbox, "copia.txt", b"FATTURA N. 1 - Totale 10 EUR")
    summary = process_inbox(inbox, archive, registry, rules)

    assert summary["duplicati"] == 1
    assert (archive / "duplicati" / "copia.txt").exists()


def test_file_illeggibile_non_blocca_la_pipeline(tmp_path, rules):
    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    write(inbox, "rotto.txt", b"\xff\xfe\x00\x81")
    write(inbox, "fattura.txt", b"FATTURA N. 1 - Totale 10 EUR")

    summary = process_inbox(inbox, archive, Registry(tmp_path / "registro.json"), rules)

    assert summary["errori"] == 1
    assert summary["elaborati"] == 1
    assert (archive / "errori" / "rotto.txt").exists()


def test_classificatore_alternativo_e_controllo_incrociato(tmp_path, rules, caplog):
    def sempre_cv(text: str) -> ClassificationResult:
        return ClassificationResult(category="cv", confidence=Confidence.ALTA, reason="finto")

    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    write(inbox, "fattura.txt", b"FATTURA N. 1 - Totale 10 EUR")

    with caplog.at_level(logging.INFO):
        process_inbox(
            inbox, archive, Registry(tmp_path / "registro.json"),
            classifier=sempre_cv, cross_checker=rules,
        )

    assert (archive / "cv" / "fattura.txt").exists()
    assert "le regole direbbero fatture" in caplog.text


def test_dati_estratti_salvati_nel_registro(tmp_path):
    def fattura_con_dati(text: str) -> ClassificationResult:
        return ClassificationResult(
            category="fatture", confidence=Confidence.ALTA, reason="finto",
            extracted={"numero": "45", "totale": 366.0},
        )

    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    write(inbox, "fattura.txt", b"FATTURA N. 45")
    process_inbox(inbox, archive, Registry(tmp_path / "registro.json"), fattura_con_dati)

    ricaricato = Registry(tmp_path / "registro.json")
    entry = next(iter(ricaricato.entries.values()))
    assert entry.extracted == {"numero": "45", "totale": 366.0}


def test_documento_incompleto_archiviato_e_contato(tmp_path):
    def fattura_senza_numero(text: str) -> ClassificationResult:
        return ClassificationResult(
            category="fatture", confidence=Confidence.ALTA, reason="finto",
            extracted={"numero": None, "totale": 10.0}, missing=["numero"],
        )

    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    write(inbox, "fattura.txt", b"FATTURA")

    summary = process_inbox(
        inbox, archive, Registry(tmp_path / "registro.json"), fattura_senza_numero
    )

    assert summary["elaborati"] == 1
    assert summary["da_completare"] == 1
    assert (archive / "fatture" / "fattura.txt").exists()


def test_documento_quasi_vuoto_va_in_revisione(tmp_path, caplog):
    def fattura_vuota(text: str) -> ClassificationResult:
        return ClassificationResult(
            category="fatture", confidence=Confidence.ALTA, reason="finto",
            missing=["numero", "totale"], too_many_missing=True,
        )

    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    write(inbox, "fattura.txt", b"FATTURA")

    with caplog.at_level(logging.WARNING):
        summary = process_inbox(
            inbox, archive, Registry(tmp_path / "registro.json"), fattura_vuota
        )

    assert summary["da_controllare"] == 1
    assert (archive / "da_controllare" / "fattura.txt").exists()
    assert "mancano troppi dati obbligatori" in caplog.text


def test_json_accanto_a_ogni_documento(tmp_path, rules):
    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    write(inbox, "fattura.txt", b"FATTURA N. 1 - Totale 10 EUR")
    write(inbox, "appunti.txt", b"lista della spesa")

    process_inbox(inbox, archive, Registry(tmp_path / "registro.json"), rules)

    data = json.loads((archive / "fatture" / "fattura.json").read_text(encoding="utf-8"))
    assert data["category"] == "fatture"
    assert data["folder"] == "fatture"
    assert (archive / "da_controllare" / "appunti.json").exists()


def test_documenti_diversi_con_lo_stesso_nome_non_si_sovrascrivono(tmp_path, rules):
    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    registry = Registry(tmp_path / "registro.json")

    write(inbox, "fattura.txt", b"FATTURA N. 1 - Totale 10 EUR - IVA")
    process_inbox(inbox, archive, registry, rules)
    write(inbox, "fattura.txt", b"FATTURA N. 2 - Totale 99 EUR - IVA")
    process_inbox(inbox, archive, registry, rules)

    first = (archive / "fatture" / "fattura.txt").read_text(encoding="utf-8")
    second = (archive / "fatture" / "fattura_2.txt").read_text(encoding="utf-8")
    assert "N. 1" in first
    assert "N. 2" in second
    data = json.loads((archive / "fatture" / "fattura_2.json").read_text(encoding="utf-8"))
    assert data["file"] == "fattura_2.txt"
