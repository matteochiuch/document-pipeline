"""Modalità skill: i documenti li legge Claude, con il piano dell'utente.

Nessuna chiave API e nessun costo a consumo: il programma prepara il lavoro
e poi archivia i risultati, mentre a leggere i documenti è Claude (nell'app
o in Claude Code), seguendo la skill. I passi sono tre:

1. prepara:  elenca i documenti della inbox, estrae il testo dei PDF, scrive
             le istruzioni per Claude (categorie, campi, regole) e un file di
             lavoro con un elemento per documento;
2. Claude legge ogni documento e scrive il risultato in un file JSON;
3. archivia: controlla i risultati come quelli dell'API (categoria, dati,
             campi mancanti, coerenza), archivia i documenti, aggiorna l'Excel
             e stampa un resoconto da riferire all'utente.

C'è anche un comando per analizzare le correzioni: correzioni.

Uso: python -m document_pipeline.skill prepara|archivia|correzioni [opzioni]
"""

import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path

from document_pipeline.config import Config, ConfigError, load_config
from document_pipeline.corrections import analyze_corrections, apply_corrections
from document_pipeline.extraction import ResultParser
from document_pipeline.models import ClassificationResult
from document_pipeline.pipeline import process_inbox
from document_pipeline.reader import DEFAULT_MAX_PAGES, Document, page_ranges
from document_pipeline.registry import Registry
from document_pipeline.summary import SUMMARY_NAME, write_summary

logger = logging.getLogger(__name__)

WORK_FOLDER = "skill"
INSTRUCTIONS_NAME = "istruzioni.md"
JOBS_NAME = "lavoro.json"

TYPE_HINTS = {
    "testo": "testo",
    "data": "data nel formato AAAA-MM-GG",
    "importo": "numero con il punto per i decimali, senza valuta",
    "numero": "numero",
    "elenco": "elenco di testi",
    "si_no": "true oppure false",
}

RULES = """# Istruzioni per leggere i documenti

Per ogni documento in `lavoro.json`:
1. apri il file indicato in `leggi` (un testo, un PDF o un'immagine) e leggilo
   tu; se c'è una `nota`, tienine conto;
2. scegli la categoria a cui appartiene, tra quelle elencate qui sotto; se non
   rientra in nessuna, usa `altro`;
3. scrivi il risultato nel file indicato in `risultato`, nel formato JSON
   descritto in fondo. Non toccare il documento originale né altri file.

## Confidenza

Indica quanto sei sicuro della categoria:
- alta: il tipo di documento è chiaro;
- media: è probabile, ma qualche elemento fa pensare a un'altra categoria;
- bassa: sei incerto, il documento va controllato da una persona.
Non usare "alta" se hai dubbi sulla categoria: un documento controllato da una
persona costa poco, un documento archiviato nel posto sbagliato costa molto.
La confidenza riguarda SOLO il tipo di documento, non la completezza dei dati:
un testo intitolato "Fattura n. 88" con un totale ma senza fornitore né data è
chiaramente una fattura, con confidenza alta.

Nella motivazione spiega in una frase breve perché il documento appartiene a
quella categoria. Non elencare i dati mancanti.

## Dati

- Riporta i dati scritti nel documento, senza inventarli.
- Puoi calcolare un dato con un'operazione aritmetica su numeri o date scritti
  nel documento (per esempio l'imponibile dal totale e dall'aliquota IVA); in
  quel caso elenca il nome del campo in `campi_calcolati`.
- Non dedurre mai un dato con un ragionamento che non parte da numeri o date
  scritti: se un dato non c'è e non si può calcolare, usa null.
- Segui le indicazioni nella descrizione di ogni campo.
- Date nel formato AAAA-MM-GG; importi e numeri come numeri, senza valuta e con
  il punto per i decimali (1.234,50 EUR diventa 1234.5).
"""

ANSWER_FORMAT = """## Formato del risultato

Un file JSON per documento, con i campi della categoria scelta (null quelli
che il documento non riporta):

```json
{
  "categoria": "fatture",
  "confidenza": "alta",
  "motivazione": "È intitolato Fattura n. 45 e riporta imponibile, IVA e totale.",
  "campi_calcolati": [],
  "dati": {"numero": "45", "data": "2026-11-03", "totale": 366.0}
}
```
"""


