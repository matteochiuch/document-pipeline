"""Punto di avvio del programma."""

import argparse
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from document_pipeline.classifier import RulesClassifier
from document_pipeline.config import ConfigError, load_config
from document_pipeline.corrections import apply_corrections
from document_pipeline.costs import (
    SPENDING_NAME, estimate_folder, format_cost, print_estimate, record_spending,
)
from document_pipeline.logging_config import setup_logging
from document_pipeline.pipeline import process_inbox
from document_pipeline.reader import DEFAULT_MAX_PAGES
from document_pipeline.registry import Registry
from document_pipeline.summary import SUMMARY_NAME, write_summary

logger = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="document-pipeline",
        description="Classifica e archivia i documenti della cartella inbox.",
    )
    parser.add_argument(
        "--data-dir", default="data",
        help="cartella dei dati (default: data)",
    )
    parser.add_argument(
        "--inbox", default=None,
        help="cartella da cui leggere i documenti, per esempio una cartella "
             "sincronizzata con OneDrive (default: la cartella inbox dentro --data-dir)",
    )
    parser.add_argument(
        "--config", default="categorie.yaml",
        help="file delle categorie (default: categorie.yaml)",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="mostra a schermo anche i messaggi di dettaglio (DEBUG)",
    )
    parser.add_argument(
        "--ai", action="store_true",
        help="classifica con il modello AI invece che con le regole",
    )
    parser.add_argument(
        "--batch", action="store_true",
        help="usa il modello AI a lotti: metà prezzo, risultati entro 24 ore",
    )
    parser.add_argument(
        "--attendi", action="store_true",
        help="con --batch, aspetta che il lotto finisca invece di fermarsi",
    )
    parser.add_argument(
        "--stima", action="store_true",
        help="stima i costi dei documenti nella inbox, senza elaborarli né usare token",
    )
    parser.add_argument(
        "--max-pages", type=int, default=DEFAULT_MAX_PAGES,
        help=f"pagine di una scansione inviate al massimo al modello (default: {DEFAULT_MAX_PAGES})",
    )
    args = parser.parse_args()
    if args.attendi and not args.batch:
        parser.error("--attendi si usa solo insieme a --batch")
    return args


# I tre modi di elaborare: regole (gratis, solo testi), modello AI subito, a lotti.
MODES = ("regole", "ai", "lotti")


@dataclass
class RunResult:
    """Cosa è successo in un'esecuzione: conteggi, correzioni lette e costo."""

    summary: dict[str, int]
    corrections: int
    model: str | None = None
    usage: object = None
    cost: float | None = None


def run(
    data_dir: Path, inbox: Path, config, mode: str = "regole",
    max_pages: int = DEFAULT_MAX_PAGES, wait: bool = False,
) -> RunResult:
    """Un'esecuzione completa: correzioni, elaborazione della inbox, Excel e costi.

    La usano sia la riga di comando sia la pagina. Con il modello AI la
    chiave API viene letta dal file .env; i token usati e il loro costo
    vengono annotati nel registro delle spese.
    """
    if mode not in MODES:
        raise ValueError(f"modo sconosciuto: {mode}")
    inbox.mkdir(parents=True, exist_ok=True)
    rules = RulesClassifier(config)
    archive = data_dir / "archive"
    registry = Registry(data_dir / "registro.json")
    # Prima di tutto le correzioni dell'utente (Excel e documenti spostati),
    # altrimenti il nuovo Excel le cancellerebbe.
    corrections = apply_corrections(archive, registry, config, data_dir / "correzioni.jsonl")

    classifier = None
    if mode != "regole":
        # L'import è qui dentro perché serve solo con il modello AI.
        from document_pipeline.ai_classifier import AIClassifier, load_api_key

        load_api_key()
        classifier = AIClassifier(config, long_cache=mode == "lotti")
        logger.info(
            "Classificatore: AI (%s)%s", classifier.model, ", a lotti" if mode == "lotti" else "",
        )
    else:
        logger.info("Classificatore: regole")

    if mode == "lotti":
        from document_pipeline.batch import run_batch

        summary = run_batch(
            data_dir, inbox, archive, registry, classifier, rules, max_pages, wait=wait,
        )
    else:
        summary = process_inbox(
            inbox, archive, registry, classifier or rules,
            rules if classifier else None, max_pages,
        )
    write_summary(registry, config, archive / SUMMARY_NAME)

    result = RunResult(summary=dict(summary), corrections=corrections)
    if classifier is not None:
        result.model, result.usage = classifier.model, classifier.usage
        result.cost = record_spending(
            data_dir / SPENDING_NAME, classifier.usage, classifier.model, mode == "lotti",
        )
    return result


def main() -> None:
    args = parse_args()
    data_dir = Path(args.data_dir)
    inbox = Path(args.inbox) if args.inbox else data_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)

    try:
        config = load_config(args.config)
    except ConfigError as error:
        raise SystemExit(str(error))

    if args.stima:
        # Solo conti in Python: niente API, niente file spostati.
        from document_pipeline.ai_classifier import DEFAULT_MODEL

        model = os.environ.get("DOCUMENT_PIPELINE_MODEL", DEFAULT_MODEL)
        print_estimate(estimate_folder(inbox, config, args.max_pages), model)
        return

    setup_logging(data_dir / "logs" / "pipeline.log", verbose=args.verbose)
    logger.info("Categorie: %s", ", ".join(config.names))
    mode = "lotti" if args.batch else "ai" if args.ai else "regole"
    result = run(data_dir, inbox, config, mode, args.max_pages, wait=args.attendi)
    summary = result.summary

    logger.info(
        "Fatto: %d elaborati (%d da completare), %d da controllare, "
        "%d duplicati, %d errori, %d correzioni lette.",
        summary["elaborati"], summary["da_completare"], summary["da_controllare"],
        summary["duplicati"], summary["errori"], result.corrections,
    )
    if args.batch and summary["in_attesa"]:
        logger.info("%d documenti nella inbox aspettano il lotto.", summary["in_attesa"])
    if result.usage is not None and result.usage.calls:
        usage = result.usage
        logger.info(
            "Token: %d in ingresso, %d scritti in cache, %d letti dalla cache, "
            "%d in uscita (%d documenti). Costo: %s.",
            usage.input, usage.cache_write, usage.cache_read, usage.output, usage.calls,
            format_cost(result.cost, result.model),
        )


if __name__ == "__main__":
    main()
