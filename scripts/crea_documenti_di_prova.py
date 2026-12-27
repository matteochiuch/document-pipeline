"""Crea le versioni PDF e "scansionate" di alcuni documenti dei set di prova.

Per ogni documento scelto crea un nuovo file accanto all'originale, nello
stesso formato che avrebbe nella realtà, e copia i suoi valori attesi:
- pdf:           un PDF con testo, come quelli generati da un programma;
- scansione_pdf: un PDF fatto di immagini, come quelli di uno scanner;
- scansione_png: l'immagine di una scansione;
- foto:          una foto un po' storta e con la luce non uniforme;
- pdf_lungo:       un PDF con testo di 30 pagine, come una documentazione:
                   copertina, pagina bianca, indice, il documento, poi
                   condizioni generali;
- scansione_lunga: la stessa cosa scansionata, in 12 pagine.

Le "scansioni" sono un po' ruotate, sporche e sfocate, così il modello deve
leggerle davvero. Il risultato dipende dal carattere disponibile sul computer
(Consolas su Windows, DejaVu Sans Mono su Linux), quindi i file possono
cambiare leggermente da un computer all'altro.

Uso (dalla cartella del progetto):  python scripts/crea_documenti_di_prova.py
Serve:                               pip install -e ".[dev]"
"""

import random
import shutil
import textwrap
from pathlib import Path

from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DOCUMENTS = [
    # set di sviluppo
    ("evaluation/fatture/fattura_ufficio.txt", "pdf"),
    ("evaluation/contratti/contratto_fornitura.txt", "pdf"),
    ("evaluation/cv/cv_classico.txt", "pdf"),
    ("evaluation/note_spese/scontrino_ristorante.txt", "foto"),
    ("evaluation/ddt/ddt_cancelleria.txt", "scansione_pdf"),
    ("evaluation/documenti_identita/carta_identita.txt", "scansione_png"),
    ("evaluation/contratti/locazione.txt", "pdf_lungo"),
    # set mai visto
    ("evaluation_finale/fatture/fattura_con_riferimenti.txt", "pdf"),
    ("evaluation_finale/polizze/polizza_incendio.txt", "scansione_pdf"),
    ("evaluation_finale/buste_paga/cedolino_dicembre_tredicesima.txt", "foto"),
    ("evaluation_finale/certificati/certificato_idoneita.txt", "scansione_png"),
    ("evaluation_finale/contratti/contratto_manutenzione.txt", "scansione_lunga"),
]

EXTENSIONS = {
    "pdf": ".pdf", "scansione_pdf": ".pdf", "scansione_png": ".png", "foto": ".jpg",
    "pdf_lungo": ".pdf", "scansione_lunga": ".pdf",
}

# Le pagine che seguono il documento nei file lunghi: testo generico, senza
# nomi, date o importi, per non cambiare i valori attesi.
GENERAL_TERMS = """CONDIZIONI GENERALI - ARTICOLO {n}

Le parti si impegnano a eseguire le prestazioni previste con la massima
diligenza e nel rispetto delle norme applicabili. Le comunicazioni tra le
parti avvengono per iscritto. Eventuali modifiche al presente documento
sono valide solo se concordate per iscritto da entrambe le parti.
Le parti dichiarano di aver letto e compreso ogni clausola, e di averne
discusso il contenuto prima della sottoscrizione. Il presente articolo si
applica in quanto compatibile con le altre disposizioni del documento."""

FONTS = [
    "C:/Windows/Fonts/consola.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
]

# Una pagina A4 a 150 punti per pollice.
PAGE = (1240, 1754)
MARGIN = 110
FONT_SIZE = 22
LINE_HEIGHT = 46
WRAP = 80  # caratteri per riga


def load_font() -> ImageFont.FreeTypeFont:
    for path in FONTS:
        if Path(path).exists():
            return ImageFont.truetype(path, FONT_SIZE)
    return ImageFont.load_default(size=FONT_SIZE)


