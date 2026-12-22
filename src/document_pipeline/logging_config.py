"""Configurazione dei messaggi di log del programma."""

import logging
from pathlib import Path

CONSOLE_FORMAT = "%(levelname)-8s %(message)s"
FILE_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"

# Librerie esterne troppo "chiacchierone": di loro teniamo solo avvisi ed errori.
# Le versioni recenti di anthropic usano httpx2/httpcore2, quelle vecchie httpx/httpcore.
QUIET_LIBRARIES = ["httpx", "httpx2", "httpcore", "httpcore2"]


def setup_logging(log_file: Path, verbose: bool = False) -> None:
    """Configura il log su due canali: lo schermo e un file.

    A schermo compaiono i messaggi dal livello INFO in su (da DEBUG con
    verbose=True); nel file finiscono sempre tutti, compresi i DEBUG.
    """
    log_file.parent.mkdir(parents=True, exist_ok=True)

    console = logging.StreamHandler()
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(logging.Formatter(CONSOLE_FORMAT))

    file = logging.FileHandler(log_file, encoding="utf-8")
    file.setLevel(logging.DEBUG)
    file.setFormatter(logging.Formatter(FILE_FORMAT, datefmt="%Y-%m-%d %H:%M:%S"))

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.handlers.clear()
    root.addHandler(console)
    root.addHandler(file)

    for name in QUIET_LIBRARIES:
        logging.getLogger(name).setLevel(logging.WARNING)
