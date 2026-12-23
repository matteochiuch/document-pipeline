"""Misura dell'accuratezza del classificatore su un set di prova.

Il set di prova è una cartella con una sottocartella per categoria: il nome
della sottocartella è la categoria giusta dei documenti che contiene.
"""

import argparse
from dataclasses import dataclass, field
from pathlib import Path

from document_pipeline.classifier import RulesClassifier
from document_pipeline.config import load_config
from document_pipeline.pipeline import Classifier


@dataclass
class EvaluationReport:
    """Il risultato della valutazione sul set di prova."""

    total: int = 0
    correct: int = 0
    in_review: int = 0
    silent_errors: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    per_category: dict[str, list[int]] = field(default_factory=dict)

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0


def evaluate(
    dataset: Path, classifier: Classifier, categories: list[str]
) -> EvaluationReport:
    """Classifica tutti i documenti del set di prova e confronta i risultati.

    Vengono valutate solo le sottocartelle che corrispondono a una categoria.
    """
    report = EvaluationReport()

    for category in categories:
        folder = dataset / category
        for path in sorted(folder.glob("*.txt")):
            result = classifier(path.read_text(encoding="utf-8"))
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

    return report


def print_report(report: EvaluationReport) -> None:
    """Stampa il rapporto di valutazione."""
    print(f"Documenti valutati: {report.total}")
    print(f"Accuratezza: {report.correct}/{report.total} ({report.accuracy:.0%})")
    print(f"Mandati in revisione: {report.in_review}")
    print()
    print("Per categoria:")
    for category, (correct, total) in report.per_category.items():
        print(f"  {category:<10} {correct}/{total}")
    print()
    print(f"Errori con confidenza alta (silenziosi): {len(report.silent_errors)}")
    for description in report.silent_errors:
        print(f"  - {description}")
    print()
    print(f"Tutti gli errori: {len(report.errors)}")
    for description in report.errors:
        print(f"  - {description}")


def print_usage(usage) -> None:
    """Stampa i token usati, in totale e per documento."""
    per_call = max(usage.calls, 1)
    print(f"Token usati ({usage.calls} chiamate)      totale   per documento")
    for label, value in [
        ("ingresso a prezzo pieno", usage.input),
        ("scritti in cache", usage.cache_write),
        ("letti dalla cache", usage.cache_read),
        ("in uscita", usage.output),
    ]:
        print(f"  {label:<26} {value:>8} {value / per_call:>12.0f}")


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
    args = parser.parse_args()
    config = load_config(args.config)

    if not args.ai:
        print("Classificatore: regole")
        print_report(evaluate(Path(args.dataset), RulesClassifier(config), config.names))
        return

    # L'import è qui dentro perché serve solo con --ai.
    from document_pipeline.ai_classifier import AIClassifier, load_api_key

    load_api_key()
    classifier = AIClassifier(config, model=args.model)
    print(f"Classificatore: AI ({classifier.model})")
    print_report(evaluate(Path(args.dataset), classifier, config.names))
    print()
    print_usage(classifier.usage)


if __name__ == "__main__":
    main()
