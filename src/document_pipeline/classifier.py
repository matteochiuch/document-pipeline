"""Classificazione dei documenti tramite regole semplici."""

# Per ogni categoria, le parole chiave che la identificano.
RULES = {
    "fatture": ["fattura", "totale", "iva"],
    "cv": ["curriculum", "competenze", "esperienza"],
    "contratti": ["contratto", "durata", "oggetto"],
}

DEFAULT_CATEGORY = "altro"


def classify(text):
    """Restituisce la categoria del documento in base alle parole chiave.

    Vince la categoria con più parole chiave trovate nel testo.
    Se non ne trova nessuna, restituisce DEFAULT_CATEGORY.
    """
    text = text.lower()
    best_category = DEFAULT_CATEGORY
    best_score = 0
    for category, keywords in RULES.items():
        score = sum(1 for word in keywords if word in text)
        if score > best_score:
            best_category = category
            best_score = score
    return best_category
