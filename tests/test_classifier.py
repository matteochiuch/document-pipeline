"""Test del classificatore basato su parole chiave."""

import pytest

from document_pipeline.classifier import RulesClassifier
from document_pipeline.models import Confidence


@pytest.fixture
def classify(config):
    return RulesClassifier(config)


def test_fattura_riconosciuta_con_confidenza_alta(classify):
    result = classify("FATTURA N. 12 - Totale: 100,00 EUR")
    assert result.category == "fatture"
    assert result.confidence == Confidence.ALTA
    assert not result.needs_review


def test_testo_senza_parole_chiave_va_in_revisione(classify):
    result = classify("Ciao a tutti, ci vediamo lunedì")
    assert result.category == "altro"
    assert result.confidence == Confidence.BASSA
    assert result.needs_review


def test_una_sola_parola_chiave_da_confidenza_media(classify):
    result = classify("Allego il curriculum")
    assert result.category == "cv"
    assert result.confidence == Confidence.MEDIA
    assert result.needs_review


def test_maiuscole_e_minuscole_sono_equivalenti(classify):
    assert classify("CONTRATTO").category == classify("contratto").category


@pytest.mark.parametrize(
    "testo, categoria",
    [
        ("Fattura n. 3, totale 50 euro, IVA inclusa", "fatture"),
        ("Curriculum: esperienza in vendita, competenze digitali", "cv"),
        ("Contratto di affitto, durata 4 anni", "contratti"),
    ],
)
def test_categorie_principali(classify, testo, categoria):
    assert classify(testo).category == categoria


@pytest.mark.xfail(reason="limite noto: le regole si fanno ingannare dalle parole chiave")
def test_fattura_che_cita_durata_e_oggetto(classify):
    result = classify("La durata del progetto è oggetto della fattura")
    assert result.category == "fatture"
