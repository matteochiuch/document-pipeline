"""Elaborazione dei documenti presenti nella cartella di ingresso."""

import hashlib
import logging
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from document_pipeline.classifier import classify as classify_with_rules
from document_pipeline.models import ClassificationResult, RegistryEntry
from document_pipeline.registry import Registry

logger = logging.getLogger(__name__)

REVIEW_FOLDER = "da_controllare"
DUPLICATES_FOLDER = "duplicati"
ERRORS_FOLDER = "errori"

# Un classificatore è una qualunque funzione che riceve un testo
# e restituisce un ClassificationResult.
Classifier = Callable[[str], ClassificationResult]


def file_hash(path: Path) -> str:
    """Calcola l'impronta SHA-256 del contenuto di un file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def move_to(path: Path, folder: Path) -> None:
    """Sposta un file nella cartella indicata, creandola se serve."""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(folder / path.name))


def cross_check(name: str, text: str, result: ClassificationResult) -> None:
    """Confronta il risultato con le regole e registra un eventuale disaccordo.

    Il confronto non cambia la decisione: serve solo a lasciare traccia nel log.
    """
    rules = classify_with_rules(text)
    if rules.category != result.category:
        logger.info(
            "%s: le regole direbbero %s, il classificatore ha scelto %s",
            name, rules.category.value, result.category.value,
        )


def process_inbox(
    inbox: Path,
    archive: Path,
    registry: Registry,
    classifier: Classifier = classify_with_rules,
) -> dict[str, int]:
    """Elabora tutti i file .txt della cartella inbox.

    Per ogni file: se è già nel registro lo sposta tra i duplicati;
    se non si riesce a leggerlo lo sposta tra gli errori; altrimenti lo
    classifica con il classificatore indicato (di default le regole) e lo
    sposta nella cartella della sua categoria, oppure tra i documenti da
    controllare se il classificatore non è sicuro.
    Restituisce un riepilogo dei conteggi.
    """
    summary = {"elaborati": 0, "da_controllare": 0, "duplicati": 0, "errori": 0}
    files = sorted(inbox.glob("*.txt"))
    logger.info("Trovati %d documenti in %s", len(files), inbox)

    for path in files:
        digest = file_hash(path)
        logger.debug("%s: impronta %s", path.name, digest[:12])

        if registry.contains(digest):
            move_to(path, archive / DUPLICATES_FOLDER)
            logger.info("[duplicato] %s", path.name)
            summary["duplicati"] += 1
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            logger.error("Impossibile leggere %s: il file non è un testo UTF-8", path.name)
            logger.debug("Dettagli dell'errore su %s", path.name, exc_info=True)
            move_to(path, archive / ERRORS_FOLDER)
            summary["errori"] += 1
            continue

        result = classifier(text)
        logger.debug(
            "%s: categoria=%s confidenza=%s (%s)",
            path.name, result.category.value, result.confidence.value, result.reason,
        )
        if classifier is not classify_with_rules:
            cross_check(path.name, text, result)

        if result.needs_review:
            move_to(path, archive / REVIEW_FOLDER)
            logger.warning("[da controllare] %s (%s)", path.name, result.reason)
            summary["da_controllare"] += 1
        else:
            move_to(path, archive / result.category.value)
            logger.info("[%s] %s", result.category.value, path.name)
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
