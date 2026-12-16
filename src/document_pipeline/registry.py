"""Registro dei documenti già elaborati."""

import json
from pathlib import Path


class Registry:
    """Tiene traccia dei documenti elaborati, salvandoli in un file JSON.

    Ogni documento è identificato dall'impronta (hash) del suo contenuto:
    due file identici hanno la stessa impronta, anche se hanno nomi diversi.
    """

    def __init__(self, path):
        self.path = Path(path)
        self.entries = {}
        if self.path.exists():
            self.entries = json.loads(self.path.read_text(encoding="utf-8"))

    def contains(self, file_hash):
        """True se il documento con questa impronta è già stato elaborato."""
        return file_hash in self.entries

    def add(self, file_hash, info):
        """Registra un documento elaborato con le sue informazioni."""
        self.entries[file_hash] = info

    def save(self):
        """Salva il registro su file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.entries, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