def instructions(config: Config) -> str:
    """Le istruzioni per Claude: regole, categorie e campi, formato della risposta.

    Sono generate dal file delle categorie, quindi ogni personalizzazione
    vale anche per la skill.
    """
    lines = [RULES, "## Categorie", ""]
    for category in config.categorie:
        lines.append(f"### {category.nome}")
        lines.append(category.descrizione)
        lines.append("")
        for spec in category.campi:
            required = ", obbligatorio" if spec.obbligatorio else ""
            description = f": {spec.descrizione}" if spec.descrizione else ""
            lines.append(f"- `{spec.nome}` ({TYPE_HINTS[spec.tipo]}{required}){description}")
        if category.campi:
            lines.append("")
    lines.append(ANSWER_FORMAT)
    return "\n".join(lines)


def short_id(digest: str) -> str:
    """Un identificativo breve per i file di lavoro: l'inizio dell'impronta."""
    return digest[:16]


@dataclass
class Workspace:
    """Le cartelle e i file di lavoro della skill, dentro la cartella dei dati."""

    data_dir: Path

    @property
    def root(self) -> Path:
        return self.data_dir / WORK_FOLDER

    @property
    def to_read(self) -> Path:
        return self.root / "da_leggere"

    @property
    def results(self) -> Path:
        return self.root / "risultati"

    @property
    def jobs_file(self) -> Path:
        return self.root / JOBS_NAME

    def result_path(self, digest: str) -> Path:
        return self.results / f"{short_id(digest)}.json"


def reading_copy(workspace: Workspace, document: Document) -> Path:
    """Scrive la copia del documento che Claude deve leggere.

    Per i documenti con testo è il testo estratto (solo le pagine utili); per
    le scansioni è il PDF con le sole pagine scelte; per le immagini, la foto.
    """
    workspace.to_read.mkdir(parents=True, exist_ok=True)
    base = workspace.to_read / short_id(document.digest)
    if document.has_text:
        target = base.with_suffix(".txt")
        target.write_text(document.text, encoding="utf-8")
    else:
        suffix = ".pdf" if document.media_type == "application/pdf" else Path(document.source).suffix.lower()
        target = base.with_suffix(suffix)
        target.write_bytes(document.data)
    return target


