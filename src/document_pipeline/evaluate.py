"""Misura dell'accuratezza del classificatore su un set di prova.

Il set di prova è una cartella con una sottocartella per categoria: il nome
della sottocartella è la categoria giusta dei documenti che contiene
(testi, PDF o immagini).
Se accanto a un documento c'è il file dei valori attesi (.atteso.json),
viene misurata anche l'estrazione dei dati.
"""

import argparse
from dataclasses import dataclass, field
from pathlib import Path

from document_pipeline.classifier import RulesClassifier
from document_pipeline.config import ConfigError, load_config
from document_pipeline.costs import format_cost, usage_cost
from document_pipeline.extraction_check import (
    INVENTED, MISSED, WRONG, FieldError, check_document, load_expected,
)
from document_pipeline.pipeline import Classifier
from document_pipeline.reader import DEFAULT_MAX_PAGES, is_document, read_document


@dataclass
class EvaluationReport:
    """Il risultato della valutazione sul set di prova."""

    total: int = 0
    correct: int = 0
    in_review: int = 0
    silent_errors: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    per_category: dict[str, list[int]] = field(default_factory=dict)
    # Estrazione dei dati
    fields_checked: int = 0
    field_errors: list[FieldError] = field(default_factory=list)
    fields_per_category: dict[str, list[int]] = field(default_factory=dict)
    extraction_skipped: int = 0  # documenti con valori attesi ma categoria sbagliata

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0

    @property
    def fields_correct(self) -> int:
        return self.fields_checked - len(self.field_errors)

    def errors_of(self, kind: str) -> list[FieldError]:
        """Gli errori di estrazione di un certo tipo."""
        return [error for error in self.field_errors if error.kind == kind]


def documents_in(folder: Path) -> list[Path]:
    """I documenti di una cartella del set di prova (i file .atteso.json non lo sono)."""
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if is_document(path))


def evaluate(
    dataset: Path, classifier: Classifier, categories: list[str],
    max_pages: int = DEFAULT_MAX_PAGES,
) -> EvaluationReport:
    """Classifica tutti i documenti del set di prova e confronta i risultati.

    Vengono valutate solo le sottocartelle che corrispondono a una categoria.
    """
    report = EvaluationReport()

    for category in categories:
        for path in documents_in(dataset / category):
            result = classifier(read_document(path, max_pages))
            ok = result.category == category

            report.total += 1
            counts = report.per_category.setdefault(category, [0, 0])
            counts[1] += 1
            if ok:
                report.correct += 1
                counts[0] += 1
            else:
                description = (
                    f"{category}/{path.name}: atteso {category}, "
                    f"ottenuto {result.category} "
                    f"(confidenza {result.confidence.value})"
                )
                report.errors.append(description)
                if not result.needs_review:
                    report.silent_errors.append(description)
            if result.needs_review:
                report.in_review += 1

            expected = load_expected(path)
            if expected is None:
                continue
            if not ok:
                # Con la categoria sbagliata i campi non sono confrontabili.
                report.extraction_skipped += 1
                continue
            checked, errors = check_document(
                f"{category}/{path.name}", expected, result.extracted
            )
            report.fields_checked += checked
            report.field_errors.extend(errors)
            counts = report.fields_per_category.setdefault(category, [0, 0])
            counts[0] += checked - len(errors)
            counts[1] += checked

    return report


def check_dataset(dataset: Path, categories: list[str]) -> None:
    """Controlla che il set di prova esista e contenga documenti.

    Senza questo controllo, una cartella sbagliata darebbe "0 documenti"
    senza spiegare il perché.
    """
    if not dataset.is_dir():
        raise SystemExit(f"La cartella {dataset} non esiste.")
    if not any(documents_in(dataset / name) for name in categories):
        raise SystemExit(
            f"Nessun documento in {dataset}: servono sottocartelle con i nomi "
            f"delle categorie (per esempio {dataset}/fatture) che contengono documenti."
        )


