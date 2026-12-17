"""Modelli dei dati usati dal programma."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class Category(str, Enum):
    """Le categorie in cui può essere classificato un documento."""

    FATTURE = "fatture"
    CV = "cv"
    CONTRATTI = "contratti"
    ALTRO = "altro"


class Confidence(str, Enum):
    """Quanto è sicuro il classificatore della sua risposta."""

    ALTA = "alta"
    MEDIA = "media"
    BASSA = "bassa"


class ClassificationResult(BaseModel):
    """Il risultato della classificazione di un documento."""

    category: Category
    confidence: Confidence
    reason: str = Field(min_length=1, description="Breve motivazione della scelta")

    @property
    def needs_review(self) -> bool:
        """True se il documento deve essere controllato da una persona."""
        return self.confidence != Confidence.ALTA


class RegistryEntry(BaseModel):
    """Le informazioni salvate nel registro per ogni documento elaborato."""

    file: str
    category: Category
    confidence: Confidence
    reason: str
    processed_at: datetime
