"""Classificazione ed estrazione dei dati tramite un modello AI (API di Anthropic)."""

import base64
import logging
import os
from dataclasses import dataclass

import anthropic
from dotenv import load_dotenv
from pydantic import ValidationError

from document_pipeline.config import OTHER, Config, run_checks
from document_pipeline.models import ClassificationResult, Confidence
from document_pipeline.reader import MAX_TEXT_CHARS, Document, page_ranges

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-haiku-5-5"

# Oltre questa lunghezza il testo viene tagliato: per capire il tipo di
# documento bastano le prime pagine, e si risparmia.
MAX_CHARS = MAX_TEXT_CHARS

SYSTEM_PROMPT = """Sei un assistente che classifica documenti aziendali e ne estrae i dati.
Il documento può essere un testo, un PDF o un'immagine (una scansione o una
foto): in questi ultimi casi leggilo tu, facendo attenzione ai caratteri
poco chiari.
Per ogni categoria hai a disposizione uno strumento: usa lo strumento della
categoria a cui appartiene il documento. Le descrizioni degli strumenti
spiegano che tipo di documenti contiene ogni categoria.
Se il documento non rientra in nessuna categoria, usa lo strumento "altro".

Indica quanto sei sicuro della categoria:
- alta: il tipo di documento è chiaro;
- media: è probabile, ma qualche elemento fa pensare a un'altra categoria;
- bassa: sei incerto, il documento va controllato da una persona.
Non usare "alta" se hai dubbi sulla categoria: un documento controllato da
una persona costa poco, un documento archiviato nel posto sbagliato costa molto.

Importante: la confidenza riguarda SOLO il tipo di documento, non la
completezza dei dati. I dati mancanti li controlla il programma, non tu.
Esempio: un testo intitolato "Fattura n. 88" con un totale da pagare, ma
senza fornitore né data, è chiaramente una fattura: confidenza alta.

Nella motivazione spiega in una frase breve perché il documento appartiene a
quella categoria. Non elencare i dati mancanti.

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
    "reason": {
        "type": "string",
        "description": "Perché il documento appartiene a questa categoria, in una frase",
    },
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
        # Per ogni categoria, il modello Pydantic che controlla i dati estratti.
        self.data_models = {
            category.nome: category.data_model() for category in config.categorie
        }
        self.required = {
            category.nome: category.required_fields for category in config.categorie
        }
        self.checks = {
            category.nome: category.controlli for category in config.categorie
        }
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
        logger.error("Classificazione AI non riuscita: %s", error)
        logger.debug("Dettagli dell'errore", exc_info=True)
        return ClassificationResult(
            category=OTHER,
            confidence=Confidence.BASSA,
            reason=f"errore del classificatore AI: {type(error).__name__}",
        )

    def read_response(self, response) -> ClassificationResult:
        """Trasforma la risposta del modello in un ClassificationResult.

        Si usa sia per le risposte immediate sia per quelle dei lotti.
        """
        self.usage.add(getattr(response, "usage", None))
        try:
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
        except (StopIteration, ValidationError, ValueError) as error:
            # Se qualcosa va storto il documento non si perde: va in revisione.
            return self.failure(error)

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
        required = self.required[result.category]
        missing = [name for name in required if extracted.get(name) in (None, [])]
        return result.model_copy(update={
            "extracted": extracted,
            # Teniamo solo i nomi di campi che esistono davvero.
            "calculated": [name for name in calculated if name in extracted],
            "missing": missing,
            # Se manca più della metà dei dati obbligatori, il documento
            # è probabilmente inutile: lo decide una persona.
            "too_many_missing": len(missing) > len(required) / 2,
            # I controlli di coerenza (somme, ordine delle date) si fanno in
            # Python: non costano token. Se uno fallisce, revisione.
            "failed_checks": run_checks(self.checks[result.category], extracted),
        })
