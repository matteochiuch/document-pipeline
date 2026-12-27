"""Test della lettura di PDF e immagini."""

import base64
import io
import logging
from types import SimpleNamespace

import pytest
from fpdf import FPDF
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter

from document_pipeline import reader
from document_pipeline.ai_classifier import AIClassifier, message_content
from document_pipeline.classifier import RulesClassifier
from document_pipeline.evaluate import evaluate
from document_pipeline.pipeline import ERRORS_FOLDER, free_name, process_inbox
from document_pipeline.reader import Document, ReadError, page_ranges, read_document
from document_pipeline.registry import Registry

FATTURA = "Fattura n. 45 del 03/11/2026\nFornitore: Ufficio Facile S.r.l.\nTotale: 366,00 EUR"


def text_pdf(path, pages: list[str]) -> None:
    """Un PDF con testo, una stringa per pagina."""
    pdf = FPDF()
    pdf.set_font("Helvetica", size=11)
    for text in pages:
        pdf.add_page()
        pdf.multi_cell(0, 6, text)
    pdf.output(str(path))


def scanned_pdf(path, pages: list[bool]) -> None:
    """Un PDF fatto solo di immagini, come una scansione.

    Ogni elemento di pages dice se la pagina è scritta (True) o bianca (False).
    """
    images = []
    for written in pages:
        image = Image.new("L", (600, 850), 240)
        if written:
            draw = ImageDraw.Draw(image)
            for y in range(60, 800, 30):
                draw.text((50, y), "Riga scritta della pagina scansionata", fill=20)
        images.append(image)
    images[0].save(path, "PDF", save_all=True, append_images=images[1:])


# --- Testi e PDF con testo ------------------------------------------------------

def test_file_di_testo(tmp_path):
    path = tmp_path / "fattura.txt"
    path.write_text(FATTURA, encoding="utf-8")
    document = read_document(path)
    assert (document.kind, document.text) == ("testo", FATTURA)


def test_testo_non_utf8(tmp_path):
    path = tmp_path / "vecchio.txt"
    path.write_bytes("caffè".encode("latin-1"))
    with pytest.raises(ReadError, match="UTF-8"):
        read_document(path)


def test_pdf_con_testo(tmp_path):
    path = tmp_path / "fattura.pdf"
    text_pdf(path, [FATTURA])
    document = read_document(path)
    assert document.kind == "pdf"
    assert "Ufficio Facile S.r.l." in document.text
    assert document.data == b""  # il testo basta: niente file per il modello


def test_pdf_lungo_salta_le_pagine_vuote(tmp_path, caplog):
    # Come una documentazione tecnica: copertina senza testo, pagina bianca,
    # pagina quasi vuota, poi il contenuto.
    path = tmp_path / "manuale.pdf"
    content = "Capitolo 1. Installazione dell'impianto e collegamenti elettrici. " * 3
    text_pdf(path, ["", "", "Rev. 2", content, content])
    with caplog.at_level(logging.INFO):
        document = read_document(path)
    assert document.kind == "pdf"
    assert document.page_numbers == [4, 5]
    assert "[pagina 4]" in document.text and "Rev. 2" not in document.text
    assert "pagine 4-5 su 5" in caplog.text


def test_pdf_lungo_si_ferma_al_limite_di_caratteri(tmp_path, monkeypatch):
    monkeypatch.setattr(reader, "MAX_TEXT_CHARS", 500)
    path = tmp_path / "contratto.pdf"
    text_pdf(path, [f"Pagina {n}: " + "testo del contratto " * 10 for n in range(1, 9)])
    document = read_document(path)
    assert (document.page_numbers, document.total_pages) == ([1, 2, 3], 8)
    assert document.partial


def test_numeri_di_pagina_in_forma_breve():
    assert page_ranges([1, 4, 5, 6, 9]) == "1, 4-6, 9"
    assert page_ranges([3]) == "3"


# --- Scansioni e immagini -----------------------------------------------------

