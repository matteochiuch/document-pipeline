"""Lettura dei documenti: file di testo, PDF e immagini.

I documenti sono di due tipi:
- con testo (file .txt e PDF generati da un programma): il testo viene
  estratto qui, in Python, senza costi; dei PDF lunghi si tengono le pagine
  con del testo, fino a MAX_TEXT_CHARS caratteri;
- scansioni (PDF fatti di immagini, foto .jpg e .png): non contengono testo,
  quindi vengono passati al modello AI così come sono, perché li legga lui;
  dei PDF scansionati si tengono le prime pagine non bianche.
"""

import io
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError

logger = logging.getLogger(__name__)

IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
SUPPORTED = {".txt", ".pdf", *IMAGE_TYPES}

# Testo passato al modello al massimo per documento: circa 5.000 token.
# Per classificare ed estrarre i dati bastano quasi sempre le prime pagine.
MAX_TEXT_CHARS = 20_000

# Pagine di una scansione passate al massimo al modello: ognuna costa circa
# 1.500 token, quindi qui il limite è di pagine.
DEFAULT_MAX_PAGES = 5

# Una pagina con meno caratteri di così è considerata vuota (una copertina
# senza testo, una pagina bianca...) e viene saltata. Se nessuna delle
# prime pagine ha testo, il PDF è una scansione.
EMPTY_PAGE_CHARS = 50
PAGES_TO_PROBE = 10

# Una pagina scansionata con meno inchiostro di così è considerata bianca:
# 0,05% dei punti scuri. Una pagina di testo ne ha circa l'1%, una copertina
# con un titolo lo 0,4%, "pagina lasciata intenzionalmente bianca" lo 0,01%.
MIN_INK = 0.0005

# Limite dell'API per un'immagine.
MAX_IMAGE_BYTES = 5 * 1024 * 1024

Kind = Literal["testo", "pdf", "scansione", "immagine"]


class ReadError(Exception):
    """Il documento non si può leggere (file rovinato, protetto, troppo grande...)."""


@dataclass
class Document:
    """Un documento letto dal disco.

    text è il testo del documento (vuoto per scansioni e immagini); data e
    media_type contengono il file da passare al modello quando il testo
    non c'è. page_numbers sono le pagine passate al modello (contate da 1),
    total_pages quelle del file. digest e source (impronta e percorso del
    file) li aggiunge la pipeline.
    """

    kind: Kind
    text: str = ""
    data: bytes = b""
    media_type: str = ""
    page_numbers: list[int] = field(default_factory=lambda: [1])
    total_pages: int = 1
    digest: str = ""  # l'impronta del file, la aggiunge la pipeline
    source: str = ""  # il percorso del file, lo aggiunge la pipeline

    @property
    def has_text(self) -> bool:
        return bool(self.text.strip())

    @property
    def pages(self) -> int:
        """Il numero di pagine passate al modello."""
        return len(self.page_numbers)

    @property
    def partial(self) -> bool:
        """True se il modello vede solo una parte delle pagine."""
        return self.pages < self.total_pages


def page_ranges(numbers: list[int]) -> str:
    """I numeri di pagina in forma breve: [1, 4, 5, 6] diventa "1, 4-6"."""
    parts, start = [], None
    for index, number in enumerate(numbers):
        if start is None:
            start = number
        last = index == len(numbers) - 1
        if last or numbers[index + 1] != number + 1:
            parts.append(str(start) if start == number else f"{start}-{number}")
            start = None
    return ", ".join(parts)


def is_document(path: Path) -> bool:
    """True se il file ha un formato che il programma sa leggere."""
    return path.is_file() and path.suffix.lower() in SUPPORTED