def print_report(report: EvaluationReport) -> None:
    """Stampa il rapporto di valutazione."""
    print(f"Documenti valutati: {report.total}")
    print(f"Accuratezza: {report.correct}/{report.total} ({report.accuracy:.0%})")
    print(f"Mandati in revisione: {report.in_review}")
    print()
    print("Per categoria:")
    for category, (correct, total) in report.per_category.items():
        print(f"  {category:<20} {correct}/{total}")
    print()
    print(f"Errori con confidenza alta (silenziosi): {len(report.silent_errors)}")
    for description in report.silent_errors:
        print(f"  - {description}")
    print()
    print(f"Tutti gli errori: {len(report.errors)}")
    for description in report.errors:
        print(f"  - {description}")

    if report.fields_checked or report.extraction_skipped:
        print_extraction(report)


def print_extraction(report: EvaluationReport) -> None:
    """Stampa la parte del rapporto sull'estrazione dei dati."""
    checked = report.fields_checked
    share = report.fields_correct / checked if checked else 0.0
    print()
    print("ESTRAZIONE DEI DATI")
    print(f"Campi controllati: {checked}")
    print(f"Campi giusti: {report.fields_correct}/{checked} ({share:.0%})")
    if report.extraction_skipped:
        print(f"Documenti non controllati (categoria sbagliata): {report.extraction_skipped}")
    print()
    print("Per categoria:")
    for category, (correct, total) in report.fields_per_category.items():
        print(f"  {category:<20} {correct}/{total}")
    # Dal più grave al meno grave.
    for kind, label in [
        (INVENTED, "Dati inventati (il documento non li contiene)"),
        (WRONG, "Dati sbagliati"),
        (MISSED, "Dati mancati (c'erano, ma sono null)"),
    ]:
        errors = report.errors_of(kind)
        print()
        print(f"{label}: {len(errors)}")
        for error in errors:
            print(f"  - {error}")


def print_usage(usage, model: str) -> None:
    """Stampa i token usati, in totale e per documento, e il costo."""
    per_call = max(usage.calls, 1)
    print(f"Token usati ({usage.calls} chiamate)      totale   per documento")
    for label, value in [
        ("ingresso a prezzo pieno", usage.input),
        ("scritti in cache", usage.cache_write),
        ("letti dalla cache", usage.cache_read),
        ("in uscita", usage.output),
    ]:
        print(f"  {label:<26} {value:>8} {value / per_call:>12.0f}")
    cost = usage_cost(usage, model)
    if cost is None:
        print(f"  {format_cost(cost, model)}")
    else:
        print(f"  {'costo stimato':<26} {'$' + format(cost, '.4f'):>8} "
              f"{'$' + format(cost / per_call, '.5f'):>12}")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="document-pipeline-evaluate",
        description="Misura l'accuratezza del classificatore su un set di prova.",
    )
    parser.add_argument(
        "--dataset", default="evaluation",
        help="cartella del set di prova (default: evaluation)",
    )
    parser.add_argument(
        "--config", default="categorie.yaml",
        help="file delle categorie (default: categorie.yaml)",
    )
    parser.add_argument(
        "--ai", action="store_true",
        help="usa il classificatore AI invece delle regole",
    )
    parser.add_argument(
        "--model", default=None,
        help="modello AI da usare (default: quello del file .env, o claude-haiku-5-5)",
    )
    parser.add_argument(
        "--max-pages", type=int, default=DEFAULT_MAX_PAGES,
        help=f"pagine di una scansione inviate al massimo al modello (default: {DEFAULT_MAX_PAGES})",
    )
    args = parser.parse_args()
    try:
        config = load_config(args.config)
    except ConfigError as error:
        raise SystemExit(str(error))
    check_dataset(Path(args.dataset), config.names)

    if not args.ai:
        print("Classificatore: regole")
        print_report(evaluate(
            Path(args.dataset), RulesClassifier(config), config.names, args.max_pages
        ))
        return

    # L'import è qui dentro perché serve solo con --ai.
    from document_pipeline.ai_classifier import AIClassifier, load_api_key

    load_api_key()
    classifier = AIClassifier(config, model=args.model)
    print(f"Classificatore: AI ({classifier.model})")
    print_report(evaluate(Path(args.dataset), classifier, config.names, args.max_pages))
    print()
    print_usage(classifier.usage, classifier.model)


if __name__ == "__main__":
    main()
