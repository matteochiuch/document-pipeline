"""Punto di avvio del programma."""

import argparse
import logging
from pathlib import Path

from document_pipeline.logging_config import setup_logging
from document_pipeline.pipeline import process_inbox
from document_pipeline.registry import Registry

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
        "-v", "--verbose", action="store_true",
        help="mostra a schermo anche i messaggi di dettaglio (DEBUG)",
    )
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    setup_logging(data_dir / "logs" / "pipeline.log", verbose=args.verbose)

    inbox = data_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)

    registry = Registry(data_dir / "registro.json")
    summary = process_inbox(inbox, data_dir / "archive", registry)

    logger.info(
        "Fatto: %d elaborati, %d da controllare, %d duplicati, %d errori.",
        summary["elaborati"], summary["da_controllare"],
        summary["duplicati"], summary["errori"],
    )


if __name__ == "__main__":
    main()
