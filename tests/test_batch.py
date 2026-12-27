"""Test dell'elaborazione a lotti, dei costi e della stima (con un client finto)."""

from types import SimpleNamespace

import pytest

from document_pipeline import batch
from document_pipeline.ai_classifier import AIClassifier, TokenUsage
from document_pipeline.batch import STATE_NAME, run_batch
from document_pipeline.costs import estimate_folder, usage_cost
from document_pipeline.registry import Registry

FATTURA = "Fattura n. 45 del 03/11/2026\nTotale: 366,00 EUR"
ANSWER = {
    "confidence": "alta", "reason": "fattura", "calculated_fields": [],
    "numero": "45", "data": "2026-11-03", "totale": 366.0,
}


def message(answer=ANSWER):
    """Una risposta del modello, come quelle che arrivano nei risultati di un lotto."""
    return SimpleNamespace(
        content=[SimpleNamespace(type="tool_use", name="fatture", input=answer)],
        usage=SimpleNamespace(
            input_tokens=300, output_tokens=330,
            cache_creation_input_tokens=0, cache_read_input_tokens=8000,
        ),
    )


class FakeBatches:
    """Il servizio dei lotti, finto: si decide a mano quando finisce e cosa risponde."""

    def __init__(self):
        self.sent = []
        self.ended = False
        self.outcomes = {}

    def create(self, requests):
        self.sent.append(requests)
        self.ended = False
        return SimpleNamespace(id=f"msgbatch_{len(self.sent)}")

    def retrieve(self, batch_id):
        processing = 0 if self.ended else len(self.sent[-1])
        return SimpleNamespace(
            processing_status="ended" if self.ended else "in_progress",
            request_counts=SimpleNamespace(processing=processing),
        )

    def results(self, batch_id):
        return [
            SimpleNamespace(custom_id=custom_id, result=outcome)
            for custom_id, outcome in self.outcomes.items()
        ]

    def finish(self, outcome_for=lambda request: None):
        """Chiude il lotto: ogni richiesta riceve l'esito scelto (di default riuscito)."""
        self.ended = True
        for request in self.sent[-1]:
            self.outcomes[request["custom_id"]] = outcome_for(request) or SimpleNamespace(
                type="succeeded", message=message(),
            )


@pytest.fixture
def setup(tmp_path, config):
    batches = FakeBatches()
    client = SimpleNamespace(messages=SimpleNamespace(batches=batches))
    classifier = AIClassifier(config, client=client, model="claude-haiku-5-5", long_cache=True)
    inbox, archive = tmp_path / "inbox", tmp_path / "archivio"
    inbox.mkdir()
    registry = Registry(tmp_path / "registro.json")

    def run(**kwargs):
        return run_batch(tmp_path, inbox, archive, registry, classifier, **kwargs)

    return SimpleNamespace(
        batches=batches, classifier=classifier, inbox=inbox, archive=archive,
        registry=registry, run=run, state=tmp_path / STATE_NAME,
    )


