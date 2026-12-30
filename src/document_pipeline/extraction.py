"""Regole di estrazione e lettura delle risposte del modello.

Questo modulo non usa l'SDK di Anthropic: serve sia al classificatore AI
(che chiama l'API) sia alla modalità skill (dove a leggere i documenti è
Claude stesso, con il piano dell'utente). In entrambi i casi la risposta ha
la stessa forma: la categoria scelta e un dizionario con confidenza,
motivazione, campi calcolati e dati estratti.
"""

import logging

from pydantic import ValidationError

from document_pipeline.config import OTHER, Config, run_checks
from document_pipeline.models import ClassificationResult, Confidence

logger = logging.getLogger(__name__)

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


class ResultParser:
    """Trasforma la risposta del modello in un ClassificationResult.

    Controlla la categoria e i dati con i modelli Pydantic della
    configurazione, calcola i dati obbligatori mancanti ed esegue i
    controlli di coerenza.
    """

    def __init__(self, config: Config) -> None:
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

    @staticmethod
    def failure(error: Exception) -> ClassificationResult:
        """Il risultato quando qualcosa va storto: il documento va in revisione."""
        logger.error("Classificazione AI non riuscita: %s", error)
        logger.debug("Dettagli dell'errore", exc_info=True)
        return ClassificationResult(
            category=OTHER,
            confidence=Confidence.BASSA,
            reason=f"errore del classificatore AI: {type(error).__name__}"
                   + (f" ({error})" if str(error) else ""),
        )

    def parse(self, category: str, answer: dict) -> ClassificationResult:
        """Legge una risposta: la categoria scelta e i valori compilati."""
        try:
            if category not in self.data_models:
                raise ValueError(f"categoria sconosciuta: {category}")
            answer = dict(answer)
            calculated = answer.pop("calculated_fields", None) or []
            result = ClassificationResult(
                category=category,
                confidence=answer.pop("confidence", None),
                reason=answer.pop("reason", None),
            )
        except (ValidationError, ValueError) as error:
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
