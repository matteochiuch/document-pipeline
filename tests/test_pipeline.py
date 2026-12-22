"""Test della pipeline completa, su cartelle temporanee."""

import logging
from pathlib import Path

from document_pipeline.models import Category, ClassificationResult, Confidence
from document_pipeline.pipeline import process_inbox
from document_pipeline.registry import Registry


def write(folder: Path, name: str, content: bytes) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(content)


def test_documenti_archiviati_per_categoria(tmp_path):
    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    write(inbox, "fattura.txt", b"FATTURA N. 1 - Totale 10 EUR")
    write(inbox, "appunti.txt", b"lista della spesa")

    summary = process_inbox(inbox, archive, Registry(tmp_path / "registro.json"))

    assert summary == {"elaborati": 1, "da_controllare": 1, "duplicati": 0, "errori": 0}
    assert (archive / "fatture" / "fattura.txt").exists()
    assert (archive / "da_controllare" / "appunti.txt").exists()
    assert list(inbox.iterdir()) == []


def test_duplicato_riconosciuto_dal_contenuto(tmp_path):
    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    registry = Registry(tmp_path / "registro.json")

    write(inbox, "fattura.txt", b"FATTURA N. 1 - Totale 10 EUR")
    process_inbox(inbox, archive, registry)

    write(inbox, "copia.txt", b"FATTURA N. 1 - Totale 10 EUR")
    summary = process_inbox(inbox, archive, registry)

    assert summary["duplicati"] == 1
    assert (archive / "duplicati" / "copia.txt").exists()


def test_file_illeggibile_non_blocca_la_pipeline(tmp_path):
    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    write(inbox, "rotto.txt", b"\xff\xfe\x00\x81")
    write(inbox, "fattura.txt", b"FATTURA N. 1 - Totale 10 EUR")

    summary = process_inbox(inbox, archive, Registry(tmp_path / "registro.json"))

    assert summary["errori"] == 1
    assert summary["elaborati"] == 1
    assert (archive / "errori" / "rotto.txt").exists()


def test_classificatore_alternativo_e_controllo_incrociato(tmp_path, caplog):
    def sempre_cv(text: str) -> ClassificationResult:
        return ClassificationResult(
            category=Category.CV, confidence=Confidence.ALTA, reason="finto"
        )

    inbox, archive = tmp_path / "inbox", tmp_path / "archive"
    write(inbox, "fattura.txt", b"FATTURA N. 1 - Totale 10 EUR")

    with caplog.at_level(logging.INFO):
        process_inbox(
            inbox, archive, Registry(tmp_path / "registro.json"), classifier=sempre_cv
        )

    assert (archive / "cv" / "fattura.txt").exists()
    assert "le regole direbbero fatture" in caplog.text
