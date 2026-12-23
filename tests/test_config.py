"""Test della configurazione delle categorie."""

import pytest
from pydantic import ValidationError

from document_pipeline.config import OTHER, Config, ConfigError, load_config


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


def test_i_campi_del_file_di_default_sono_validi():
    config = load_config("categorie.yaml")
    assert "totale" in [field.nome for field in config.get("fatture").campi]


@pytest.mark.parametrize("nome", ["confidence", "reason", "calculated_fields"])
def test_nomi_di_campo_riservati_sono_rifiutati(nome):
    with pytest.raises(ValidationError, match="riservato"):
        Config.model_validate({"categorie": [
            {"nome": "x", "descrizione": "x", "campi": [{"nome": nome, "tipo": "testo"}]},
        ]})


def test_tipo_di_campo_sconosciuto_rifiutato():
    with pytest.raises(ValidationError):
        Config.model_validate({"categorie": [
            {"nome": "x", "descrizione": "x", "campi": [{"nome": "a", "tipo": "colore"}]},
        ]})


def test_campi_ripetuti_sono_rifiutati():
    with pytest.raises(ValidationError, match="ripetuti"):
        Config.model_validate({"categorie": [
            {"nome": "x", "descrizione": "x", "campi": [
                {"nome": "a", "tipo": "testo"}, {"nome": "a", "tipo": "data"},
            ]},
        ]})


def test_il_modello_dei_dati_controlla_i_tipi(config):
    model = config.get("fatture").data_model()

    data = model.model_validate({"numero": "45", "data": "2026-11-03", "totale": 366})
    assert data.model_dump(mode="json") == {
        "numero": "45", "data": "2026-11-03", "totale": 366.0,
    }
    assert model.model_validate({}).model_dump() == {
        "numero": None, "data": None, "totale": None,
    }
    with pytest.raises(ValidationError):
        model.model_validate({"data": "3 novembre"})


def test_campi_obbligatori(config):
    assert config.get("fatture").required_fields == ["numero", "totale"]
    assert config.get("cv").required_fields == []


def test_errori_spiegati_con_la_posizione(tmp_path):
    path = tmp_path / "categorie.yaml"
    path.write_text(
        "categorie:\n"
        "  - nome: fatture\n"
        "    descrizione: x\n"
        "    campi:\n"
        "      - {nome: totale, tipo: euro}\n"
        "  - nome: Note Spese\n"
        "    descrizione: y\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as error:
        load_config(path)

    message = str(error.value)
    assert "categoria 'fatture', campo 'totale', tipo: valore non ammesso" in message
    assert "categoria 'Note Spese', nome: usa solo lettere minuscole" in message


def test_file_mancante_o_non_yaml(tmp_path):
    with pytest.raises(ConfigError, match="non esiste"):
        load_config(tmp_path / "manca.yaml")

    broken = tmp_path / "rotto.yaml"
    broken.write_text("categorie:\n  - nome: a\n   descrizione: x\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="non è un file YAML valido"):
        load_config(broken)
