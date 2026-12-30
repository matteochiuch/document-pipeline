"""Correzioni fatte da una persona: nell'Excel o spostando i documenti.

Il riepilogo Excel viene ricreato a ogni esecuzione. Per non perdere le
modifiche dell'utente, prima di ricrearlo il programma:
1. rilegge l'Excel e confronta ogni cella con il registro: un valore
   diverso è una correzione, che passa nel registro;
2. sposta i documenti per cui l'utente ha scritto una "Categoria corretta";
3. cerca i documenti che l'utente ha spostato a mano tra le cartelle.
Tutto avviene in Python, senza chiamare il modello AI: non costa token.
Ogni correzione viene annotata in un file (una riga JSON per correzione),
utile in futuro per capire dove sbaglia il modello.
"""

import json
import logging
import shutil
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from document_pipeline.config import Config
from document_pipeline.models import RegistryEntry
from document_pipeline.pipeline import (
    REVIEW_FOLDER, file_hash, free_name, sidecar_path, write_sidecar,
)
from document_pipeline.reader import is_document
from document_pipeline.registry import Registry
from document_pipeline.summary import (
    FIX_CATEGORY_COLUMN, ID_COLUMN, NOTE_COLUMN, SUMMARY_NAME,
)

logger = logging.getLogger(__name__)

CATEGORY = "categoria"  # nome usato nel file delle correzioni per i cambi di categoria

YES = {"sì", "si", "s", "yes", "true", "vero", "x"}
NO = {"no", "n", "false", "falso"}


@dataclass
class Correction:
    """Una correzione fatta da una persona."""

    file: str
    categoria: str
    campo: str
    prima: object
    dopo: object


def parse_cell(value, field_type: str):
    """Converte il valore di una cella Excel nel formato del registro.

    È l'inverso di summary.excel_value. Solleva ValueError se il valore
    non è adatto al tipo del campo (per esempio un testo in un importo).
    """
    if isinstance(value, str):
        value = value.strip()
    if value is None or value == "":
        return None
    if field_type == "data":
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        for pattern in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
            try:
                return datetime.strptime(value, pattern).date().isoformat()
            except ValueError:
                pass
        raise ValueError("serve una data, per esempio 31/12/2026")
    if field_type in ("importo", "numero"):
        if isinstance(value, bool):
            raise ValueError("serve un numero")
        if isinstance(value, (int, float)):
            return float(value)
        text = value.replace("€", "").replace(" ", "")
        if "," in text:  # formato italiano: 1.234,50
            text = text.replace(".", "").replace(",", ".")
        try:
            return float(text)
        except ValueError:
            raise ValueError("serve un numero, per esempio 1234,50") from None
    if field_type == "elenco":
        items = [item.strip() for item in str(value).split(";")]
        return [item for item in items if item] or None
    if field_type == "si_no":
        if isinstance(value, bool):
            return value
        text = str(value).lower()
        if text in YES:
            return True
        if text in NO:
            return False
        raise ValueError("serve sì oppure no")
    # testo: un numero scritto nella cella diventa testo ("312", non "312.0")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, datetime):
        value = value.date().isoformat()
    return str(value)


def same_value(a, b) -> bool:
    """True se due valori del registro sono uguali (i numeri con tolleranza)."""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) \
            and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(a - b) < 1e-9
    return a == b


def update_missing(entry: RegistryEntry, config: Config) -> None:
    """Ricalcola i dati obbligatori mancanti dopo una correzione."""
    if entry.category not in config.names:
        return
    required = config.get(entry.category).required_fields
    entry.missing = [name for name in required if entry.extracted.get(name) in (None, [])]


def change_category(entry: RegistryEntry, new: str, config: Config) -> None:
    """Assegna al documento una nuova categoria decisa da una persona.

    Se la categoria cambia, i dati estratti non valgono più (i campi sono
    diversi): il documento resta da completare a mano. Se è la stessa,
    la persona ha confermato la proposta e i dati restano.
    """
    if new != entry.category:
        entry.category = new
        entry.extracted = {}
        entry.calculated = []
    entry.failed_checks = []  # una persona ha guardato il documento
    update_missing(entry, config)


def move_document(archive: Path, entry: RegistryEntry, folder: str) -> None:
    """Sposta il documento e il suo file JSON in un'altra cartella dell'archivio."""
    source = archive / entry.folder / entry.file
    (archive / folder).mkdir(parents=True, exist_ok=True)
    target = free_name(archive / folder, entry.file)
    shutil.move(str(source), str(target))
    sidecar = sidecar_path(source)
    if sidecar.exists():
        sidecar.unlink()  # verrà riscritto accanto al documento spostato
    entry.folder, entry.file = folder, target.name