def has_ink(page) -> bool:
    """True se una pagina scansionata non è bianca.

    Conta i punti nettamente più scuri dello sfondo, su un'immagine ridotta.
    In caso di dubbio (immagini che non si riescono ad aprire) la pagina
    viene tenuta.
    """
    try:
        images = page.images
        if not images:
            return bool((page.extract_text() or "").strip())
        for picture in images:
            image = picture.image.convert("L")
            image.thumbnail((400, 400))
            histogram = image.histogram()
            total = sum(histogram)
            # Lo sfondo è il valore più comune: la mediana dei punti.
            seen, background = 0, 255
            for value, count in enumerate(histogram):
                seen += count
                if seen >= total / 2:
                    background = value
                    break
            dark = sum(histogram[: max(background - 80, 0)])
            if dark / total >= MIN_INK:
                return True
        return False
    except Exception:  # noqa: BLE001 - meglio una pagina in più che una persa
        return True


def read_text_pages(reader: PdfReader, name: str) -> Document | None:
    """Il testo di un PDF, saltando le pagine vuote, fino a MAX_TEXT_CHARS.

    Restituisce None se le prime pagine non hanno testo: è una scansione.
    """
    total = len(reader.pages)
    probe = [(page.extract_text() or "").strip() for page in reader.pages[:PAGES_TO_PROBE]]
    if not any(len(text) >= EMPTY_PAGE_CHARS for text in probe):
        return None

    parts, numbers, length = [], [], 0
    for index, page in enumerate(reader.pages):
        text = probe[index] if index < len(probe) else (page.extract_text() or "").strip()
        if len(text) < EMPTY_PAGE_CHARS:
            continue  # pagina vuota, copertina senza testo, pagina bianca...
        numbers.append(index + 1)
        parts.append(f"[pagina {index + 1}]\n{text}" if total > 1 else text)
        length += len(text)
        if length >= MAX_TEXT_CHARS:
            break
    if len(numbers) < total:
        logger.info("%s: testo delle pagine %s su %d", name, page_ranges(numbers), total)
    return Document(
        kind="pdf", text="\n\n".join(parts), page_numbers=numbers, total_pages=total,
    )


def read_pdf(path: Path, max_pages: int) -> Document:
    """Legge un PDF: estrae il testo, oppure lo tratta come una scansione."""
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise ReadError("il PDF è protetto da password")
        total = len(reader.pages)
        if total == 0:
            raise ReadError("il PDF non ha pagine")
        document = read_text_pages(reader, path.name)
        if document is not None:
            return document

        # Scansione: le prime pagine non bianche, al massimo max_pages.
        numbers = []
        for index, page in enumerate(reader.pages):
            if has_ink(page):
                numbers.append(index + 1)
                if len(numbers) == max_pages:
                    break
        if not numbers:
            numbers = [1]  # tutte bianche: la prima, e deciderà il modello
    except PyPdfError as error:
        raise ReadError(f"PDF non leggibile ({error})") from error

    data = path.read_bytes()
    if len(numbers) < total:
        logger.info("%s: scansione, pagine %s su %d", path.name, page_ranges(numbers), total)
        writer = PdfWriter()
        for number in numbers:
            writer.add_page(reader.pages[number - 1])
        buffer = io.BytesIO()
        writer.write(buffer)
        data = buffer.getvalue()
    return Document(
        kind="scansione", data=data, media_type="application/pdf",
        page_numbers=numbers, total_pages=total,
    )


def read_document(path: Path, max_pages: int = DEFAULT_MAX_PAGES) -> Document:
    """Legge un documento in uno dei formati ammessi.

    Solleva ReadError se il file non si può leggere: la pipeline lo sposta
    tra gli errori senza fermarsi.
    """
    suffix = path.suffix.lower()
    if suffix == ".txt":
        try:
            return Document(kind="testo", text=path.read_text(encoding="utf-8"))
        except UnicodeDecodeError as error:
            raise ReadError("il file non è un testo UTF-8") from error
    if suffix == ".pdf":
        return read_pdf(path, max_pages)
    if suffix in IMAGE_TYPES:
        data = path.read_bytes()
        if len(data) > MAX_IMAGE_BYTES:
            raise ReadError(
                f"immagine troppo grande ({len(data) / 1024 / 1024:.1f} MB, "
                f"massimo {MAX_IMAGE_BYTES // 1024 // 1024} MB)"
            )
        return Document(kind="immagine", data=data, media_type=IMAGE_TYPES[suffix])
    raise ReadError(f"formato non supportato ({path.suffix or 'senza estensione'})")
