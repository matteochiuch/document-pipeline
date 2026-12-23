"""Elaborazione dei documenti presenti nella cartella di ingresso."""

import hashlib
import logging
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from document_pipeline.models import ClassificationResult, Confidence, RegistryEntry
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


def free_name(folder: Path, name: str) -> Path:
    """Un percorso libero nella cartella: se il nome è già usato, aggiunge _2, _3...

    Così due documenti diversi con lo stesso nome non si sovrascrivono.
    """
    target = folder / name
    counter = 2
    while target.exists():
        target = folder / f"{Path(name).stem}_{counter}{Path(name).suffix}"
        counter += 1
    return target


def move_to(path: Path, folder: Path) -> Path:
    """Sposta un file nella cartella indicata, creandola se serve.

    Restituisce il percorso finale, che può avere un nome diverso
    dall'originale se nella cartella c'era già un file con lo stesso nome.
    """
    folder.mkdir(parents=True, exist_ok=True)
    target = free_name(folder, path.name)
    shutil.move(str(path), str(target))
    if target.name != path.name:
        logger.info("%s esiste già in %s: salvato come %s", path.name, folder.name, target.name)
    return target


def write_sidecar(document: Path, entry: RegistryEntry) -> None:
    """Scrive accanto al documento un file JSON con i suoi dati.

    Per fattura_45.txt il file si chiama fattura_45.json: così i dati
    restano insieme al documento anche se lo si copia altrove.
    """
    sidecar = document.with_suffix(".json")
    sidecar.write_text(entry.model_dump_json(indent=2), encoding="utf-8")


def cross_check(
    name: str, text: str, result: ClassificationResult, checker: Classifier
) -> None:
    """Confronta il risultato con un secondo classificatore (di solito le regole).

    Il confronto non cambia la decisione: serve solo a lasciare traccia nel log.
    """
    other = checker(text)
    if other.category != result.category:
        logger.info(
            "%s: le regole direbbero %s, il classificatore ha scelto %s",
            name, other.category, result.category,
        )


def process_inbox(
    inbox: Path,
    archive: Path,
    registry: Registry,
    classifier: Classifier,
    cross_checker: Classifier | None = None,
) -> dict[str, int]:
    """Elabora tutti i file .txt della cartella inbox.

    Per ogni file: se è già nel registro lo sposta tra i duplicati;
    se non si riesce a leggerlo lo sposta tra gli errori; altrimenti lo
    classifica con il classificatore indicato e lo sposta nella cartella
    della sua categoria, oppure tra i documenti da controllare se il
    classificatore non è sicuro o se mancano troppi dati obbligatori.
    Se nella cartella c'è già un file con lo stesso nome, il nuovo viene
    rinominato (fattura_2.txt, fattura_3.txt...) invece di sovrascriverlo.
    Accanto a ogni documento archiviato viene scritto un file JSON con i
    suoi dati. I documenti archiviati a cui mancano alcuni dati obbligatori
    vengono contati come "da completare". Se è indicato un cross_checker, il
    suo parere viene confrontato con quello del classificatore e un eventuale
    disaccordo finisce nel log.
    Restituisce un riepilogo dei conteggi.
    """
    summary = {
        "elaborati": 0, "da_controllare": 0, "da_completare": 0,
        "duplicati": 0, "errori": 0,
    }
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
            path.name, result.category, result.confidence.value, result.reason,
        )
        if result.extracted:
            logger.debug("%s: dati estratti %s", path.name, result.extracted)
        if cross_checker is not None:
            cross_check(path.name, text, result, cross_checker)

        if result.needs_review:
            folder = REVIEW_FOLDER
            archived = move_to(path, archive / folder)
            why = (
                result.reason if result.confidence != Confidence.ALTA
                else "mancano troppi dati obbligatori"
            )
            logger.warning("[da controllare] %s (%s)", path.name, why)
            summary["da_controllare"] += 1
        else:
            folder = result.category
            archived = move_to(path, archive / folder)
            logger.info("[%s] %s", result.category, path.name)
            summary["elaborati"] += 1
            if result.incomplete:
                logger.warning(
                    "[da completare] %s: mancano %s", path.name, ", ".join(result.missing)
                )
                summary["da_completare"] += 1

        entry = RegistryEntry(
            file=archived.name,
            folder=folder,
            category=result.category,
            confidence=result.confidence,
            reason=result.reason,
            extracted=result.extracted,
            calculated=result.calculated,
            missing=result.missing,
            processed_at=datetime.now().replace(microsecond=0),
        )
        registry.add(digest, entry)
        write_sidecar(archived, entry)

    registry.save()
    return summary
