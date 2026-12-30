"""Costi: prezzi dei modelli, costo dei token usati e stima prima di spendere.

La stima non chiama l'API: conta caratteri e pagine dei documenti e usa
rapporti tarati sulle misure fatte con i set di prova. È approssimativa,
ma basta per sapere se 10.000 documenti costano 3 dollari o 30.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from document_pipeline.config import Config
from document_pipeline.reader import DEFAULT_MAX_PAGES, MAX_TEXT_CHARS, ReadError, read_document

# Prezzi in dollari per milione di token. Cambiano nel tempo: controllali su
# https://docs.claude.com/en/docs/about-claude/pricing e aggiorna la data.
PRICES_CHECKED = "dicembre 2026"


@dataclass(frozen=True)
class Prices:
    input: float
    cache_write: float      # scrittura in cache che dura 5 minuti
    cache_write_1h: float   # scrittura in cache che dura 1 ora (usata con i lotti)
    cache_read: float
    output: float


PRICES = {
    "claude-haiku-5-5": Prices(
        input=0.10, cache_write=0.125, cache_write_1h=0.20, cache_read=0.01, output=0.50,
    ),
}

# Con l'elaborazione a lotti tutti i token costano la metà.
BATCH_DISCOUNT = 0.5

# Rapporti per la stima, misurati con i set di prova (tappe 8 e 9).
PROMPT_CHARS_PER_TOKEN = 2.35   # istruzioni e strumenti (molto JSON)
TEXT_CHARS_PER_TOKEN = 3.0      # testo dei documenti in italiano
REQUEST_OVERHEAD_TOKENS = 240   # token fissi di ogni richiesta, fuori dalla cache
SCAN_PAGE_TOKENS = 2300         # una pagina scansionata o una foto
OUTPUT_TOKENS = 330             # la risposta del modello


def usage_cost(usage, model: str, batch: bool = False) -> float | None:
    """Il costo in dollari dei token usati, o None se il modello non è in tabella."""
    prices = PRICES.get(model)
    if prices is None:
        return None
    write_price = prices.cache_write_1h if batch else prices.cache_write
    total = (
        usage.input * prices.input
        + usage.cache_write * write_price
        + usage.cache_read * prices.cache_read
        + usage.output * prices.output
    ) / 1_000_000
    return total * BATCH_DISCOUNT if batch else total


def format_cost(cost: float | None, model: str) -> str:
    """Il costo in una forma leggibile."""
    if cost is None:
        return f"costo non disponibile (prezzi di {model} non in tabella)"
    return f"${cost:.4f}"


def prompt_tokens(config: Config) -> int:
    """I token delle istruzioni e degli strumenti, uguali per ogni documento."""
    from document_pipeline.extraction import SYSTEM_PROMPT, build_tools

    chars = len(SYSTEM_PROMPT) + len(json.dumps(build_tools(config), ensure_ascii=False))
    return round(chars / PROMPT_CHARS_PER_TOKEN)


@dataclass
class Estimate:
    """La stima dei token e dei costi per una cartella di documenti."""

    texts: int = 0
    scans: int = 0
    scan_pages: int = 0
    unreadable: int = 0
    input_tokens: int = 0
    prompt_tokens: int = 0

    @property
    def documents(self) -> int:
        return self.texts + self.scans

    def cost(self, model: str, batch: bool = False) -> float | None:
        """Il costo stimato: una scrittura in cache, poi letture per ogni documento."""
        prices = PRICES.get(model)
        if prices is None or not self.documents:
            return None if prices is None else 0.0
        write_price = prices.cache_write_1h if batch else prices.cache_write
        total = (
            self.input_tokens * prices.input
            + self.prompt_tokens * write_price
            + self.prompt_tokens * (self.documents - 1) * prices.cache_read
            + OUTPUT_TOKENS * self.documents * prices.output
        ) / 1_000_000
        return total * BATCH_DISCOUNT if batch else total


def estimate_folder(folder: Path, config: Config, max_pages: int = DEFAULT_MAX_PAGES) -> Estimate:
    """Stima i token per tutti i documenti di una cartella, senza chiamare l'API."""
    estimate = Estimate(prompt_tokens=prompt_tokens(config))
    for path in sorted(p for p in folder.iterdir() if p.is_file()):
        try:
            document = read_document(path, max_pages)
        except ReadError:
            estimate.unreadable += 1
            continue
        if document.has_text:
            estimate.texts += 1
            chars = min(len(document.text), MAX_TEXT_CHARS)
            estimate.input_tokens += REQUEST_OVERHEAD_TOKENS + round(chars / TEXT_CHARS_PER_TOKEN)
        else:
            estimate.scans += 1
            estimate.scan_pages += document.pages
            estimate.input_tokens += REQUEST_OVERHEAD_TOKENS + SCAN_PAGE_TOKENS * document.pages
    return estimate


def print_estimate(estimate: Estimate, model: str) -> None:
    """Stampa la stima, con il confronto tra elaborazione normale e a lotti."""
    print(f"Documenti da elaborare: {estimate.documents}")
    print(f"  con testo:              {estimate.texts}")
    print(f"  scansioni e foto:       {estimate.scans} ({estimate.scan_pages} pagine)")
    if estimate.unreadable:
        print(f"  non leggibili:          {estimate.unreadable} (andranno tra gli errori)")
    print()
    print(f"Istruzioni e categorie: circa {estimate.prompt_tokens} token (in cache)")
    print(f"Token dei documenti:    circa {estimate.input_tokens}")
    print()
    normal = estimate.cost(model)
    batch = estimate.cost(model, batch=True)
    print(f"Costo stimato con {model}:")
    print(f"  elaborazione normale:   {format_cost(normal, model)}")
    print(f"  a lotti (--batch):      {format_cost(batch, model)}"
          "  (risultati di solito entro un'ora, al massimo 24)")
    print()
    print(f"Stima approssimativa, con i prezzi di {PRICES_CHECKED}. Nessun token è stato usato.")


# Il registro delle spese, nella cartella dei dati: una riga per esecuzione.
SPENDING_NAME = "costi.jsonl"


def record_spending(path: Path, usage, model: str, batch: bool = False) -> float | None:
    """Annota nel registro delle spese i token usati in un'esecuzione e il loro costo.

    Le esecuzioni senza chiamate al modello non vengono annotate.
    Restituisce il costo, o None se il modello non è in tabella.
    """
    cost = usage_cost(usage, model, batch)
    if not usage.calls:
        return cost
    record = {
        "data": datetime.now().replace(microsecond=0).isoformat(),
        "modello": model,
        "lotti": batch,
        "documenti": usage.calls,
        "input": usage.input,
        "cache_write": usage.cache_write,
        "cache_read": usage.cache_read,
        "output": usage.output,
        "costo": cost,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as file:
        file.write(json.dumps(record) + "\n")
    return cost


def load_spending(path: Path) -> list[dict]:
    """Le esecuzioni annotate nel registro delle spese, dalla più vecchia."""
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]
