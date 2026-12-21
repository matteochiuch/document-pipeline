"""Test del classificatore basato su parole chiave."""

import pytest

from document_pipeline.classifier import classify
from document_pipeline.models import Category, Confidence


def test_fattura_riconosciuta_con_confidenza_alta():
    result = classify("FATTURA N. 12 - Totale: 100,00 EUR")
    assert result.category == Category.FATTURE
    assert result.confidence == Confidence.ALTA
    assert not result.needs_review


def test_testo_senza_parole_chiave_va_in_revisione():
    result = classify("Ciao a tutti, ci vediamo lunedì")
    assert result.category == Category.ALTRO
    assert result.confidence == Confidence.BASSA
    assert result.needs_review


def test_una_sola_parola_chiave_da_confidenza_media():
    result = classify("Allego il curriculum")
    assert result.category == Category.CV
    assert result.confidence == Confidence.MEDIA
    assert result.needs_review


def test_maiuscole_e_minuscole_sono_equivalenti():
    assert classify("CONTRATTO").category == classify("contratto").category


@pytest.mark.parametrize(
    "testo, categoria",
    [
        ("Fattura n. 3, totale 50 euro, IVA inclusa", Category.FATTURE),
        ("Curriculum: esperienza in vendita, competenze digitali", Category.CV),
        ("Contratto di affitto, durata 4 anni", Category.CONTRATTI),
    ],
)
def test_categorie_principali(testo, categoria):
    assert classify(testo).category == categoria


@pytest.mark.xfail(reason="limite noto: le regole si fanno ingannare dalle parole chiave")
def test_fattura_che_cita_durata_e_oggetto():
    result = classify("La durata del progetto è oggetto della fattura")
    assert result.category == Category.FATTURE
