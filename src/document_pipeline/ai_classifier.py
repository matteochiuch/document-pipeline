"""Classificazione ed estrazione dei dati tramite un modello AI (API di Anthropic)."""

import logging
import os

import anthropic
from dotenv import load_dotenv
from pydantic import ValidationError

from document_pipeline.config import OTHER, Config
from document_pipeline.models import ClassificationResult, Confidence

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-haiku-5-5"

# Oltre questa lunghezza il testo viene tagliato: per capire il tipo di
# documento bastano le prime pagine, e si risparmia.
MAX_CHARS = 20_000

SYSTEM_PROMPT = """Sei un assistente che classifica documenti aziendali e ne estrae i dati.
Per ogni categoria hai a disposizione uno strumento: usa lo strumento della
categoria a cui appartiene il documento. Le descrizioni degli strumenti
spiegano che tipo di documenti contiene ogni categoria.
Se il documento non rientra in nessuna categoria, usa lo strumento "altro".

Indica quanto sei sicuro della categoria:
- alta: il tipo di documento è chiaro;
- media: è probabile, ma qualche elemento fa pensare a un'altra categoria;
- bassa: sei incerto, il documento va controllato da una persona.
La confidenza riguarda SOLO la categoria. Un documento incompleto, a cui
mancano dati, ha comunque confidenza alta se il suo tipo è chiaro.
Non usare "alta" se hai dubbi sulla categoria: un documento controllato da
una persona costa poco, un documento archiviato nel posto sbagliato costa molto.

Nella motivazione spiega in una frase gli elementi su cui ti basi.

Compila poi gli altri campi dello strumento con i dati del documento:
- riporta i dati scritti nel documento, senza inventarli;
- puoi calcolare un dato con un'operazione aritmetica su numeri o date
  scritti nel documento (per esempio l'imponibile dal totale e dall'aliquota
  IVA); in quel caso elenca il nome del campo in calculated_fields;
- non dedurre mai un dato con un ragionamento che non parte da numeri o
  date scritti: se un dato non c'è e non si può calcolare, usa null;
- segui le eventuali indicazioni nella descrizione di ogni campo;
- scrivi le date nel formato AAAA-MM-GG;
- scrivi importi e numeri come numeri, senza simbolo di valuta e con il
  punto per i decimali (1.234,50 EUR diventa 1234.5)."""

# I campi presenti in ogni strumento, qualunque sia la categoria.
COMMON_PROPERTIES = {
    "confidence": {"type": "string", "enum": [c.value for c in Confidence]},
    "reason": {"type": "string", "description": "Motivazione in una frase"},
    "calculated_fields": {
        "type": "array",
        "items": {"type": "string"},
        "description": "Nomi dei campi calcolati invece che letti nel documento",
    },
}


def build_tools(config: Config) -> list[dict]:
    """Costruisce uno strumento per ogni categoria della configurazione.

    Il nome dello strumento è il nome della categoria: lo strumento che il
    modello sceglie è la sua classificazione. Oltre a confidenza e motivazione,
    ogni strumento contiene i campi da estrarre per quella categoria.
    """
    tools = []
    for category in config.categorie:
        properties = dict(COMMON_PROPERTIES)
        for field in category.campi:
            properties[field.nome] = field.json_schema()
        tools.append({
            "name": category.nome,
            "description": category.descrizione,
            "input_schema": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
            },
        })
    return tools


def load_api_key() -> None:
    """Legge il file .env e controlla che la chiave API sia presente.

    Se la chiave manca, termina il programma con un messaggio chiaro.
    """
    load_dotenv()
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key or key == "inserisci-qui-la-tua-chiave":
        raise SystemExit(
            "Chiave API mancante: copia .env.example in .env e inserisci la tua chiave."
        )


class AIClassifier:
    """Classificatore che chiede la risposta a un modello di Anthropic.

    Con una sola chiamata classifica il documento ed estrae i suoi dati.
    Si usa come una funzione: AIClassifier(config)(testo) restituisce un
    ClassificationResult, quindi si può passare alla pipeline al posto
    delle regole.
    """

    def __init__(self, config: Config, client=None, model: str | None = None) -> None:
        # Se non riceve un client lo crea: la chiave viene letta dalla
        # variabile d'ambiente ANTHROPIC_API_KEY. Nei test si passa un client finto.
        self.client = client or anthropic.Anthropic()
        self.model = model or os.environ.get("DOCUMENT_PIPELINE_MODEL", DEFAULT_MODEL)
        self.tools = build_tools(config)
        # Per ogni categoria, il modello Pydantic che controlla i dati estratti.
        self.data_models = {
            category.nome: category.data_model() for category in config.categorie
        }
        self.required = {
            category.nome: category.required_fields for category in config.categorie
        }
        # Contatori dei token usati, per stimare il costo.
        self.input_tokens = 0
        self.output_tokens = 0

    def __call__(self, text: str) -> ClassificationResult:
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=2000,
                temperature=0,  # risposte il più possibile stabili
                system=SYSTEM_PROMPT,
                tools=self.tools,
                tool_choice={"type": "any"},  # obbligatorio usare uno strumento
                messages=[{"role": "user", "content": text[:MAX_CHARS]}],
            )
            usage = getattr(response, "usage", None)
            if usage is not None:
                self.input_tokens += usage.input_tokens
                self.output_tokens += usage.output_tokens

            tool_use = next(b for b in response.content if b.type == "tool_use")
            if tool_use.name not in self.data_models:
                raise ValueError(f"categoria sconosciuta: {tool_use.name}")
            answer = dict(tool_use.input)
            calculated = answer.pop("calculated_fields", None) or []
            result = ClassificationResult(
                category=tool_use.name,
                confidence=answer.pop("confidence", None),
                reason=answer.pop("reason", None),
            )
        except (anthropic.APIError, StopIteration, ValidationError, ValueError) as error:
            # Se qualcosa va storto il documento non si perde: va in revisione.
            logger.error("Classificazione AI non riuscita: %s", error)
            logger.debug("Dettagli dell'errore", exc_info=True)
            return ClassificationResult(
                category=OTHER,
                confidence=Confidence.BASSA,
                reason=f"errore del classificatore AI: {type(error).__name__}",
            )

        # La categoria è valida: ora controlliamo i dati estratti.
        try:
            data = self.data_models[result.category].model_validate(answer)
        except ValidationError as error:
            # La categoria resta, ma i dati non sono affidabili: revisione.
            logger.error("Dati estratti non validi: %s", error)
            return result.model_copy(update={
                "confidence": Confidence.BASSA,
                "reason": f"{result.reason} (dati estratti non validi)",
            })
        extracted = data.model_dump(mode="json")
        return result.model_copy(update={
            "extracted": extracted,
            # Teniamo solo i nomi di campi che esistono davvero.
            "calculated": [name for name in calculated if name in extracted],
            "missing": [
                name for name in self.required[result.category]
                if extracted.get(name) in (None, [])
            ],
        })
