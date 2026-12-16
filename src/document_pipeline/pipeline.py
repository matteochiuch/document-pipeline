"""Elaborazione dei documenti presenti nella cartella di ingresso."""

import hashlib
import shutil
from datetime import datetime
from pathlib import Path

from document_pipeline.classifier import classify


def file_hash(path):
    """Calcola l'impronta SHA-256 del contenuto di un file."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def process_inbox(inbox, archive, registry):
    """Elabora tutti i file .txt della cartella inbox.

    Per ogni file: se è già nel registro lo sposta tra i duplicati,
    altrimenti lo classifica, lo sposta nella cartella della sua
    categoria e lo registra. Restituisce un riepilogo dei conteggi.
    """
    inbox = Path(inbox)
    archive = Path(archive)
    summary = {"elaborati": 0, "duplicati": 0}

    for path in sorted(inbox.glob("*.txt")):
        digest = file_hash(path)

        if registry.contains(digest):
            destination = archive / "duplicati"
            destination.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(destination / path.name))
            print(f"[duplicato] {path.name}")
            summary["duplicati"] += 1
            continue

        text = path.read_text(encoding="utf-8")
        category = classify(text)

        destination = archive / category
        destination.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(destination / path.name))

        registry.add(digest, {
            "file": path.name,
            "categoria": category,
            "elaborato_il": datetime.now().isoformat(timespec="seconds"),
        })
        print(f"[{category}] {path.name}")
        summary["elaborati"] += 1

    registry.save()
    return summary
