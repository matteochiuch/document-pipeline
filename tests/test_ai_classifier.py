"""Test del classificatore AI, con un client finto: nessuna chiamata vera all'API."""

from types import SimpleNamespace

from document_pipeline.ai_classifier import AIClassifier
from document_pipeline.models import Category, Confidence


class FakeClient:
    """Imita il client di Anthropic: restituisce sempre la risposta preparata."""

    def __init__(self, answer: dict) -> None:
        self.calls = []
        block = SimpleNamespace(type="tool_use", input=answer)
        self.messages = SimpleNamespace(create=self._create)
        self._response = SimpleNamespace(content=[block])

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self._response


def test_risposta_valida_diventa_un_risultato():
    client = FakeClient({"category": "fatture", "confidence": "alta", "reason": "c'è l'IVA"})

    result = AIClassifier(client=client, model="modello-finto")("Fattura n. 1")

    assert result.category == Category.FATTURE
    assert result.confidence == Confidence.ALTA
    assert client.calls[0]["model"] == "modello-finto"
    assert client.calls[0]["messages"][0]["content"] == "Fattura n. 1"


def test_testo_lungo_viene_tagliato():
    client = FakeClient({"category": "altro", "confidence": "alta", "reason": "lungo"})

    AIClassifier(client=client, model="m")("a" * 50_000)

    assert len(client.calls[0]["messages"][0]["content"]) == 20_000


def test_risposta_non_valida_va_in_revisione():
    client = FakeClient({"category": "ricette", "confidence": "alta", "reason": "?"})

    result = AIClassifier(client=client, model="m")("testo qualsiasi")

    assert result.category == Category.ALTRO
    assert result.needs_review
    assert "ValidationError" in result.reason
