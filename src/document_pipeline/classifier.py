"""Classificazione dei documenti tramite parole chiave."""

from document_pipeline.config import OTHER, Config
from document_pipeline.models import ClassificationResult, Confidence
from document_pipeline.reader import Document


class RulesClassifier:
    """Classificatore che cerca le parole chiave di ogni categoria.

    Le parole chiave vengono dal file di configurazione; le categorie senza
    parole chiave non vengono mai scelte da questo classificatore.
    Si usa come una funzione: RulesClassifier(config)(testo).
    """

    def __init__(self, config: Config) -> None:
        self.rules = {
            category.nome: category.parole_chiave
            for category in config.categorie
            if category.parole_chiave
        }

    def __call__(self, document: str | Document) -> ClassificationResult:
        """Classifica un documento in base alle parole chiave che contiene.

        La confidenza dipende da quante parole chiave sono state trovate
        e da quanto la categoria migliore stacca la seconda. Le scansioni
        non hanno testo: per le regole finiscono sempre in "altro".
        """
        text = document if isinstance(document, str) else document.text
        text = text.lower()

        found = {
            category: [word for word in keywords if word in text]
            for category, keywords in self.rules.items()
        }
        ranking = sorted(found.items(), key=lambda item: len(item[1]), reverse=True)
        ranking.append((OTHER, []))  # così esiste sempre una "seconda" in classifica
        (best, best_words), (_, second_words) = ranking[0], ranking[1]

        if not best_words:
            return ClassificationResult(
                category=OTHER,
                confidence=Confidence.BASSA,
                reason="nessuna parola chiave trovata",
            )

        if len(best_words) >= 2 and len(best_words) > len(second_words):
            confidence = Confidence.ALTA
        else:
            confidence = Confidence.MEDIA

        return ClassificationResult(
            category=best,
            confidence=confidence,
            reason="parole chiave trovate: " + ", ".join(best_words),
        )
