"""Classificazione dei documenti tramite regole semplici."""

from document_pipeline.models import Category, ClassificationResult, Confidence

# Per ogni categoria, le parole chiave che la identificano.
RULES: dict[Category, list[str]] = {
    Category.FATTURE: ["fattura", "totale", "iva"],
    Category.CV: ["curriculum", "competenze", "esperienza"],
    Category.CONTRATTI: ["contratto", "durata", "oggetto"],
}


def classify(text: str) -> ClassificationResult:
    """Classifica un documento in base alle parole chiave che contiene.

    La confidenza dipende da quante parole chiave sono state trovate
    e da quanto la categoria migliore stacca la seconda.
    """
    text = text.lower()

    found: dict[Category, list[str]] = {
        category: [word for word in keywords if word in text]
        for category, keywords in RULES.items()
    }
    ranking = sorted(found.items(), key=lambda item: len(item[1]), reverse=True)
    (best, best_words), (_, second_words) = ranking[0], ranking[1]

    if not best_words:
        return ClassificationResult(
            category=Category.ALTRO,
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
