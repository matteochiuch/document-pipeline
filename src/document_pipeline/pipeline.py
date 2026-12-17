"""Elaborazione dei documenti presenti nella cartella di ingresso."""

import hashlib
import shutil
from datetime import datetime
from pathlib import Path

from document_pipeline.classifier import classify
from document_pipeline.models import RegistryEntry
from document_pipeline.registry import Registry

REVIEW_FOLDER = "da_controllare"
DUPLICATES_FOLDER = "duplicati"


def file_hash(path: Path) -> str:
    """Calcola l'impronta SHA-256 del contenuto di un file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def move_to(path: Path, folder: Path) -> None:
    """Sposta un file nella cartella indicata, creandola se serve."""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(folder / path.name))


def process_inbox(inbox: Path, archive: Path, registry: Registry) -> dict[str, int]:
    """Elabora tutti i file .txt della cartella inbox.

    Per ogni file: se è già nel registro lo sposta tra i duplicati;
    altrimenti lo classifica e lo sposta nella cartella della sua
    categoria, oppure tra i documenti da controllare se il classificatore
    non è sicuro. Restituisce un riepilogo dei conteggi.
    """
    summary = {"elaborati": 0, "da_controllare": 0, "duplicati": 0}

    for path in sorted(inbox.glob("*.txt")):
        digest = file_hash(path)

        if registry.contains(digest):
            move_to(path, archive / DUPLICATES_FOLDER)
            print(f"[duplicato] {path.name}")
            summary["duplicati"] += 1
            continue

        result = classify(path.read_text(encoding="utf-8"))

        if result.needs_review:
            move_to(path, archive / REVIEW_FOLDER)
            print(f"[da controllare] {path.name} ({result.reason})")
            summary["da_controllare"] += 1
        else:
            move_to(path, archive / result.category.value)
            print(f"[{result.category.value}] {path.name}")
            summary["elaborati"] += 1

        registry.add(digest, RegistryEntry(
            file=path.name,
            category=result.category,
            confidence=result.confidence,
            reason=result.reason,
            processed_at=datetime.now().replace(microsecond=0),
        ))

    registry.save()
    return summary
