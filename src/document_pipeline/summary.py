"""Riepilogo in Excel dei documenti elaborati."""

import logging
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from document_pipeline.config import Config
from document_pipeline.models import RegistryEntry
from document_pipeline.pipeline import REVIEW_FOLDER
from document_pipeline.registry import Registry

logger = logging.getLogger(__name__)

# Colore delle celle con un valore calcolato dal modello invece che letto.
CALCULATED_FILL = PatternFill("solid", start_color="FFF2CC")
HEADER_FONT = Font(bold=True)

COMMON_COLUMNS = ["File", "Elaborato il", "Confidenza", "Motivazione", "Da completare"]

# Nome del file del riepilogo, nella cartella dell'archivio.
SUMMARY_NAME = "riepilogo.xlsx"

# Colonne che l'utente può modificare: il programma le rilegge al giro dopo.
NOTE_COLUMN = "Nota"
FIX_CATEGORY_COLUMN = "Categoria corretta"
# L'impronta del documento, in una colonna nascosta: serve a riconoscere
# ogni riga anche se l'utente riordina o filtra il foglio.
ID_COLUMN = "ID"


def excel_value(value, field_type: str):
    """Converte un dato estratto nel valore più comodo per Excel."""
    if value is None:
        return None
    if field_type == "data":
        return date.fromisoformat(value)  # una data vera, non un testo
    if field_type == "elenco":
        return "; ".join(value)
    if field_type == "si_no":
        return "sì" if value else "no"
    return value


def add_sheet(workbook: Workbook, title: str, headers: list[str]):
    """Aggiunge un foglio con la riga di intestazione."""
    sheet = workbook.create_sheet(title[:31])  # Excel accetta al massimo 31 caratteri
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = HEADER_FONT
    sheet.freeze_panes = "A2"  # l'intestazione resta visibile scorrendo
    return sheet


def add_common_cells(sheet, row: int, entry: RegistryEntry) -> None:
    """Scrive le colonne comuni a tutti i fogli, con il link al documento."""
    file_cell = sheet.cell(row=row, column=1, value=entry.file)
    # Il link è relativo: funziona finché Excel e archivio restano insieme.
    file_cell.hyperlink = f"{entry.folder}/{entry.file}"
    file_cell.style = "Hyperlink"
    sheet.cell(row=row, column=2, value=entry.processed_at).number_format = "DD/MM/YYYY HH:MM"
    sheet.cell(row=row, column=3, value=entry.confidence.value)
    sheet.cell(row=row, column=4, value=entry.reason)
    sheet.cell(row=row, column=5, value=", ".join(entry.missing) or None)


def add_final_cells(sheet, row: int, entry: RegistryEntry, file_hash: str) -> None:
    """Scrive le ultime due colonne di ogni foglio: la nota e l'ID."""
    columns = sheet.max_column
    sheet.cell(row=row, column=columns - 1, value=entry.note)
    sheet.cell(row=row, column=columns, value=file_hash)


def finish_sheet(sheet) -> None:
    """Aggiunge i filtri, allarga le colonne in base al contenuto e nasconde l'ID."""
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        width = max(len(str(cell.value or "")) for cell in column)
        sheet.column_dimensions[get_column_letter(column[0].column)].width = min(
            max(width + 2, 10), 60
        )
    sheet.column_dimensions[get_column_letter(sheet.max_column)].hidden = True


def build_summary(registry: Registry, config: Config) -> Workbook:
    """Costruisce il riepilogo: un foglio per categoria più quello da controllare.

    Ogni foglio ha le colonne comuni e una colonna per campo della categoria;
    le celle con valori calcolati dal modello sono colorate. In fondo ci sono
    la colonna Nota, libera per l'utente, e la colonna ID, nascosta. I fogli
    ci sono anche per le categorie senza documenti, così la struttura è
    sempre la stessa.
    """
    workbook = Workbook()
    workbook.remove(workbook.active)  # togliamo il foglio vuoto iniziale
    # Coppie (impronta, documento), ordinate per cartella e nome del file.
    entries = sorted(registry.entries.items(), key=lambda i: (i[1].folder, i[1].file))

    for category in config.categorie:
        fields = category.campi
        headers = (
            COMMON_COLUMNS + [field.nome for field in fields]
            + ["Campi calcolati", NOTE_COLUMN, ID_COLUMN]
        )
        sheet = add_sheet(workbook, category.nome, headers)
        first_field = len(COMMON_COLUMNS) + 1
        calculated_column = len(COMMON_COLUMNS) + len(fields) + 1

        rows = ((h, e) for h, e in entries if e.folder == category.nome)
        for row, (file_hash, entry) in enumerate(rows, start=2):  # riga 1: intestazione
            add_common_cells(sheet, row, entry)
            for offset, field in enumerate(fields):
                cell = sheet.cell(
                    row=row,
                    column=first_field + offset,
                    value=excel_value(entry.extracted.get(field.nome), field.tipo),
                )
                if field.tipo == "data" and cell.value is not None:
                    cell.number_format = "DD/MM/YYYY"
                if field.tipo == "importo" and cell.value is not None:
                    cell.number_format = "#,##0.00"
                if field.nome in entry.calculated:
                    cell.fill = CALCULATED_FILL
            sheet.cell(
                row=row, column=calculated_column, value=", ".join(entry.calculated) or None
            )
            add_final_cells(sheet, row, entry, file_hash)
        finish_sheet(sheet)

    # Documenti di categorie tolte dal file di configurazione: restano
    # nell'archivio, ma non hanno più un foglio. Lo segnaliamo.
    known = set(config.names) | {REVIEW_FOLDER}
    orphans = [e for _, e in entries if e.folder not in known]
    if orphans:
        folders = ", ".join(sorted({e.folder for e in orphans}))
        logger.warning(
            "%d documenti appartengono a categorie non più configurate (%s): "
            "restano nell'archivio ma non compaiono nel riepilogo.",
            len(orphans), folders,
        )

    review = add_sheet(
        workbook, REVIEW_FOLDER,
        COMMON_COLUMNS + [
            "Categoria proposta", "Controlli non superati", FIX_CATEGORY_COLUMN,
            NOTE_COLUMN, ID_COLUMN,
        ],
    )
    rows = ((h, e) for h, e in entries if e.folder == REVIEW_FOLDER)
    for row, (file_hash, entry) in enumerate(rows, start=2):
        add_common_cells(review, row, entry)
        review.cell(row=row, column=len(COMMON_COLUMNS) + 1, value=entry.category)
        review.cell(
            row=row, column=len(COMMON_COLUMNS) + 2,
            value="; ".join(entry.failed_checks) or None,
        )
        # La colonna "Categoria corretta" resta vuota: la compila l'utente.
        add_final_cells(review, row, entry, file_hash)
    finish_sheet(review)

    return workbook


def write_summary(registry: Registry, config: Config, path: Path) -> bool:
    """Scrive il riepilogo Excel. Restituisce False se il file non è scrivibile.

    L'errore più comune è il file aperto in Excel, che su Windows lo blocca:
    in quel caso il programma non si ferma, ma avvisa.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        build_summary(registry, config).save(path)
    except PermissionError:
        logger.error(
            "Impossibile scrivere %s: se è aperto in Excel, chiudilo e rilancia.", path
        )
        return False
    logger.info("Riepilogo aggiornato: %s", path)
    return True
