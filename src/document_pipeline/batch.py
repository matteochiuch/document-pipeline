"""Elaborazione a lotti (Message Batches API): metà prezzo, risultati entro 24 ore.

Il lavoro si divide in due momenti:
1. invio: tutti i documenti nuovi della inbox partono in un unico lotto. I
   documenti restano nella inbox, e il numero del lotto viene salvato in un
   file;
2. raccolta: quando il lotto è finito, i risultati vengono scaricati e i
   documenti archiviati come nell'elaborazione normale.
Ogni esecuzione con --batch raccoglie il lotto in corso, se è finito, e poi
invia i documenti nuovi. Un documento il cui risultato non è arrivato
(errore temporaneo, lotto scaduto) resta nella inbox e riparte con il lotto
successivo: nessun documento si perde.
"""

import json
import logging
import time
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from document_pipeline.ai_classifier import AIClassifier
from document_pipeline.models import ClassificationResult
from document_pipeline.pipeline import Classifier, process_inbox
from document_pipeline.reader import Document
from document_pipeline.registry import Registry

logger = logging.getLogger(__name__)

STATE_NAME = "lotto_in_corso.json"
POLL_SECONDS = 60  # ogni quanto controllare un lotto in corso, con --attendi
MAX_ROUNDS = 5     # lotti inviati al massimo in un'esecuzione con --attendi


@dataclass
class BatchState:
    """Il lotto inviato e non ancora raccolto."""

    batch_id: str
    sent_at: str
    documents: int


def load_state(path: Path) -> BatchState | None:
    if not path.exists():
        return None
    return BatchState(**json.loads(path.read_text(encoding="utf-8")))


def save_state(path: Path, state: BatchState) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(state), indent=2), encoding="utf-8")


def submit(
    inbox: Path, archive: Path, registry: Registry, classifier: AIClassifier,
    state_path: Path, max_pages: int,
) -> tuple[int, dict[str, int]]:
    """Invia in un lotto i documenti nuovi della inbox.

    Duplicati e file illeggibili vengono sistemati subito, come sempre; gli
    altri restano nella inbox fino alla raccolta. Ogni richiesta è
    identificata dall'impronta del documento: due copie dello stesso file
    partono una volta sola. Restituisce il numero di documenti inviati e il
    riepilogo dei duplicati e degli errori.
    """
    requests: dict[str, dict] = {}

    def prepare(document: Document) -> None:
        requests.setdefault(document.digest, classifier.request(document))
        return None  # nessun risultato per ora: il documento resta nella inbox

    summary = process_inbox(inbox, archive, registry, prepare, max_pages=max_pages)
    if not requests:
        return 0, summary

    batch = classifier.client.messages.batches.create(requests=[
        {"custom_id": digest, "params": params} for digest, params in requests.items()
    ])
    save_state(state_path, BatchState(
        batch_id=batch.id,
        sent_at=datetime.now().replace(microsecond=0).isoformat(),
        documents=len(requests),
    ))
    logger.info(
        "Lotto %s inviato: %d documenti. I risultati arrivano di solito entro "
        "un'ora, al massimo in 24: rilancia con --batch per raccoglierli.",
        batch.id, len(requests),
    )
    return len(requests), summary


def result_reader(outcomes: dict, classifier: AIClassifier) -> Classifier:
    """Un "classificatore" che legge i risultati scaricati di un lotto."""

    def read(document: Document) -> ClassificationResult | None:
        outcome = outcomes.get(document.digest)
        if outcome is None:
            return None  # arrivato dopo l'invio: partirà con il prossimo lotto
        if outcome.type == "succeeded":
            return classifier.read_response(outcome.message)
        if outcome.type == "errored":
            error = getattr(getattr(outcome, "error", None), "error", None)
            kind = getattr(error, "type", "errore sconosciuto")
            if kind == "invalid_request_error":
                # Riprovare non serve: la richiesta stessa non va bene.
                return classifier.failure(ValueError(f"richiesta non valida: {error}"))
            logger.warning("Errore temporaneo (%s): il documento riparte con il prossimo lotto", kind)
            return None
        logger.warning("Richiesta %s: il documento riparte con il prossimo lotto", outcome.type)
        return None  # canceled o expired

    return read


def collect(
    inbox: Path, archive: Path, registry: Registry, classifier: AIClassifier,
    state: BatchState, state_path: Path, cross_checker: Classifier | None, max_pages: int,
) -> dict[str, int] | None:
    """Raccoglie il lotto in corso. Restituisce None se non è ancora finito."""
    batches = classifier.client.messages.batches
    batch = batches.retrieve(state.batch_id)
    if batch.processing_status != "ended":
        counts = batch.request_counts
        done = state.documents - counts.processing
        logger.info(
            "Lotto %s in corso (inviato il %s): %d documenti pronti su %d.",
            state.batch_id, state.sent_at, done, state.documents,
        )
        return None

    outcomes = {item.custom_id: item.result for item in batches.results(state.batch_id)}
    logger.info("Lotto %s finito: %d risultati scaricati.", state.batch_id, len(outcomes))
    summary = process_inbox(
        inbox, archive, registry, result_reader(outcomes, classifier),
        cross_checker, max_pages,
    )
    state_path.unlink()
    return summary


def run_batch(
    data_dir: Path, inbox: Path, archive: Path, registry: Registry,
    classifier: AIClassifier, cross_checker: Classifier | None = None,
    max_pages: int = 5, wait: bool = False,
) -> Counter:
    """Raccoglie il lotto in corso, se è finito, e invia i documenti nuovi.

    Con wait=True aspetta che ogni lotto finisca, controllando ogni minuto,
    finché nella inbox non restano documenti da inviare.
    """
    state_path = data_dir / STATE_NAME
    totals = Counter()
    rounds = 0
    while True:
        state = load_state(state_path)
        if state is not None:
            summary = collect(
                inbox, archive, registry, classifier, state, state_path,
                cross_checker, max_pages,
            )
            if summary is None:  # non ancora finito
                if not wait:
                    break
                time.sleep(POLL_SECONDS)
                continue
            totals.update({k: v for k, v in summary.items() if k != "in_attesa"})
        if rounds == MAX_ROUNDS:
            break
        sent, summary = submit(inbox, archive, registry, classifier, state_path, max_pages)
        totals.update({k: v for k, v in summary.items() if k != "in_attesa"})
        totals["inviati"] += sent
        rounds += 1
        if not sent or not wait:
            break
    totals["in_attesa"] = sum(1 for path in inbox.iterdir() if path.is_file())
    return totals
