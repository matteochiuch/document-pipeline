"""Elementi condivisi dai test.

pytest legge questo file da solo: le fixture definite qui sono disponibili
in tutti i file di test, senza bisogno di importarle.
"""

import pytest

from document_pipeline.config import Config


@pytest.fixture
def config() -> Config:
    """Una configurazione di prova, indipendente dal file categorie.yaml."""
    return Config.model_validate({
        "categorie": [
            {
                "nome": "fatture",
                "descrizione": "fatture e ricevute",
                "parole_chiave": ["fattura", "totale", "iva"],
                "campi": [
                    {"nome": "numero", "tipo": "testo", "obbligatorio": True},
                    {"nome": "data", "tipo": "data"},
                    {"nome": "totale", "tipo": "importo", "obbligatorio": True},
                ],
            },
            {
                "nome": "cv",
                "descrizione": "curriculum vitae",
                "parole_chiave": ["curriculum", "competenze", "esperienza"],
                "campi": [
                    {"nome": "competenze", "tipo": "elenco"},
                ],
            },
            {
                "nome": "contratti",
                "descrizione": "contratti tra parti",
                "parole_chiave": ["contratto", "durata", "oggetto"],
            },
        ]
    })