def test_pdf_scansionato(tmp_path):
    path = tmp_path / "scansione.pdf"
    scanned_pdf(path, [True])
    document = read_document(path)
    assert (document.kind, document.media_type) == ("scansione", "application/pdf")
    assert document.text == "" and document.data == path.read_bytes()
    assert not document.partial


def test_scansione_senza_pagine_bianche(tmp_path):
    path = tmp_path / "scansione.pdf"
    scanned_pdf(path, [False, True, False, True, True])
    document = read_document(path)
    assert document.page_numbers == [2, 4, 5]
    assert len(PdfReader(io.BytesIO(document.data)).pages) == 3


def test_scansione_lunga_ridotta(tmp_path):
    path = tmp_path / "scansione.pdf"
    scanned_pdf(path, [True] * 7)
    document = read_document(path, max_pages=5)
    assert (document.page_numbers, document.total_pages) == ([1, 2, 3, 4, 5], 7)
    assert len(PdfReader(io.BytesIO(document.data)).pages) == 5


def test_scansione_tutta_bianca(tmp_path):
    path = tmp_path / "bianca.pdf"
    scanned_pdf(path, [False, False])
    assert read_document(path).page_numbers == [1]  # deciderà il modello


@pytest.mark.parametrize("name, media_type", [
    ("foto.jpg", "image/jpeg"), ("foto.JPEG", "image/jpeg"), ("scansione.png", "image/png"),
])
def test_immagini(tmp_path, name, media_type):
    path = tmp_path / name
    Image.new("RGB", (50, 50), "white").save(path, "PNG" if name.endswith("png") else "JPEG")
    document = read_document(path)
    assert (document.kind, document.media_type) == ("immagine", media_type)


def test_immagine_troppo_grande(tmp_path, monkeypatch):
    monkeypatch.setattr(reader, "MAX_IMAGE_BYTES", 100)
    path = tmp_path / "foto.png"
    Image.new("RGB", (200, 200), "white").save(path, "PNG", compress_level=0)
    with pytest.raises(ReadError, match="troppo grande"):
        read_document(path)


# --- File che non si possono leggere ------------------------------------------

def test_pdf_protetto(tmp_path):
    source = tmp_path / "chiaro.pdf"
    text_pdf(source, [FATTURA])
    writer = PdfWriter(clone_from=source)
    writer.encrypt("segreta")
    path = tmp_path / "protetto.pdf"
    with path.open("wb") as file:
        writer.write(file)
    with pytest.raises(ReadError, match="password"):
        read_document(path)


def test_pdf_rovinato(tmp_path):
    path = tmp_path / "rovinato.pdf"
    path.write_bytes(b"questo non e' un PDF")
    with pytest.raises(ReadError, match="PDF non leggibile"):
        read_document(path)


def test_formato_non_supportato(tmp_path):
    path = tmp_path / "lettera.docx"
    path.write_bytes(b"...")
    with pytest.raises(ReadError, match="formato non supportato"):
        read_document(path)


# --- Cosa riceve il modello ------------------------------------------------------

def test_al_modello_il_testo_quando_c_e():
    assert message_content(Document(kind="pdf", text=FATTURA)) == FATTURA


def test_al_modello_diciamo_quali_pagine_vede():
    document = Document(kind="pdf", text=FATTURA, page_numbers=[1, 4, 5, 6], total_pages=127)
    content = message_content(document)
    assert content.startswith("Documento di 127 pagine: ti mostro solo le pagine 1, 4-6.")
    scan = Document(
        kind="scansione", data=b"%PDF", media_type="application/pdf",
        page_numbers=[2, 3], total_pages=40,
    )
    assert "pagine 2-3" in message_content(scan)[1]["text"]


def test_al_modello_la_scansione_come_allegato():
    data = b"%PDF-1.4 finto"
    content = message_content(Document(kind="scansione", data=data, media_type="application/pdf"))
    assert content[0]["type"] == "document"
    assert base64.b64decode(content[0]["source"]["data"]) == data
    assert content[1]["type"] == "text"


