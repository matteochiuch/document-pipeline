"""Classificazione ed estrazione dei dati tramite un modello AI (API di Anthropic)."""

import base64
import logging
import os
from dataclasses import dataclass

import anthropic
from dotenv import load_dotenv

from document_pipeline.config import Config
from document_pipeline.extraction import (  # noqa: F401 - usati anche da altri moduli
    COMMON_PROPERTIES, SYSTEM_PROMPT, ResultParser, build_tools,
)
from document_pipeline.models import ClassificationResult
from document_pipeline.reader import MAX_TEXT_CHARS, Document, page_ranges

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-haiku-5-5"

# Oltre questa lunghezza il testo viene tagliato: per capire il tipo di
# documento bastano le prime pagine, e si risparmia.
MAX_CHARS = MAX_TEXT_CHARS


@dataclass
class TokenUsage:
    """I token usati, divisi per tipo: ogni tipo ha un prezzo diverso.

    input:       token in ingresso pagati a prezzo pieno
    cache_write: token scritti nella cache (poco più del prezzo pieno)
    cache_read:  token letti dalla cache (circa un decimo del prezzo pieno)
    output:      token in uscita (i più cari)
    """

    calls: int = 0
    input: int = 0
    cache_write: int = 0
    cache_read: int = 0
    output: int = 0

    def add(self, usage) -> None:
        """Aggiunge i token di una risposta dell'API."""
        if usage is None:
            return
        self.calls += 1
        self.input += usage.input_tokens
        self.cache_write += getattr(usage, "cache_creation_input_tokens", 0) or 0
        self.cache_read += getattr(usage, "cache_read_input_tokens", 0) or 0
        self.output += usage.output_tokens


# La richiesta che accompagna un documento passato come PDF o immagine.
ATTACHMENT_REQUEST = "Classifica il documento allegato ed estraine i dati."


def pages_note(document: Document) -> str:
    """Una riga che dice al modello quali pagine sta guardando, se non sono tutte."""
    if not document.partial:
        return ""
    return (
        f"Documento di {document.total_pages} pagine: ti mostro solo le pagine "
        f"{page_ranges(document.page_numbers)}."
    )


def message_content(document: str | Document) -> str | list[dict]:
    """Il contenuto del messaggio per il modello.

    Un documento con testo viene passato come testo (tagliato a MAX_CHARS).
    Una scansione o un'immagine viene allegata così com'è, in base64: è il
    modello a leggerla. Costa di più, circa 1.500 token per pagina. Se il
    modello vede solo alcune pagine di un documento lungo, glielo diciamo.
    """
    if isinstance(document, str):
        return document[:MAX_CHARS]
    note = pages_note(document)
    if document.has_text:
        text = document.text[:MAX_CHARS]
        return f"{note}\n\n{text}" if note else text
    block_type = "document" if document.media_type == "application/pdf" else "image"
    request = f"{note} {ATTACHMENT_REQUEST}" if note else ATTACHMENT_REQUEST
    return [
        {
            "type": block_type,
            "source": {
                "type": "base64",
                "media_type": document.media_type,
                "data": base64.standard_b64encode(document.data).decode("ascii"),
            },
        },
        {"type": "text", "text": request},
    ]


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
    Si usa come una funzione: AIClassifier(config)(documento) restituisce un
    ClassificationResult, quindi si può passare alla pipeline al posto
    delle regole. Il documento può essere un Document (testo, PDF o
    immagine) oppure semplicemente un testo. Per i lotti si usano le due
    metà separatamente: request() prepara la richiesta, read_response()
    legge la risposta.
    """

    def __init__(
        self, config: Config, client=None, model: str | None = None,
        long_cache: bool = False,
    ) -> None:
        # Se non riceve un client lo crea: la chiave viene letta dalla
        # variabile d'ambiente ANTHROPIC_API_KEY. Nei test si passa un client finto.
        self.client = client or anthropic.Anthropic()
        self.model = model or os.environ.get("DOCUMENT_PIPELINE_MODEL", DEFAULT_MODEL)
        self.tools = build_tools(config)
        # Controlli sulla risposta: categoria, dati, campi mancanti, coerenza.
        self.parser = ResultParser(config)
        # Istruzioni con un "segnalibro" per la cache: strumenti e istruzioni
        # sono uguali per ogni documento, quindi vengono memorizzati dall'API
        # e dalla seconda chiamata costano molto meno. Il documento, che
        # cambia ogni volta, viene dopo il segnalibro e non è memorizzato.
        # Con i lotti la cache dura un'ora invece di 5 minuti: le richieste
        # di un lotto possono essere elaborate a distanza di tempo.
        cache_control = {"type": "ephemeral", "ttl": "1h"} if long_cache else {"type": "ephemeral"}
        self.system = [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": cache_control}]
        # Contatori dei token usati, per misurare il costo.
        self.usage = TokenUsage()

    def request(self, document: str | Document) -> dict:
        """I parametri della richiesta all'API per un documento."""
        return {
            "model": self.model,
            "max_tokens": 2000,
            "system": self.system,
            "tools": self.tools,
            "tool_choice": {"type": "any"},  # obbligatorio usare uno strumento
            "messages": [{"role": "user", "content": message_content(document)}],
        }

    def __call__(self, document: str | Document) -> ClassificationResult:
        try:
            response = self.client.messages.create(**self.request(document))
        except anthropic.APIError as error:
            return self.failure(error)
        return self.read_response(response)

    def failure(self, error: Exception) -> ClassificationResult:
        """Il risultato quando qualcosa va storto: il documento va in revisione."""
        return self.parser.failure(error)

    def read_response(self, response) -> ClassificationResult:
        """Trasforma la risposta del modello in un ClassificationResult.

        Si usa sia per le risposte immediate sia per quelle dei lotti.
        """
        self.usage.add(getattr(response, "usage", None))
        tool_use = next((b for b in response.content if b.type == "tool_use"), None)
        if tool_use is None:
            return self.failure(ValueError("il modello non ha usato nessuno strumento"))
        return self.parser.parse(tool_use.name, tool_use.input)
