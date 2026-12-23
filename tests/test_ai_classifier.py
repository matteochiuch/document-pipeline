"""Test del classificatore AI, con un client finto: nessuna chiamata vera all'API."""

from types import SimpleNamespace

from document_pipeline.ai_classifier import AIClassifier, build_tools
from document_pipeline.models import Confidence


class FakeClient:
    """Imita il client di Anthropic: restituisce sempre la risposta preparata."""

    def __init__(self, tool: str, answer: dict) -> None:
        self.calls = []
        block = SimpleNamespace(type="tool_use", name=tool, input=answer)
        self.messages = SimpleNamespace(create=self._create)
        self._response = SimpleNamespace(content=[block])

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self._response


def test_uno_strumento_per_categoria(config):
    names = [tool["name"] for tool in build_tools(config)]
    assert names == ["fatture", "cv", "contratti", "altro"]


def test_lo_strumento_scelto_e_la_categoria(config):
    client = FakeClient("fatture", {"confidence": "alta", "reason": "c'è l'IVA"})

    result = AIClassifier(config, client=client, model="modello-finto")("Fattura n. 1")

    assert result.category == "fatture"
    assert result.confidence == Confidence.ALTA
    assert client.calls[0]["model"] == "modello-finto"
    assert client.calls[0]["messages"][0]["content"] == "Fattura n. 1"


def test_testo_lungo_viene_tagliato(config):
    client = FakeClient("altro", {"confidence": "alta", "reason": "lungo"})

    AIClassifier(config, client=client, model="m")("a" * 50_000)

    assert len(client.calls[0]["messages"][0]["content"]) == 20_000


def test_categoria_sconosciuta_va_in_revisione(config):
    client = FakeClient("ricette", {"confidence": "alta", "reason": "?"})

    result = AIClassifier(config, client=client, model="m")("testo qualsiasi")

    assert result.category == "altro"
    assert result.needs_review
    assert "ValueError" in result.reason


def test_risposta_non_valida_va_in_revisione(config):
    client = FakeClient("cv", {"confidence": "altissima", "reason": "?"})

    result = AIClassifier(config, client=client, model="m")("testo qualsiasi")

    assert result.needs_review
    assert "ValidationError" in result.reason


def test_gli_strumenti_contengono_i_campi(config):
    tool = build_tools(config)[0]
    assert list(tool["input_schema"]["properties"]) == [
        "confidence", "reason", "calculated_fields", "numero", "data", "totale",
    ]


def test_temperatura_zero(config):
    client = FakeClient("altro", {"confidence": "alta", "reason": "x"})
    AIClassifier(config, client=client, model="m")("testo")
    assert client.calls[0]["temperature"] == 0


def test_dati_estratti_insieme_alla_categoria(config):
    client = FakeClient("fatture", {
        "confidence": "alta", "reason": "c'è l'IVA",
        "numero": "45", "data": "2026-11-03", "totale": 366,
    })

    result = AIClassifier(config, client=client, model="m")("Fattura n. 45")

    assert result.category == "fatture"
    assert result.extracted == {"numero": "45", "data": "2026-11-03", "totale": 366.0}
    assert not result.incomplete


def test_dati_non_validi_mandano_in_revisione(config):
    client = FakeClient("fatture", {
        "confidence": "alta", "reason": "c'è l'IVA",
        "numero": "45", "data": "il 3 novembre", "totale": 366,
    })

    result = AIClassifier(config, client=client, model="m")("Fattura n. 45")

    assert result.category == "fatture"
    assert result.needs_review
    assert result.extracted == {}
    assert "dati estratti non validi" in result.reason


def test_campi_calcolati_dichiarati(config):
    client = FakeClient("fatture", {
        "confidence": "alta", "reason": "x",
        "calculated_fields": ["totale", "campo_inventato"],
        "numero": "45", "data": None, "totale": 366,
    })

    result = AIClassifier(config, client=client, model="m")("Fattura n. 45")

    assert result.calculated == ["totale"]


def test_campi_obbligatori_mancanti(config):
    client = FakeClient("fatture", {
        "confidence": "alta", "reason": "x",
        "numero": None, "data": None, "totale": 366,
    })

    result = AIClassifier(config, client=client, model="m")("Fattura")

    assert not result.needs_review
    assert result.incomplete
    assert result.missing == ["numero"]
