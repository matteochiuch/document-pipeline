"""Confronto tra i dati estratti e i valori attesi del set di prova.

Accanto a un documento del set di prova può esserci un file con i valori
attesi: per fattura_ufficio.txt è fattura_ufficio.atteso.json. Contiene
solo i campi da controllare; un campo assente non viene controllato.
Un valore può essere scritto come {"oppure": [...]} se più risposte
sono accettabili (per esempio un dato calcolato oppure null).
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

# I tre tipi di errore, dal meno al più grave.
MISSED = "mancato"      # il dato c'era, il modello ha messo null
WRONG = "sbagliato"     # il dato c'era, il modello ne ha messo un altro
INVENTED = "inventato"  # il dato non c'era, il modello ne ha messo uno


def expected_path(document: Path) -> Path:
    """Il file dei valori attesi di un documento."""
    return document.with_name(document.stem + ".atteso.json")


def load_expected(document: Path) -> dict | None:
    """Legge i valori attesi di un documento, oppure None se non ci sono."""
    path = expected_path(document)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def normalize(value):
    """Porta un valore a una forma confrontabile.

    Testi: minuscole, senza punteggiatura e spazi doppi ("S.r.l." = "srl").
    Numeri: arrotondati al centesimo. Elenchi: elementi normalizzati e
    ordinati, così l'ordine non conta. Un elenco vuoto vale come null.
    """
    if value is None or value == []:
        return None
    if isinstance(value, bool):
        # Va prima dei numeri, e diventa una coppia: in Python True == 1,
        # quindi senza questo accorgimento "sì" e il numero 1 sarebbero uguali.
        return ("si_no", value)
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    if isinstance(value, str):
        text = re.sub(r"[^\w\s]", "", value.lower())
        return " ".join(text.split())
    if isinstance(value, list):
        return sorted(normalize(item) for item in value)
    return value


def alternatives(expected) -> list:
    """Le risposte accettabili per un campo."""
    if isinstance(expected, dict) and "oppure" in expected:
        return expected["oppure"]
    return [expected]


def classify_field(expected, extracted) -> str | None:
    """Restituisce None se il valore estratto è giusto, altrimenti il tipo di errore."""
    accepted = [normalize(value) for value in alternatives(expected)]
    got = normalize(extracted)
    if got in accepted:
        return None
    if got is None:
        return MISSED
    if all(value is None for value in accepted):
        return INVENTED
    return WRONG


def show(value) -> str:
    """Un valore scritto in modo leggibile nel rapporto (null invece di None)."""
    return "null" if value is None else str(value)


@dataclass
class FieldError:
    """Un errore di estrazione su un campo di un documento."""

    document: str
    field: str
    kind: str
    expected: object
    extracted: object

    def __str__(self) -> str:
        shown = " oppure ".join(show(value) for value in alternatives(self.expected))
        return (
            f"{self.document} · {self.field}: atteso {shown}, "
            f"ottenuto {show(self.extracted)}"
        )


def check_document(name: str, expected: dict, extracted: dict) -> tuple[int, list[FieldError]]:
    """Confronta i campi di un documento. Restituisce campi controllati ed errori."""
    errors = []
    for field, value in expected.items():
        kind = classify_field(value, extracted.get(field))
        if kind is not None:
            errors.append(FieldError(name, field, kind, value, extracted.get(field)))
    return len(expected), errors
