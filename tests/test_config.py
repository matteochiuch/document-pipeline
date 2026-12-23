"""Test della configurazione delle categorie."""

import pytest
from pydantic import ValidationError

from document_pipeline.config import OTHER, Config, load_config


def test_il_file_di_default_si_carica():
    config = load_config("categorie.yaml")
    assert "fatture" in config.names
    assert OTHER in config.names


def test_altro_viene_aggiunta_da_sola(config):
    assert config.names[-1] == OTHER


def test_categorie_ripetute_sono_rifiutate():
    with pytest.raises(ValidationError, match="ripetute"):
        Config.model_validate({"categorie": [
            {"nome": "cv", "descrizione": "a"},
            {"nome": "cv", "descrizione": "b"},
        ]})


@pytest.mark.parametrize("nome", ["Fatture", "note spese", "ddt/trasporto", ""])
def test_nomi_non_validi_sono_rifiutati(nome):
    with pytest.raises(ValidationError):
        Config.model_validate({"categorie": [{"nome": nome, "descrizione": "x"}]})


def test_parole_chiave_in_minuscolo():
    config = Config.model_validate({"categorie": [
        {"nome": "cv", "descrizione": "x", "parole_chiave": ["Curriculum"]},
    ]})
    assert config.categorie[0].parole_chiave == ["curriculum"]
