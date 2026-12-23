"""Test del riepilogo Excel."""

from datetime import date, datetime

from openpyxl import load_workbook

from document_pipeline.models import Confidence, RegistryEntry
from document_pipeline.registry import Registry
from document_pipeline.summary import CALCULATED_FILL, write_summary


def entry(file: str, folder: str, **extra) -> RegistryEntry:
    return RegistryEntry(
        file=file, folder=folder, category=extra.pop("category", folder),
        confidence=extra.pop("confidence", Confidence.ALTA), reason="test",
        processed_at=datetime(2026, 12, 23, 15, 0), **extra,
    )


def test_un_foglio_per_categoria_anche_se_vuota(tmp_path, config):
    path = tmp_path / "riepilogo.xlsx"

    write_summary(Registry(tmp_path / "registro.json"), config, path)

    assert load_workbook(path).sheetnames == [
        "fatture", "cv", "contratti", "altro", "da_controllare",
    ]


def test_dati_nelle_colonne_giuste(tmp_path, config):
    registry = Registry(tmp_path / "registro.json")
    registry.add("a", entry(
        "fattura.txt", "fatture",
        extracted={"numero": "45", "data": "2026-11-03", "totale": 366.0},
        calculated=["totale"], missing=[],
    ))
    path = tmp_path / "riepilogo.xlsx"

    write_summary(registry, config, path)

    sheet = load_workbook(path)["fatture"]
    headers = [cell.value for cell in sheet[1]]
    row = {header: cell for header, cell in zip(headers, sheet[2])}
    assert row["numero"].value == "45"
    assert row["data"].value.date() == date(2026, 11, 3)  # una data vera, non testo
    assert row["totale"].value == 366.0
    assert row["totale"].fill.start_color.rgb == CALCULATED_FILL.start_color.rgb
    assert row["numero"].fill.start_color.rgb != CALCULATED_FILL.start_color.rgb
    assert row["Campi calcolati"].value == "totale"
    assert row["File"].hyperlink.target == "fatture/fattura.txt"


def test_documenti_da_controllare_nel_loro_foglio(tmp_path, config):
    registry = Registry(tmp_path / "registro.json")
    registry.add("a", entry(
        "dubbio.txt", "da_controllare", category="cv", confidence=Confidence.MEDIA,
    ))
    path = tmp_path / "riepilogo.xlsx"

    write_summary(registry, config, path)

    workbook = load_workbook(path)
    assert workbook["cv"].max_row == 1  # solo l'intestazione
    review = workbook["da_controllare"]
    assert review["A2"].value == "dubbio.txt"
    assert review["F2"].value == "cv"


def test_file_bloccato_non_ferma_il_programma(tmp_path, config, monkeypatch, caplog):
    def locked(*args, **kwargs):
        raise PermissionError("file aperto")

    monkeypatch.setattr("openpyxl.Workbook.save", locked)

    ok = write_summary(Registry(tmp_path / "r.json"), config, tmp_path / "riepilogo.xlsx")

    assert not ok
    assert "chiudilo e rilancia" in caplog.text


def test_categorie_tolte_dal_file_segnalate(tmp_path, config, caplog):
    registry = Registry(tmp_path / "registro.json")
    registry.add("a", entry("vecchio.txt", "preventivi"))

    write_summary(registry, config, tmp_path / "riepilogo.xlsx")

    assert "categorie non più configurate (preventivi)" in caplog.text
