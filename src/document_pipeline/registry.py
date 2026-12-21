"""Registro dei documenti già elaborati."""

import json
import logging
from pathlib import Path

from document_pipeline.models import RegistryEntry

logger = logging.getLogger(__name__)


class Registry:
    """Tiene traccia dei documenti elaborati, salvandoli in un file JSON.

    Ogni documento è identificato dall'impronta (hash) del suo contenuto:
    due file identici hanno la stessa impronta, anche se hanno nomi diversi.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.entries: dict[str, RegistryEntry] = {}
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.entries = {
                file_hash: RegistryEntry.model_validate(data)
                for file_hash, data in raw.items()
            }
        logger.debug("Registro caricato da %s: %d documenti", self.path, len(self.entries))

    def contains(self, file_hash: str) -> bool:
        """True se il documento con questa impronta è già stato elaborato."""
        return file_hash in self.entries

    def add(self, file_hash: str, entry: RegistryEntry) -> None:
        """Registra un documento elaborato."""
        self.entries[file_hash] = entry

    def save(self) -> None:
        """Salva il registro su file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            file_hash: entry.model_dump(mode="json")
            for file_hash, entry in self.entries.items()
        }
        self.path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.debug("Registro salvato: %d documenti", len(self.entries))