def test_al_modello_l_immagine_come_allegato():
    content = message_content(Document(kind="immagine", data=b"\x89PNG", media_type="image/png"))
    assert content[0]["type"] == "image"
    assert content[0]["source"]["media_type"] == "image/png"


def test_il_classificatore_ai_invia_l_allegato(config):
    sent = {}
    answer = {
        "confidence": "alta", "reason": "fattura", "calculated_fields": [],
        "numero": "45", "data": None, "totale": 366.0,
    }
    response = SimpleNamespace(
        content=[SimpleNamespace(type="tool_use", name="fatture", input=answer)], usage=None,
    )

    def create(**kwargs):
        sent.update(kwargs)
        return response

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    document = Document(kind="immagine", data=b"\x89PNG", media_type="image/png")

    result = AIClassifier(config, client=client, model="m")(document)

    assert result.category == "fatture"
    assert sent["messages"][0]["content"][0]["type"] == "image"


def test_le_regole_non_leggono_le_scansioni(config):
    result = RulesClassifier(config)(Document(kind="immagine", data=b"..."))
    assert result.category == "altro"


# --- Pipeline e valutazione -------------------------------------------------------

def test_pipeline_con_pdf_immagini_e_formati_sbagliati(tmp_path, config):
    inbox, archive = tmp_path / "inbox", tmp_path / "archivio"
    inbox.mkdir()
    text_pdf(inbox / "fattura.pdf", [FATTURA])
    Image.new("RGB", (50, 50), "white").save(inbox / "foto.jpg", "JPEG")
    (inbox / "lettera.docx").write_bytes(b"...")
    seen = []

    def classifier(document):
        seen.append(document.kind)
        return RulesClassifier(config)(document)

    summary = process_inbox(inbox, archive, Registry(tmp_path / "r.json"), classifier)

    assert sorted(seen) == ["immagine", "pdf"]
    assert summary["errori"] == 1
    assert (archive / ERRORS_FOLDER / "lettera.docx").exists()
    assert list(inbox.iterdir()) == []


def test_stesso_nome_con_estensioni_diverse(tmp_path):
    (tmp_path / "fattura.txt").write_text("...", encoding="utf-8")
    (tmp_path / "fattura.json").write_text("{}", encoding="utf-8")
    # fattura.pdf avrebbe lo stesso file JSON di fattura.txt
    assert free_name(tmp_path, "fattura.pdf").name == "fattura_2.pdf"


def test_la_valutazione_legge_i_pdf(tmp_path, config):
    folder = tmp_path / "fatture"
    folder.mkdir()
    text_pdf(folder / "fattura_pdf.pdf", [FATTURA])
    (folder / "fattura_pdf.atteso.json").write_text('{"numero": "45"}', encoding="utf-8")

    report = evaluate(tmp_path, RulesClassifier(config), config.names)

    assert report.total == 1


def test_pdf_spostato_a_mano_ritrovato(tmp_path, config):
    from datetime import datetime

    from document_pipeline.corrections import apply_corrections
    from document_pipeline.models import Confidence, RegistryEntry
    from document_pipeline.pipeline import file_hash

    archive = tmp_path / "archivio"
    (archive / "contratti").mkdir(parents=True)
    moved = archive / "contratti" / "documento.pdf"
    text_pdf(moved, [FATTURA])
    registry = Registry(tmp_path / "registro.json")
    registry.add(file_hash(moved), RegistryEntry(
        file="documento.pdf", folder="fatture", category="fatture",
        confidence=Confidence.ALTA, reason="test",
        processed_at=datetime(2026, 12, 27, 10, 0),
    ))

    count = apply_corrections(archive, registry, config, tmp_path / "correzioni.jsonl")

    assert count == 1
    assert registry.entries[file_hash(moved)].folder == "contratti"