def long_pages(text: str, count: int) -> list[str]:
    """Le pagine di un documento lungo: copertina, bianca, indice, testo, condizioni."""
    title = text.strip().splitlines()[0]
    index = "INDICE\n\n" + "\n".join(
        f"{n}. Articolo {n} {'.' * 40} {n + 3}" for n in range(1, count - 3)
    )
    terms = [GENERAL_TERMS.format(n=n) for n in range(1, count - 3)]
    return [title, "", index, text, *terms][:count]


def text_pdf(pages: list[str], target: Path) -> None:
    """Un PDF con testo, in un carattere a larghezza fissa come il file originale."""
    pdf = FPDF(format="A4")
    pdf.set_margins(20, 20)
    pdf.set_auto_page_break(False)
    pdf.set_font("Courier", size=10)
    for text in pages:
        pdf.add_page()
        for line in text.splitlines():
            pdf.multi_cell(0, 5, line or " ", new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(target))


def page_image(text: str, rng: random.Random) -> Image.Image:
    """La pagina scritta, in bianco e nero."""
    image = Image.new("L", PAGE, 255)
    draw = ImageDraw.Draw(image)
    font = load_font()
    y = MARGIN
    for line in text.splitlines():
        for part in textwrap.wrap(line, WRAP, replace_whitespace=False) or [""]:
            draw.text((MARGIN + rng.randint(-1, 1), y), part, fill=30, font=font)
            y += LINE_HEIGHT
    return image


def dirty(image: Image.Image, rng: random.Random, photo: bool) -> Image.Image:
    """Rende la pagina simile a una scansione o a una foto: ruotata, sporca, sfocata."""
    # Rotazioni piccole: con angoli più grandi i numeri a destra scendono
    # quasi di una riga e il documento diventa ambiguo anche per una persona.
    angle = rng.uniform(1.0, 1.4) if photo else rng.uniform(0.4, 0.8)
    image = image.rotate(rng.choice([-1, 1]) * angle, fillcolor=235, expand=False)
    pixels = image.load()
    width, height = image.size
    for _ in range(width * height // 300):  # puntini di sporco
        x, y = rng.randrange(width), rng.randrange(height)
        pixels[x, y] = rng.randint(90, 200)
    image = image.filter(ImageFilter.GaussianBlur(0.9 if photo else 0.6))
    if photo:
        # Luce non uniforme: più scura verso un angolo.
        shade = Image.linear_gradient("L").rotate(rng.choice([45, 135]), expand=False)
        shade = shade.resize(image.size).point(lambda v: 255 - v // 4)
        image = Image.composite(image, Image.new("L", image.size, 0), shade)
    return image


def main() -> None:
    for source, kind in DOCUMENTS:
        source = Path(source)
        text = source.read_text(encoding="utf-8")
        target = source.with_name(f"{source.stem}_{kind}{EXTENSIONS[kind]}")
        rng = random.Random(source.name)  # sempre le stesse "imperfezioni"

        if kind == "pdf":
            text_pdf([text], target)
        elif kind == "pdf_lungo":
            text_pdf(long_pages(text, 30), target)
        elif kind == "scansione_lunga":
            pages = [dirty(page_image(page, rng), rng, photo=False) for page in long_pages(text, 12)]
            pages[0].save(target, "PDF", resolution=150, save_all=True, append_images=pages[1:])
        else:
            image = dirty(page_image(text, rng), rng, photo=kind == "foto")
            if kind == "scansione_pdf":
                image.save(target, "PDF", resolution=150)
            elif kind == "scansione_png":
                image.save(target, "PNG")
            else:
                image.convert("RGB").save(target, "JPEG", quality=70)

        expected = source.with_name(source.stem + ".atteso.json")
        if expected.exists():
            shutil.copy(expected, target.with_name(target.stem + ".atteso.json"))
        print(f"creato {target} ({target.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