def test_invio_documenti_restano_nella_inbox(setup):
    (setup.inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    (setup.inbox / "copia.txt").write_text(FATTURA, encoding="utf-8")  # stesso contenuto

    summary = setup.run()

    assert summary["inviati"] == 1  # le due copie partono una volta sola
    assert setup.state.exists()
    assert sorted(p.name for p in setup.inbox.iterdir()) == ["copia.txt", "fattura.txt"]
    request = setup.batches.sent[0][0]
    assert len(request["custom_id"]) == 64  # l'impronta del documento
    assert request["params"]["system"][0]["cache_control"]["ttl"] == "1h"


def test_lotto_non_finito_niente_cambia(setup):
    (setup.inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    setup.run()

    summary = setup.run()

    assert len(setup.batches.sent) == 1  # nessun secondo invio
    assert summary["elaborati"] == 0 and summary["in_attesa"] == 1
    assert setup.state.exists()


def test_raccolta_archivia_e_conta_i_token(setup):
    (setup.inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    (setup.inbox / "copia.txt").write_text(FATTURA, encoding="utf-8")
    setup.run()
    setup.batches.finish()

    summary = setup.run()

    assert summary["elaborati"] == 1 and summary["duplicati"] == 1
    assert (setup.archive / "fatture" / "fattura.txt").exists() or \
        (setup.archive / "fatture" / "copia.txt").exists()
    assert not setup.state.exists()
    assert list(setup.inbox.iterdir()) == []
    assert setup.classifier.usage.calls == 1


def test_documento_arrivato_durante_il_lotto_parte_dopo(setup):
    (setup.inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    setup.run()
    (setup.inbox / "nuova.txt").write_text("Fattura n. 46\nTotale: 10,00 EUR", encoding="utf-8")
    setup.batches.finish()

    summary = setup.run()

    assert summary["elaborati"] == 1
    assert [p.name for p in setup.inbox.iterdir()] == ["nuova.txt"]
    assert len(setup.batches.sent) == 2  # la nuova è partita con un secondo lotto
    assert setup.state.exists()


def test_errore_temporaneo_riprova_errore_di_richiesta_in_revisione(setup):
    (setup.inbox / "a.txt").write_text(FATTURA, encoding="utf-8")
    (setup.inbox / "b.txt").write_text("Fattura n. 46\nTotale: 10,00 EUR", encoding="utf-8")
    setup.run()
    ids = [request["custom_id"] for request in setup.batches.sent[0]]

    def outcome(request):
        kind = "overloaded_error" if request["custom_id"] == ids[0] else "invalid_request_error"
        return SimpleNamespace(
            type="errored", error=SimpleNamespace(error=SimpleNamespace(type=kind)),
        )

    setup.batches.finish(outcome)
    summary = setup.run()

    assert summary["da_controllare"] == 1  # la richiesta non valida: inutile riprovare
    assert len(list(setup.inbox.iterdir())) == 1  # l'errore temporaneo riparte
    assert len(setup.batches.sent) == 2


def test_scaduto_riparte(setup):
    (setup.inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    setup.run()
    setup.batches.finish(lambda request: SimpleNamespace(type="expired"))

    setup.run()

    assert [p.name for p in setup.inbox.iterdir()] == ["fattura.txt"]
    assert len(setup.batches.sent) == 2


def test_attendi_aspetta_la_fine(setup, monkeypatch):
    (setup.inbox / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    monkeypatch.setattr(batch.time, "sleep", lambda seconds: setup.batches.finish())

    summary = setup.run(wait=True)

    assert summary["elaborati"] == 1 and summary["in_attesa"] == 0
    assert not setup.state.exists()


def test_file_illeggibile_subito_tra_gli_errori(setup):
    (setup.inbox / "rovinato.pdf").write_bytes(b"non un PDF")

    summary = setup.run()

    assert summary["errori"] == 1 and summary["inviati"] == 0
    assert not setup.state.exists()


# --- Costi e stima -----------------------------------------------------------------

def test_costo_dei_token():
    usage = TokenUsage(calls=1, input=1_000_000, cache_read=1_000_000, output=1_000_000)
    assert usage_cost(usage, "claude-haiku-5-5") == pytest.approx(0.10 + 0.01 + 0.50)
    assert usage_cost(usage, "claude-haiku-5-5", batch=True) == pytest.approx(0.305)
    assert usage_cost(usage, "modello-sconosciuto") is None


def test_stima_senza_toccare_i_file(tmp_path, config):
    from PIL import Image

    (tmp_path / "fattura.txt").write_text(FATTURA, encoding="utf-8")
    Image.new("RGB", (50, 50), "white").save(tmp_path / "foto.jpg", "JPEG")
    (tmp_path / "lettera.docx").write_bytes(b"...")

    estimate = estimate_folder(tmp_path, config)

    assert (estimate.texts, estimate.scans, estimate.unreadable) == (1, 1, 1)
    assert estimate.cost("claude-haiku-5-5", batch=True) < estimate.cost("claude-haiku-5-5")
    assert len(list(tmp_path.iterdir())) == 3  # nessun file spostato


def test_con_tanti_documenti_i_lotti_costano_quasi_la_meta():
    from document_pipeline.costs import Estimate

    # La cache da un'ora costa di più, ma si scrive una volta sola.
    estimate = Estimate(texts=10_000, prompt_tokens=8_400, input_tokens=10_000 * 300)
    ratio = estimate.cost("claude-haiku-5-5", batch=True) / estimate.cost("claude-haiku-5-5")
    assert 0.49 < ratio < 0.51