def read_excel(
    path: Path, archive: Path, registry: Registry, config: Config
) -> tuple[list[Correction], set[str]]:
    """Applica al registro le modifiche fatte nell'Excel.

    Restituisce le correzioni trovate e le impronte dei documenti cambiati
    (anche solo nella nota). Le righe senza ID, o con un ID che il registro
    non conosce, vengono ignorate.
    """
    corrections, changed = [], set()
    try:
        workbook = load_workbook(path, data_only=True)
    except PermissionError:
        raise SystemExit(
            f"Impossibile leggere {path}: se è aperto in Excel, chiudilo e rilancia."
        ) from None

    for sheet in workbook.worksheets:
        headers = [cell.value for cell in sheet[1]]
        if ID_COLUMN not in headers:
            logger.info("Foglio %s senza colonna ID: correzioni non lette", sheet.title)
            continue
        column = {name: index for index, name in enumerate(headers)}
        fields = (
            config.get(sheet.title).campi
            if sheet.title in config.names else []
        )

        for row in sheet.iter_rows(min_row=2, values_only=True):
            digest = row[column[ID_COLUMN]]
            entry = registry.entries.get(digest)
            if entry is None or entry.folder != sheet.title:
                continue

            note = parse_cell(row[column[NOTE_COLUMN]], "testo")
            if note != entry.note:
                entry.note = note
                changed.add(digest)

            for field in fields:
                if field.nome not in column:
                    continue
                cell = row[column[field.nome]]
                try:
                    value = parse_cell(cell, field.tipo)
                except ValueError as error:
                    logger.warning(
                        "%s, campo %s: valore '%s' ignorato (%s)",
                        entry.file, field.nome, cell, error,
                    )
                    continue
                old = entry.extracted.get(field.nome)
                if same_value(value, old):
                    continue
                entry.extracted[field.nome] = value
                if field.nome in entry.calculated:
                    entry.calculated.remove(field.nome)  # ora l'ha scritto una persona
                corrections.append(Correction(entry.file, entry.category, field.nome, old, value))
                changed.add(digest)
            if fields:
                update_missing(entry, config)

            if FIX_CATEGORY_COLUMN in column:
                new = parse_cell(row[column[FIX_CATEGORY_COLUMN]], "testo")
                if new is None:
                    continue
                new = new.lower()
                if new not in config.names:
                    logger.warning(
                        "%s: categoria corretta '%s' sconosciuta, documento non spostato",
                        entry.file, new,
                    )
                    continue
                corrections.append(Correction(entry.file, entry.category, CATEGORY, entry.category, new))
                change_category(entry, new, config)
                move_document(archive, entry, new)
                logger.info("[corretto] %s spostato in %s", entry.file, new)
                changed.add(digest)

    return corrections, changed


def find_moved(
    archive: Path, registry: Registry, config: Config
) -> tuple[list[Correction], set[str]]:
    """Ritrova i documenti spostati a mano tra le cartelle dell'archivio.

    Un documento che non è più dove dice il registro viene cercato, tramite
    l'impronta, nelle cartelle delle categorie e in quella da controllare.
    """
    corrections, changed = [], set()
    lost = [
        digest for digest, entry in registry.entries.items()
        if entry.folder in config.names + [REVIEW_FOLDER]
        and not (archive / entry.folder / entry.file).exists()
    ]
    if not lost:
        return corrections, changed

    # Le impronte di tutti i documenti dell'archivio: si calcolano solo
    # se qualche documento manca, perché leggere ogni file richiede tempo.
    found = {}
    for folder in config.names + [REVIEW_FOLDER]:
        if not (archive / folder).is_dir():
            continue
        for path in (archive / folder).iterdir():
            if is_document(path):
                found.setdefault(file_hash(path), path)

    for digest in lost:
        entry = registry.entries[digest]
        path = found.get(digest)
        if path is None:
            logger.warning(
                "%s non è più in %s e non è stato trovato nell'archivio",
                entry.file, entry.folder,
            )
            continue
        old_sidecar = sidecar_path(archive / entry.folder / entry.file)
        if old_sidecar.exists():
            old_sidecar.unlink()
        folder = path.parent.name
        entry.folder, entry.file = folder, path.name
        if folder != REVIEW_FOLDER and folder != entry.category:
            corrections.append(Correction(entry.file, entry.category, CATEGORY, entry.category, folder))
            change_category(entry, folder, config)
        logger.info("[spostato a mano] %s ora è in %s", entry.file, folder)
        changed.add(digest)

    return corrections, changed


