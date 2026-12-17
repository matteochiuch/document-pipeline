"""Punto di avvio del programma."""

import argparse
from pathlib import Path

from document_pipeline.pipeline import process_inbox
from document_pipeline.registry import Registry


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="document-pipeline",
        description="Classifica e archivia i documenti della cartella inbox.",
    )
    parser.add_argument(
        "--data-dir", default="data",
        help="cartella dei dati (default: data)",
    )
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    inbox = data_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)

    registry = Registry(data_dir / "registro.json")
    summary = process_inbox(inbox, data_dir / "archive", registry)

    print(
        f"Fatto: {summary['elaborati']} elaborati, "
        f"{summary['da_controllare']} da controllare, "
        f"{summary['duplicati']} duplicati."
    )


if __name__ == "__main__":
    main()
