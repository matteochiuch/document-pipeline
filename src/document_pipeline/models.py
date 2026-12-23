"""Modelli dei dati usati dal programma."""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class Confidence(str, Enum):
    """Quanto è sicuro il classificatore della sua risposta."""

    ALTA = "alta"
    MEDIA = "media"
    BASSA = "bassa"


class ClassificationResult(BaseModel):
    """Il risultato della classificazione di un documento.

    La categoria è il nome di una delle categorie del file di configurazione.
    extracted contiene i dati estratti dal documento (vuoto se non ce ne sono),
    calculated i nomi dei campi calcolati dal modello invece che letti, e
    missing i nomi dei campi obbligatori che il documento non riporta;
    too_many_missing è True se ne manca più della metà.
    """

    category: str
    confidence: Confidence
    reason: str = Field(min_length=1, description="Breve motivazione della scelta")
    extracted: dict[str, Any] = {}
    calculated: list[str] = []
    missing: list[str] = []
    too_many_missing: bool = False

    @property
    def needs_review(self) -> bool:
        """True se il documento deve essere controllato da una persona:
        il classificatore non è sicuro, oppure mancano troppi dati obbligatori."""
        return self.confidence != Confidence.ALTA or self.too_many_missing

    @property
    def incomplete(self) -> bool:
        """True se mancano dati obbligatori: il documento va completato a mano."""
        return bool(self.missing)


class RegistryEntry(BaseModel):
    """Le informazioni salvate nel registro per ogni documento elaborato.

    folder è la cartella dell'archivio in cui è finito il documento: la sua
    categoria, oppure quella dei documenti da controllare.
    """

    file: str
    folder: str
    category: str
    confidence: Confidence
    reason: str
    extracted: dict[str, Any] = {}
    calculated: list[str] = []
    missing: list[str] = []
    processed_at: datetime
