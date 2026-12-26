"""Test dei controlli di coerenza sui dati estratti."""

from types import SimpleNamespace

import pytest

from document_pipeline.ai_classifier import AIClassifier
from document_pipeline.config import Config, ConfigError, load_config, run_checks
from document_pipeline.evaluate import check_dataset
from document_pipeline.models import ClassificationResult, Confidence


def fatture(controlli: list[dict]) -> dict:
    """Una configurazione con una sola categoria e i controlli indicati."""
    return {"categorie": [{
        "nome": "fatture",
        "descrizione": "fatture",
        "campi": [
            {"nome": "numero", "tipo": "testo", "obbligatorio": True},
            {"nome": "imponibile", "tipo": "importo"},
            {"nome": "iva", "tipo": "importo"},
            {"nome": "totale", "tipo": "importo", "obbligatorio": True},
            {"nome": "data", "tipo": "data"},
            {"nome": "scadenza", "tipo": "data"},
        ],
        "controlli": controlli,
    }]}


SOMMA = {"tipo": "somma", "campi": ["imponibile", "iva"], "uguale_a": "totale"}
DATE = {"tipo": "date_in_ordine", "prima": "data", "dopo": "scadenza"}


def checks_of(controlli: list[dict]) -> list:
    return Config.model_validate(fatture(controlli)).get("fatture").controlli


# --- La somma -----------------------------------------------------------------

def test_somma_giusta_superata():
    data = {"imponibile": 340.0, "iva": 74.8, "totale": 414.8}
    assert run_checks(checks_of([SOMMA]), data) == []


def test_somma_sbagliata_spiegata():
    data = {"imponibile": 1000.0, "iva": 220.0, "totale": 1250.0}
    assert run_checks(checks_of([SOMMA]), data) == [
        "imponibile + iva (1000.00 + 220.00 = 1220.00) diverso da totale (1250.00)"
    ]


def test_somma_tollera_un_centesimo():
    # L'IVA arrotondata al centesimo può far "sbagliare" la somma di 0,01.
    data = {"imponibile": 33.33, "iva": 7.33, "totale": 40.67}
    assert run_checks(checks_of([SOMMA]), data) == []
    data["totale"] = 40.68
    assert len(run_checks(checks_of([SOMMA]), data)) == 1


def test_controllo_saltato_se_manca_un_campo():
    data = {"imponibile": 1000.0, "iva": None, "totale": 1250.0}
    assert run_checks(checks_of([SOMMA]), data) == []


# --- L'ordine delle date ------------------------------------------------------

def test_date_in_ordine_superato_anche_se_uguali():
    checks = checks_of([DATE])
    assert run_checks(checks, {"data": "2026-12-01", "scadenza": "2026-12-31"}) == []
    assert run_checks(checks, {"data": "2026-12-01", "scadenza": "2026-12-01"}) == []


def test_date_invertite_spiegate():
    data = {"data": "2026-12-31", "scadenza": "2026-01-31"}
    assert run_checks(checks_of([DATE]), data) == [
        "data (2026-12-31) viene dopo scadenza (2026-01-31)"
    ]


# --- I controlli scritti male nel file ---------------------------------------

@pytest.mark.parametrize("controllo, messaggio", [
    ({**SOMMA, "uguale_a": "totalone"}, "usa il campo 'totalone', che non esiste"),
    ({**SOMMA, "campi": ["numero", "iva"]}, "è di tipo testo: serve importo oppure numero"),
    ({**DATE, "prima": "totale"}, "è di tipo importo: serve data"),
    ({**SOMMA, "campi": ["iva"]}, "servono almeno due campi"),
    ({"tipo": "media", "campi": ["iva"]}, "tipo di controllo non ammesso"),
    ({"campi": ["iva"]}, "manca il tipo del controllo"),
])
def test_controlli_sbagliati_spiegati(tmp_path, controllo, messaggio):
    import yaml

    path = tmp_path / "categorie.yaml"
    path.write_text(yaml.safe_dump(fatture([controllo])), encoding="utf-8")

    with pytest.raises(ConfigError) as error:
        load_config(path)

    assert "categoria 'fatture'" in str(error.value)
    assert messaggio in str(error.value)


def test_i_controlli_del_file_di_default_sono_validi():
    config = load_config("categorie.yaml")
    assert config.get("fatture").controlli


# --- Il controllo fallito manda in revisione --------------------------------

def test_controllo_fallito_va_in_revisione():
    result = ClassificationResult(
        category="fatture", confidence=Confidence.ALTA, reason="fattura",
        failed_checks=["imponibile + iva (…) diverso da totale (…)"],
    )
    assert result.needs_review
    assert result.review_reason == "imponibile + iva (…) diverso da totale (…)"


def test_il_classificatore_ai_esegue_i_controlli():
    config = Config.model_validate(fatture([SOMMA]))
    answer = {
        "confidence": "alta", "reason": "fattura", "calculated_fields": [],
        "numero": "1", "imponibile": 1000.0, "iva": 220.0, "totale": 1250.0,
        "data": None, "scadenza": None,
    }
    block = SimpleNamespace(type="tool_use", name="fatture", input=answer)
    response = SimpleNamespace(content=[block], usage=None)
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: response))

    result = AIClassifier(config, client=client, model="m")("Fattura n. 1")

    assert result.category == "fatture"
    assert result.confidence == Confidence.ALTA  # la categoria resta sicura
    assert result.needs_review                   # ma i conti no
    assert "diverso da totale" in result.failed_checks[0]


# --- Il set di prova deve esistere ------------------------------------------

def test_set_di_prova_inesistente(tmp_path):
    with pytest.raises(SystemExit, match="non esiste"):
        check_dataset(tmp_path / "manca", ["fatture"])


def test_set_di_prova_senza_documenti(tmp_path):
    (tmp_path / "fatture").mkdir()
    with pytest.raises(SystemExit, match="Nessun documento"):
        check_dataset(tmp_path, ["fatture"])


# --- Pipeline ed Excel --------------------------------------------------------

def test_pipeline_ed_excel_mostrano_il_controllo_fallito(tmp_path, caplog):
    from document_pipeline.pipeline import REVIEW_FOLDER, process_inbox
    from document_pipeline.registry import Registry
    from document_pipeline.summary import build_summary

    config = Config.model_validate(fatture([SOMMA]))
    failure = "imponibile + iva (1000.00 + 220.00 = 1220.00) diverso da totale (1250.00)"

    def classifier(text: str) -> ClassificationResult:
        return ClassificationResult(
            category="fatture", confidence=Confidence.ALTA, reason="fattura",
            failed_checks=[failure],
        )

    inbox, archive = tmp_path / "inbox", tmp_path / "archivio"
    inbox.mkdir()
    (inbox / "fattura.txt").write_text("Fattura n. 1", encoding="utf-8")
    registry = Registry(tmp_path / "registro.json")

    with caplog.at_level("WARNING"):
        summary = process_inbox(inbox, archive, registry, classifier)

    assert summary["da_controllare"] == 1
    assert (archive / REVIEW_FOLDER / "fattura.txt").exists()
    assert failure in caplog.text

    sheet = build_summary(registry, config)[REVIEW_FOLDER]
    headers = [cell.value for cell in sheet[1]]
    column = headers.index("Controlli non superati") + 1
    assert sheet.cell(row=2, column=column).value == failure
