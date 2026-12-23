"""Test della valutazione su un piccolo set di prova."""

import json
from pathlib import Path

from document_pipeline.classifier import RulesClassifier
from document_pipeline.evaluate import evaluate
from document_pipeline.extraction_check import INVENTED, MISSED
from document_pipeline.models import ClassificationResult, Confidence


def write(folder: Path, name: str, text: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")


def test_conta_giusti_ed_errori_silenziosi(tmp_path, config):
    write(tmp_path / "fatture", "giusta.txt", "Fattura n. 1, totale 10 EUR")
    write(tmp_path / "altro", "ingannevole.txt", "La durata e l'oggetto del progetto")

    report = evaluate(tmp_path, RulesClassifier(config), config.names)

    assert report.total == 2
    assert report.correct == 1
    assert report.accuracy == 0.5
    assert len(report.silent_errors) == 1
    assert "ingannevole.txt" in report.silent_errors[0]
    assert report.fields_checked == 0  # nessun file di valori attesi


def test_misura_anche_l_estrazione(tmp_path, config):
    def finto(text: str) -> ClassificationResult:
        return ClassificationResult(
            category="fatture", confidence=Confidence.ALTA, reason="finto",
            extracted={"numero": "45", "data": "2026-01-01", "totale": None},
        )

    write(tmp_path / "fatture", "f.txt", "Fattura n. 45")
    expected = {"numero": "45", "data": None, "totale": 366.0}
    write(tmp_path / "fatture", "f.atteso.json", json.dumps(expected))

    report = evaluate(tmp_path, finto, config.names)

    assert report.fields_checked == 3
    assert report.fields_correct == 1
    assert [e.field for e in report.errors_of(INVENTED)] == ["data"]
    assert [e.field for e in report.errors_of(MISSED)] == ["totale"]


def test_categoria_sbagliata_non_si_controllano_i_campi(tmp_path, config):
    def sempre_cv(text: str) -> ClassificationResult:
        return ClassificationResult(category="cv", confidence=Confidence.ALTA, reason="x")

    write(tmp_path / "fatture", "f.txt", "Fattura")
    write(tmp_path / "fatture", "f.atteso.json", json.dumps({"numero": "1"}))

    report = evaluate(tmp_path, sempre_cv, config.names)

    assert report.fields_checked == 0
    assert report.extraction_skipped == 1
