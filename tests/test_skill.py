"""Test della modalità skill e dell'analisi delle correzioni (senza API)."""

import json
import sys

import pytest
from PIL import Image

from document_pipeline import main as main_module
from document_pipeline.corrections import analyze_corrections
from document_pipeline.registry import Registry
from document_pipeline.skill import archive_results, instructions, prepare

FATTURA = "FATTURA N. 45 del 03/11/2026\nTotale: 366,00 EUR"


@pytest.fixture
def folders(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    return tmp_path, inbox, Registry(tmp_path / "registro.json")


def write_result(job: dict, result: dict) -> None:
    with open(job["risultato"], "w", encoding="utf-8") as file:
        json.dump(result, file)


FATTURA_OK = {
    "categoria": "fatture", "confidenza": "alta", "motivazione": "è una fattura",
    "campi_calcolati": [], "dati": {"numero": "45", "data": "2026-11-03", "totale": 366.0},
}


# --- Le istruzioni ---------------------------------------------------------------

def test_le_istruzioni_vengono_dal_file_delle_categorie(config):
    text = instructions(config)
    assert "### fatture" in text and "### altro" in text
    assert "`totale` (numero con il punto per i decimali, senza valuta, obbligatorio)" in text
    assert '"campi_calcolati"' in text  # il formato della risposta


# --- Prepara ---------------------------------------------------------------------

def test_prepara_lascia_i_documenti_nella_inbox(folders, config):
    data_dir, inbox, registry = folders
    (inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    (inbox / "copia.txt").write_text(FATTURA, encoding="utf-8")
    Image.new("RGB", (50, 50), "white").save(inbox / "foto.jpg", "JPEG")
    (inbox / "lettera.docx").write_bytes(b"...")

    jobs, summary = prepare(inbox, data_dir, registry, config)

    assert len(jobs) == 2  # le due copie della fattura si leggono una volta
    assert summary["errori"] == 1
    assert sorted(p.name for p in inbox.iterdir()) == ["copia.txt", "fattura.txt", "foto.jpg"]
    kinds = {job["tipo"] for job in jobs}
    assert kinds == {"testo", "immagine"}
    for job in jobs:
        assert open(job["leggi"], "rb").read()  # la copia da leggere esiste
    saved = json.loads((data_dir / "skill" / "lavoro.json").read_text(encoding="utf-8"))
    assert saved == jobs
    assert (data_dir / "skill" / "istruzioni.md").exists()


# --- Archivia --------------------------------------------------------------------

def test_archivia_i_risultati_e_lascia_gli_altri(folders, config):
    data_dir, inbox, registry = folders
    (inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    (inbox / "altra.txt").write_text("FATTURA N. 46\nTotale: 10,00 EUR", encoding="utf-8")
    jobs, _ = prepare(inbox, data_dir, registry, config)
    job = next(j for j in jobs if j["file"] == "fattura.txt")
    write_result(job, FATTURA_OK)

    summary, report = archive_results(inbox, data_dir, registry, config)

    assert summary["elaborati"] == 1 and summary["in_attesa"] == 1
    assert (data_dir / "archive" / "fatture" / "fattura.txt").exists()
    assert [p.name for p in inbox.iterdir()] == ["altra.txt"]
    assert report.archived[0][0] == "fattura.txt"
    assert not (data_dir / "skill" / "risultati" / f"{job['id']}.json").exists()
    assert (data_dir / "archive" / "riepilogo.xlsx").exists()
    entry = next(iter(registry.entries.values()))
    assert entry.extracted["totale"] == 366.0


@pytest.mark.parametrize("result, reason", [
    ("{non è json", "risultato non valido"),
    ({**FATTURA_OK, "categoria": "ricette"}, "categoria sconosciuta"),
    ({**FATTURA_OK, "dati": {"numero": "45", "data": "ieri", "totale": 366.0}}, "dati estratti non validi"),
])
def test_risultato_sbagliato_va_in_revisione(folders, config, result, reason):
    data_dir, inbox, registry = folders
    (inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    jobs, _ = prepare(inbox, data_dir, registry, config)
    if isinstance(result, str):
        open(jobs[0]["risultato"], "w", encoding="utf-8").write(result)
    else:
        write_result(jobs[0], result)

    summary, report = archive_results(inbox, data_dir, registry, config)

    assert summary["da_controllare"] == 1
    assert reason in report.review[0][1].review_reason


def test_i_controlli_di_coerenza_valgono_anche_per_la_skill(folders, config):
    from document_pipeline.config import Config

    config = Config.model_validate({"categorie": [{
        "nome": "fatture", "descrizione": "fatture",
        "campi": [
            {"nome": "imponibile", "tipo": "importo"},
            {"nome": "iva", "tipo": "importo"},
            {"nome": "totale", "tipo": "importo"},
        ],
        "controlli": [{"tipo": "somma", "campi": ["imponibile", "iva"], "uguale_a": "totale"}],
    }]})
    data_dir, inbox, registry = folders
    (inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    jobs, _ = prepare(inbox, data_dir, registry, config)
    write_result(jobs[0], {**FATTURA_OK, "dati": {"imponibile": 300.0, "iva": 66.0, "totale": 400.0}})

    summary, report = archive_results(inbox, data_dir, registry, config)

    assert summary["da_controllare"] == 1
    assert "diverso da totale" in report.review[0][1].review_reason


# --- Analisi delle correzioni ------------------------------------------------------

def correction(file, categoria, campo, prima, dopo, data="2026-12-30T10:00:00"):
    return {"data": data, "file": file, "categoria": categoria, "campo": campo,
            "prima": prima, "dopo": dopo}


def test_analisi_separa_errori_ripetuti_e_casi_isolati(tmp_path, config):
    path = tmp_path / "correzioni.jsonl"
    lines = [
        correction("a.pdf", "fatture", "data", "2026-10-15", None),
        correction("b.pdf", "fatture", "data", "2026-09-01", None),
        correction("c.pdf", "fatture", "data", "2026-08-20", None),
        correction("c.pdf", "fatture", "data", "2026-08-20", None),  # stesso documento
        correction("d.txt", "cv", "competenze", ["Python"], ["Python", "SQL"]),
        correction("e.txt", "fatture", "categoria", "fatture", "contratti"),
    ]
    path.write_text("\n".join(json.dumps(line) for line in lines), encoding="utf-8")

    text = analyze_corrections(path, config, minimum=3)

    repeated, isolated = text.split("CASI ISOLATI")
    assert "fatture · data: 3 correzioni" in repeated  # c.pdf conta una volta
    assert "descrizione attuale del campo" in repeated
    assert "cv · competenze: 1" in isolated
    assert "categoria cambiata da fatture a contratti: 1" in isolated


def test_analisi_senza_correzioni(tmp_path, config):
    assert "Nessuna correzione" in analyze_corrections(tmp_path / "manca.jsonl", config)


# --- La cartella di arrivo dei documenti -------------------------------------------

def test_opzione_inbox(tmp_path, monkeypatch):
    synced = tmp_path / "OneDrive" / "Allegati"
    synced.mkdir(parents=True)
    (synced / "fattura.txt").write_text(FATTURA + "\nIVA 22%", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [
        "document-pipeline", "--data-dir", str(tmp_path / "dati"), "--inbox", str(synced),
    ])

    main_module.main()

    assert list(synced.iterdir()) == []
    assert (tmp_path / "dati" / "archive" / "fatture" / "fattura.txt").exists()
