"""I dati mostrati dalla pagina: archivio, inbox e spese.

Qui ci sono solo funzioni Python, senza Streamlit: così si possono provare
con i test come il resto del programma, e la pagina si limita a mostrarle.
"""

from collections import defaultdict
from pathlib import Path

from document_pipeline.config import Config
from document_pipeline.models import RegistryEntry
from document_pipeline.pipeline import REVIEW_FOLDER, free_name
from document_pipeline.registry import Registry

# Lo stato di un documento, come lo vede chi usa la pagina.
ARCHIVED = "archiviato"
INCOMPLETE = "da completare"
REVIEW = "da controllare"
STATUSES = (ARCHIVED, INCOMPLETE, REVIEW)


def status(entry: RegistryEntry) -> str:
    """Archiviato, da completare (mancano dati obbligatori) o da controllare."""
    if entry.folder == REVIEW_FOLDER:
        return REVIEW
    if entry.missing:
        return INCOMPLETE
    return ARCHIVED


def archive_rows(
    registry: Registry, config: Config, category: str | None = None,
    statuses: tuple[str, ...] = STATUSES,
) -> list[dict]:
    """Le righe della tabella dell'archivio, dalla più recente.

    Con una categoria si vedono solo i suoi documenti, con una colonna per
    ogni suo campo; senza, tutti i documenti con le colonne comuni. La
    "categoria" da_controllare mostra i documenti da controllare.
    """
    fields = []
    if category in config.names:
        fields = [field.nome for field in config.get(category).campi]
    entries = sorted(registry.entries.values(), key=lambda e: e.processed_at, reverse=True)
    rows = []
    for entry in entries:
        if category is not None and entry.folder != category:
            continue
        state = status(entry)
        if state not in statuses:
            continue
        row = {
            "Stato": state,
            "Categoria": entry.category,
            "File": entry.file,
            "Confidenza": entry.confidence.value,
            "Elaborato il": entry.processed_at,
            "Motivazione": entry.reason,
        }
        for name in fields:
            value = entry.extracted.get(name)
            row[name] = "; ".join(value) if isinstance(value, list) else value
        row["Mancano"] = ", ".join(entry.missing) or None
        row["Controlli non superati"] = "; ".join(entry.failed_checks) or None
        row["Nota"] = entry.note
        rows.append(row)
    return rows


def status_counts(registry: Registry) -> dict[str, int]:
    """Quanti documenti ci sono in ogni stato."""
    counts = dict.fromkeys(STATUSES, 0)
    for entry in registry.entries.values():
        counts[status(entry)] += 1
    return counts


def inbox_files(inbox: Path) -> list[Path]:
    """I file nella inbox, in ordine di nome."""
    if not inbox.exists():
        return []
    return sorted(path for path in inbox.iterdir() if path.is_file())


def save_uploads(files: list[tuple[str, bytes]], inbox: Path) -> list[Path]:
    """Salva nella inbox i file caricati dalla pagina, senza sovrascriverne altri.

    Di ogni file si tiene solo il nome, non il percorso: un nome come
    "../registro.json" non può uscire dalla inbox.
    """
    inbox.mkdir(parents=True, exist_ok=True)
    saved = []
    for name, content in files:
        target = free_name(inbox, Path(name).name)
        target.write_bytes(content)
        saved.append(target)
    return saved


def spending_summary(records: list[dict]) -> dict:
    """Totali del registro delle spese: costo, documenti, costo medio e per mese."""
    known = [r for r in records if r.get("costo") is not None]
    total = sum(r["costo"] for r in known)
    documents = sum(r["documenti"] for r in known)
    months: dict[str, dict] = defaultdict(lambda: {"documenti": 0, "costo": 0.0})
    for record in known:
        month = months[record["data"][:7]]
        month["documenti"] += record["documenti"]
        month["costo"] += record["costo"]
    return {
        "costo": total,
        "documenti": documents,
        "per_documento": total / documents if documents else None,
        "senza_prezzo": len(records) - len(known),
        "mesi": [{"mese": m, **v} for m, v in sorted(months.items())],
    }
