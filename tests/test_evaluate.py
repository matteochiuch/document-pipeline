"""Test della valutazione su un piccolo set di prova."""

from pathlib import Path

from document_pipeline.classifier import RulesClassifier
from document_pipeline.evaluate import evaluate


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