def prepare(
    inbox: Path, data_dir: Path, registry: Registry, config: Config,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> tuple[list[dict], dict[str, int]]:
    """Prepara il lavoro per Claude. I documenti restano nella inbox.

    Duplicati e file illeggibili vengono sistemati subito, come sempre.
    Restituisce l'elenco dei documenti da leggere e il riepilogo.
    """
    workspace = Workspace(data_dir)
    workspace.root.mkdir(parents=True, exist_ok=True)
    workspace.results.mkdir(parents=True, exist_ok=True)
    (workspace.root / INSTRUCTIONS_NAME).write_text(instructions(config), encoding="utf-8")
    jobs: dict[str, dict] = {}

    def collect(document: Document) -> None:
        if document.digest in jobs:
            return None  # una copia dello stesso file: basta leggerla una volta
        job = {
            "id": short_id(document.digest),
            "file": Path(document.source).name,
            "tipo": document.kind,
            "leggi": str(reading_copy(workspace, document).resolve()),
            "risultato": str(workspace.result_path(document.digest).resolve()),
        }
        if document.partial:
            job["nota"] = (
                f"Documento di {document.total_pages} pagine: qui ci sono solo le "
                f"pagine {page_ranges(document.page_numbers)}."
            )
        jobs[document.digest] = job
        return None  # nessun risultato per ora: il documento resta nella inbox

    archive = data_dir / "archive"
    summary = process_inbox(inbox, archive, registry, collect, max_pages=max_pages)
    workspace.jobs_file.write_text(
        json.dumps(list(jobs.values()), indent=2, ensure_ascii=False), encoding="utf-8",
    )
    return list(jobs.values()), summary


def to_answer(result: dict) -> tuple[str, dict]:
    """Converte il risultato scritto da Claude nella forma delle risposte dell'API."""
    if not isinstance(result, dict):
        raise ValueError("il risultato non è un oggetto JSON")
    data = result.get("dati") or {}
    if not isinstance(data, dict):
        raise ValueError("'dati' deve essere un oggetto JSON")
    answer = {
        **data,
        "confidence": result.get("confidenza"),
        "reason": result.get("motivazione"),
        "calculated_fields": result.get("campi_calcolati") or [],
    }
    return str(result.get("categoria", "")), answer


@dataclass
class Report:
    """Quello che è successo a ogni documento, da riferire all'utente."""

    archived: list[tuple[str, ClassificationResult]] = field(default_factory=list)
    review: list[tuple[str, ClassificationResult]] = field(default_factory=list)


def archive_results(
    inbox: Path, data_dir: Path, registry: Registry, config: Config,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> tuple[dict[str, int], Report]:
    """Archivia i documenti di cui Claude ha scritto il risultato.

    I documenti senza risultato restano nella inbox; un risultato illeggibile
    o non valido manda il documento in revisione, come una risposta sbagliata
    dell'API. Alla fine vengono tolti i file di lavoro dei documenti archiviati.
    """
    workspace = Workspace(data_dir)
    parser = ResultParser(config)
    report = Report()
    done: list[str] = []

    def read(document: Document) -> ClassificationResult | None:
        path = workspace.result_path(document.digest)
        if not path.exists():
            return None
        try:
            category, answer = to_answer(json.loads(path.read_text(encoding="utf-8")))
            result = parser.parse(category, answer)
        except (json.JSONDecodeError, ValueError) as error:
            result = parser.failure(ValueError(f"risultato non valido ({error})"))
        name = Path(document.source).name
        (report.review if result.needs_review else report.archived).append((name, result))
        done.append(document.digest)
        return result

    archive = data_dir / "archive"
    summary = process_inbox(inbox, archive, registry, read, max_pages=max_pages)
    for digest in done:
        workspace.result_path(digest).unlink(missing_ok=True)
        for copy in workspace.to_read.glob(f"{short_id(digest)}.*"):
            copy.unlink()
    write_summary(registry, config, archive / SUMMARY_NAME)
    return summary, report


def print_prepared(jobs: list[dict], summary: dict[str, int], data_dir: Path) -> None:
    workspace = Workspace(data_dir)
    print(f"Documenti da leggere: {len(jobs)}")
    if summary["duplicati"]:
        print(f"Duplicati già archiviati: {summary['duplicati']}")
    if summary["errori"]:
        print(f"File non leggibili, spostati in errori: {summary['errori']}")
    if jobs:
        print()
        print(f"Istruzioni: {(workspace.root / INSTRUCTIONS_NAME).resolve()}")
        print(f"Elenco dei documenti: {workspace.jobs_file.resolve()}")
        print("Per ogni documento dell'elenco: leggi il file 'leggi' e scrivi il")
        print("risultato nel file 'risultato'. Poi lancia il comando archivia.")


def print_archived(summary: dict[str, int], report: Report, data_dir: Path) -> None:
    print(f"Archiviati: {summary['elaborati']} (da completare: {summary['da_completare']})")
    for name, result in report.archived:
        missing = f", mancano: {', '.join(result.missing)}" if result.missing else ""
        print(f"  - {name}: {result.category}{missing}")
    print(f"Da controllare: {summary['da_controllare']}")
    for name, result in report.review:
        print(f"  - {name}: {result.review_reason}")
    if summary["in_attesa"]:
        print(f"Ancora senza risultato, restano nella inbox: {summary['in_attesa']}")
    if summary["duplicati"] or summary["errori"]:
        print(f"Duplicati: {summary['duplicati']}, errori: {summary['errori']}")
    print(f"Riepilogo Excel: {(data_dir / 'archive' / SUMMARY_NAME).resolve()}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="document-pipeline-skill",
        description="Modalità skill: i documenti li legge Claude, il programma archivia.",
    )
    parser.add_argument("comando", choices=["prepara", "archivia", "correzioni"])
    parser.add_argument("--data-dir", default="data", help="cartella dei dati (default: data)")
    parser.add_argument("--inbox", default=None, help="cartella dei documenti (default: inbox dentro --data-dir)")
    parser.add_argument("--config", default="categorie.yaml", help="file delle categorie")
    parser.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES,
                        help="pagine di una scansione da leggere al massimo")
    parser.add_argument("--minimo", type=int, default=3,
                        help="con correzioni: quante volte deve ripetersi un errore (default: 3)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)-8s %(message)s", stream=sys.stderr)

    try:
        config = load_config(args.config)
    except ConfigError as error:
        raise SystemExit(str(error))
    data_dir = Path(args.data_dir)
    inbox = Path(args.inbox) if args.inbox else data_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    registry = Registry(data_dir / "registro.json")

    if args.comando == "correzioni":
        print(analyze_corrections(data_dir / "correzioni.jsonl", config, args.minimo))
    elif args.comando == "prepara":
        jobs, summary = prepare(inbox, data_dir, registry, config, args.max_pages)
        print_prepared(jobs, summary, data_dir)
    else:
        corrections = apply_corrections(
            data_dir / "archive", registry, config, data_dir / "correzioni.jsonl",
        )
        if corrections:
            print(f"Correzioni lette dall'Excel e dalle cartelle: {corrections}")
        summary, report = archive_results(inbox, data_dir, registry, config, args.max_pages)
        print_archived(summary, report, data_dir)


if __name__ == "__main__":
    main()
