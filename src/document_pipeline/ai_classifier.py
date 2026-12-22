"""Classificazione dei documenti tramite un modello AI (API di Anthropic)."""

import logging
import os

import anthropic
from dotenv import load_dotenv
from pydantic import ValidationError

from document_pipeline.models import Category, ClassificationResult, Confidence

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-haiku-5-5"

# Oltre questa lunghezza il testo viene tagliato: per capire il tipo di
# documento bastano le prime pagine, e si risparmia.
MAX_CHARS = 20_000

SYSTEM_PROMPT = """Sei un assistente che classifica documenti aziendali.
Le categorie possibili sono:
- fatture: fatture, note di credito, ricevute fiscali, in qualunque lingua;
- cv: curriculum, resume, candidature che descrivono il profilo di una persona;
- contratti: contratti e accordi tra parti, anche se citano fatture o importi;
- altro: tutto il resto (mail, appunti, promemoria, newsletter...).

Indica anche quanto sei sicuro:
- alta: il tipo di documento è chiaro;
- media: è probabile, ma qualche elemento fa pensare ad altro;
- bassa: sei incerto, il documento va controllato da una persona.
Non usare "alta" se hai dubbi: un documento controllato da una persona
costa poco, un documento archiviato nel posto sbagliato costa molto.

Nella motivazione spiega in una frase gli elementi su cui ti basi."""

# Lo "strumento" che il modello deve usare per rispondere: il suo schema
# obbliga la risposta ad avere esattamente questi campi e questi valori.
TOOL = {
    "name": "registra_classificazione",
    "description": "Registra la classificazione del documento.",
    "input_schema": {
        "type": "object",
        "properties": {
            "category": {"type": "string", "enum": [c.value for c in Category]},
            "confidence": {"type": "string", "enum": [c.value for c in Confidence]},
            "reason": {"type": "string", "description": "Motivazione in una frase"},
        },
        "required": ["category", "confidence", "reason"],
    },
}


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

    Si usa come una funzione: AIClassifier()(testo) restituisce un
    ClassificationResult, quindi si può passare alla pipeline al posto
    delle regole.
    """

    def __init__(self, client=None, model: str | None = None) -> None:
        # Se non riceve un client lo crea: la chiave viene letta dalla
        # variabile d'ambiente ANTHROPIC_API_KEY. Nei test si passa un client finto.
        self.client = client or anthropic.Anthropic()
        self.model = model or os.environ.get("DOCUMENT_PIPELINE_MODEL", DEFAULT_MODEL)
        # Contatori dei token usati, per stimare il costo.
        self.input_tokens = 0
        self.output_tokens = 0

    def __call__(self, text: str) -> ClassificationResult:
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=300,
                system=SYSTEM_PROMPT,
                tools=[TOOL],
                tool_choice={"type": "tool", "name": TOOL["name"]},
                messages=[{"role": "user", "content": text[:MAX_CHARS]}],
            )
            usage = getattr(response, "usage", None)
            if usage is not None:
                self.input_tokens += usage.input_tokens
                self.output_tokens += usage.output_tokens
            tool_use = next(b for b in response.content if b.type == "tool_use")
            return ClassificationResult.model_validate(tool_use.input)
        except (anthropic.APIError, StopIteration, ValidationError) as error:
            # Se qualcosa va storto il documento non si perde: va in revisione.
            logger.error("Classificazione AI non riuscita: %s", error)
            logger.debug("Dettagli dell'errore", exc_info=True)
            return ClassificationResult(
                category=Category.ALTRO,
                confidence=Confidence.BASSA,
                reason=f"errore del classificatore AI: {type(error).__name__}",
            )
