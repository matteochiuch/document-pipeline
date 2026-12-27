"""Punto di avvio del programma."""

import argparse
import logging
from pathlib import Path

from document_pipeline.classifier import RulesClassifier
from document_pipeline.config import ConfigError, load_config
from document_pipeline.corrections import apply_corrections
from document_pipeline.logging_config import setup_logging
from document_pipeline.pipeline import process_inbox
from document_pipeline.reader import DEFAULT_MAX_PAGES
from document_pipeline.registry import Registry
from document_pipeline.summary import SUMMARY_NAME, write_summary

logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="document-pipeline",
        description="Classifica e archivia i documenti della cartella inbox.",
    )
    parser.add_argument(
        "--data-dir", default="data",
        help="cartella dei dati (default: data)",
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
        "--max-pages", type=int, default=DEFAULT_MAX_PAGES,
        help=f"pagine di una scansione inviate al massimo al modello (default: {DEFAULT_MAX_PAGES})",
    )
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    setup_logging(data_dir / "logs" / "pipeline.log", verbose=args.verbose)

    try:
        config = load_config(args.config)
    except ConfigError as error:
        raise SystemExit(str(error))
    logger.info("Categorie: %s", ", ".join(config.names))
    rules = RulesClassifier(config)

    inbox = data_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)

    if args.ai:
        # L'import è qui dentro perché serve solo con --ai.
        from document_pipeline.ai_classifier import AIClassifier, load_api_key

        load_api_key()
        classifier = AIClassifier(config)
        cross_checker = rules
        logger.info("Classificatore: AI (%s)", classifier.model)
    else:
        classifier = rules
        cross_checker = None
        logger.info("Classificatore: regole")

    archive = data_dir / "archive"
    registry = Registry(data_dir / "registro.json")
    # Prima di tutto le correzioni dell'utente (Excel e documenti spostati),
    # altrimenti il nuovo Excel le cancellerebbe.
    corrections = apply_corrections(archive, registry, config, data_dir / "correzioni.jsonl")
    summary = process_inbox(
        inbox, archive, registry, classifier, cross_checker, args.max_pages
    )
    write_summary(registry, config, archive / SUMMARY_NAME)

    logger.info(
        "Fatto: %d elaborati (%d da completare), %d da controllare, "
        "%d duplicati, %d errori, %d correzioni lette.",
        summary["elaborati"], summary["da_completare"], summary["da_controllare"],
        summary["duplicati"], summary["errori"], corrections,
    )
    if args.ai:
        usage = classifier.usage
        logger.info(
            "Token: %d in ingresso, %d scritti in cache, %d letti dalla cache, "
            "%d in uscita (%d chiamate).",
            usage.input, usage.cache_write, usage.cache_read, usage.output, usage.calls,
        )


if __name__ == "__main__":
    main()
