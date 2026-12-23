"""Test del confronto tra dati estratti e valori attesi."""

import pytest

from document_pipeline.extraction_check import (
    INVENTED, MISSED, WRONG, check_document, classify_field, normalize,
)


@pytest.mark.parametrize("expected, extracted", [
    ("Ufficio Facile S.r.l.", "ufficio facile srl"),   # maiuscole e punteggiatura
    (366.0, 366),                                      # stesso importo
    ("2026-11-03", "2026-11-03"),
    (["inglese", "spagnolo"], ["Spagnolo", "Inglese"]),  # l'ordine non conta
    (None, []),                                        # elenco vuoto = null
    ({"oppure": [980.0, None]}, None),                 # una delle risposte accettate
    ({"oppure": [980.0, None]}, 980),
])
def test_valori_considerati_giusti(expected, extracted):
    assert classify_field(expected, extracted) is None


@pytest.mark.parametrize("expected, extracted, kind", [
    (366.0, None, MISSED),
    (366.0, 336.0, WRONG),
    (None, "Mario Rossi", INVENTED),
    ({"oppure": [None, False]}, True, WRONG),
])
def test_tipi_di_errore(expected, extracted, kind):
    assert classify_field(expected, extracted) == kind


def test_vero_e_falso_non_diventano_numeri():
    assert normalize(True) != normalize(1)
    assert classify_field(1, True) == WRONG


def test_controlla_solo_i_campi_attesi():
    checked, errors = check_document(
        "fatture/x.txt",
        {"numero": "45", "totale": 366.0},
        {"numero": "45", "totale": None, "cliente": "inventato ma non controllato"},
    )
    assert checked == 2
    assert [(e.field, e.kind) for e in errors] == [("totale", MISSED)]
    assert str(errors[0]) == "fatture/x.txt · totale: atteso 366.0, ottenuto null"