def save_corrections(path: Path, corrections: list[Correction]) -> None:
    """Aggiunge le correzioni in fondo al file: una riga JSON per correzione."""
    if not corrections:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now().replace(microsecond=0).isoformat()
    with path.open("a", encoding="utf-8") as file:
        for correction in corrections:
            line = {"data": now, **asdict(correction)}
            file.write(json.dumps(line, ensure_ascii=False) + "\n")


def apply_corrections(
    archive: Path, registry: Registry, config: Config, log_path: Path
) -> int:
    """Legge le correzioni dell'utente e le salva nel registro.

    Va chiamata prima di elaborare i nuovi documenti e di ricreare l'Excel.
    Restituisce il numero di correzioni trovate.
    """
    corrections, changed = [], set()
    excel = archive / SUMMARY_NAME
    if excel.exists():
        found, touched = read_excel(excel, archive, registry, config)
        corrections += found
        changed |= touched
    found, touched = find_moved(archive, registry, config)
    corrections += found
    changed |= touched

    for digest in changed:
        entry = registry.entries[digest]
        write_sidecar(archive / entry.folder / entry.file, entry)
    if changed:
        registry.save()
    save_corrections(log_path, corrections)
    if corrections:
        logger.info("Correzioni lette: %d (annotate in %s)", len(corrections), log_path)
    return len(corrections)


def load_corrections(path: Path) -> list[dict]:
    """Le correzioni annotate nel file, una per riga."""
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def analyze_corrections(path: Path, config: Config, minimum: int = 3) -> str:
    """Raggruppa le correzioni per capire dove il modello sbaglia più spesso.

    Un errore che si ripete almeno minimum volte (su documenti diversi) è un
    candidato per migliorare la descrizione di una categoria o di un campo;
    i casi isolati no: cambiare le regole per un caso solo porta a
    "overfitting", regole che aggiustano quel documento e peggiorano gli altri.
    Restituisce un resoconto da leggere: il programma non cambia niente.
    """
    corrections = load_corrections(path)
    if not corrections:
        return "Nessuna correzione registrata: non c'è niente da analizzare."

    # Per ogni documento e campo conta solo l'ultima correzione: chi corregge
    # due volte lo stesso valore non deve pesare il doppio.
    latest = {(c["file"], c["campo"]): c for c in corrections}
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for correction in latest.values():
        if correction["campo"] == CATEGORY:
            key = (CATEGORY, correction["prima"], correction["dopo"])
        else:
            key = (correction["categoria"], correction["campo"])
        groups[key].append(correction)

    def describe(key: tuple, items: list[dict]) -> list[str]:
        if key[0] == CATEGORY:
            _, before, after = key
            lines = [f"- categoria cambiata da {before} a {after}: {len(items)} documenti"]
            if after in config.names:
                lines.append(f"  descrizione attuale di {after}: {config.get(after).descrizione}")
            if before in config.names:
                lines.append(f"  descrizione attuale di {before}: {config.get(before).descrizione}")
        else:
            category, name = key
            lines = [f"- {category} · {name}: {len(items)} correzioni"]
            spec = None
            if category in config.names:
                spec = next((f for f in config.get(category).campi if f.nome == name), None)
            if spec is not None:
                lines.append(f"  descrizione attuale del campo: {spec.descrizione or '(nessuna)'}")
        for item in items[:5]:
            lines.append(f"  {item['file']}: {item['prima']} → {item['dopo']}")
        return lines

    repeated = sorted(
        ((k, v) for k, v in groups.items() if len(v) >= minimum), key=lambda kv: -len(kv[1]),
    )
    single = sorted(((k, v) for k, v in groups.items() if len(v) < minimum), key=lambda kv: -len(kv[1]))
    dates = sorted(c["data"] for c in corrections)
    out = [
        f"Correzioni registrate: {len(corrections)}, dal {dates[0][:10]} al {dates[-1][:10]}",
        "",
        f"ERRORI RIPETUTI (almeno {minimum} documenti): candidati per migliorare le regole",
    ]
    for key, items in repeated:
        out += describe(key, items)
    if not repeated:
        out.append("- nessuno")
    out += ["", f"CASI ISOLATI (meno di {minimum} documenti): non bastano per cambiare le regole"]
    for key, items in single:
        out.append(describe(key, items)[0])
    if not single:
        out.append("- nessuno")
    return "\n".join(out)
