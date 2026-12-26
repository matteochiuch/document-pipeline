"""Configurazione delle categorie dei documenti, letta da un file YAML."""

from datetime import date
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import (
    BaseModel, Field, ValidationError, create_model, field_validator, model_validator,
)

OTHER = "altro"
OTHER_DESCRIPTION = (
    "Qualunque documento che non rientra in nessuna delle altre categorie "
    "(mail, appunti, promemoria, newsletter...)."
)

# Nomi usati dal programma in ogni strumento: i campi non possono chiamarsi così.
RESERVED_FIELDS = {"confidence", "reason", "calculated_fields"}

NAME_PATTERN = r"^[a-z0-9_]+$"

FieldType = Literal["testo", "data", "importo", "numero", "elenco", "si_no"]

# Per ogni tipo di campo: il tipo Python (per controllare la risposta)
# e lo schema JSON (per dire al modello cosa deve scrivere).
FIELD_TYPES = {
    "testo": (str, {"type": "string"}),
    "data": (date, {"type": "string", "description": "formato AAAA-MM-GG"}),
    "importo": (float, {"type": "number"}),
    "numero": (float, {"type": "number"}),
    "elenco": (list[str], {"type": "array", "items": {"type": "string"}}),
    "si_no": (bool, {"type": "boolean"}),
}


class FieldSpec(BaseModel):
    """Un dato da estrarre dai documenti di una categoria."""

    nome: str = Field(pattern=NAME_PATTERN)
    tipo: FieldType
    descrizione: str = ""
    obbligatorio: bool = False

    @field_validator("nome")
    @classmethod
    def not_reserved(cls, name: str) -> str:
        if name in RESERVED_FIELDS:
            raise ValueError(f"il nome di campo '{name}' è riservato")
        return name

    def json_schema(self) -> dict:
        """Lo schema JSON del campo; null è sempre ammesso (dato assente)."""
        schema = dict(FIELD_TYPES[self.tipo][1])
        schema["type"] = [schema["type"], "null"]
        if self.descrizione:
            schema["description"] = (
                f"{self.descrizione} ({schema['description']})"
                if "description" in schema else self.descrizione
            )
        return schema


# Tolleranza dei controlli sulle somme: un centesimo, per gli arrotondamenti.
TOLERANCE = 0.01


class SumCheck(BaseModel):
    """Controllo di coerenza: la somma di alcuni campi è uguale a un altro campo.

    Esempio nel file: {tipo: somma, campi: [imponibile, iva], uguale_a: totale}
    """

    tipo: Literal["somma"]
    campi: list[str] = Field(min_length=2)
    uguale_a: str

    @property
    def fields(self) -> list[str]:
        return [*self.campi, self.uguale_a]

    @property
    def allowed_types(self) -> set[str]:
        return {"importo", "numero"}

    def describe(self) -> str:
        return f"{' + '.join(self.campi)} = {self.uguale_a}"

    def failure(self, data: dict) -> str | None:
        """La spiegazione dell'errore, oppure None se il controllo è superato."""
        addends = [data[name] for name in self.campi]
        total = sum(addends)
        if abs(total - data[self.uguale_a]) <= TOLERANCE + 1e-9:
            return None
        numbers = " + ".join(f"{value:.2f}" for value in addends)
        return (
            f"{' + '.join(self.campi)} ({numbers} = {total:.2f}) "
            f"diverso da {self.uguale_a} ({data[self.uguale_a]:.2f})"
        )


class DateOrderCheck(BaseModel):
    """Controllo di coerenza: una data non viene dopo un'altra.

    Esempio nel file: {tipo: date_in_ordine, prima: data_rilascio, dopo: data_scadenza}
    """

    tipo: Literal["date_in_ordine"]
    prima: str
    dopo: str

    @property
    def fields(self) -> list[str]:
        return [self.prima, self.dopo]

    @property
    def allowed_types(self) -> set[str]:
        return {"data"}

    def describe(self) -> str:
        return f"{self.prima} non dopo {self.dopo}"

    def failure(self, data: dict) -> str | None:
        """La spiegazione dell'errore, oppure None se il controllo è superato."""
        first, second = data[self.prima], data[self.dopo]
        if date.fromisoformat(first) <= date.fromisoformat(second):
            return None
        return f"{self.prima} ({first}) viene dopo {self.dopo} ({second})"


# Un controllo è uno dei tipi qui sopra: il campo "tipo" dice quale.
Check = Annotated[SumCheck | DateOrderCheck, Field(discriminator="tipo")]


def run_checks(checks: list, data: dict) -> list[str]:
    """Esegue i controlli sui dati estratti e restituisce gli errori trovati.

    Un controllo viene saltato se manca uno dei suoi campi: i dati mancanti
    sono già segnalati come "da completare".
    """
    failures = []
    for check in checks:
        if any(data.get(name) is None for name in check.fields):
            continue
        failure = check.failure(data)
        if failure:
            failures.append(failure)
    return failures


class CategorySpec(BaseModel):
    """La descrizione di una categoria di documenti."""

    nome: str = Field(pattern=NAME_PATTERN)
    descrizione: str = Field(min_length=1)
    parole_chiave: list[str] = []
    campi: list[FieldSpec] = []
    controlli: list[Check] = []

    @field_validator("parole_chiave")
    @classmethod
    def lowercase_keywords(cls, words: list[str]) -> list[str]:
        return [word.lower() for word in words]

    @field_validator("campi")
    @classmethod
    def unique_fields(cls, fields: list[FieldSpec]) -> list[FieldSpec]:
        names = [field.nome for field in fields]
        duplicates = {name for name in names if names.count(name) > 1}
        if duplicates:
            raise ValueError(f"campi ripetuti: {', '.join(sorted(duplicates))}")
        return fields

    @model_validator(mode="after")
    def checks_use_known_fields(self) -> "CategorySpec":
        """Ogni controllo deve usare campi della categoria, del tipo giusto."""
        types = {field.nome: field.tipo for field in self.campi}
        for number, check in enumerate(self.controlli, start=1):
            for name in check.fields:
                if name not in types:
                    raise ValueError(
                        f"il controllo {number} usa il campo '{name}', "
                        f"che non esiste in questa categoria"
                    )
                if types[name] not in check.allowed_types:
                    allowed = " oppure ".join(sorted(check.allowed_types))
                    raise ValueError(
                        f"il controllo {number} usa il campo '{name}', "
                        f"che è di tipo {types[name]}: serve {allowed}"
                    )
        return self

    @property
    def required_fields(self) -> list[str]:
        """I nomi dei campi obbligatori."""
        return [field.nome for field in self.campi if field.obbligatorio]

    def data_model(self) -> type[BaseModel]:
        """Crea un modello Pydantic per controllare i dati estratti.

        Ogni campo ha il tipo indicato nel file, oppure None se il dato
        non è presente nel documento.
        """
        definitions = {
            field.nome: (FIELD_TYPES[field.tipo][0] | None, None)
            for field in self.campi
        }
        return create_model(f"Dati_{self.nome}", **definitions)


class Config(BaseModel):
    """L'insieme delle categorie configurate."""

    categorie: list[CategorySpec]

    @model_validator(mode="after")
    def check_categories(self) -> "Config":
        names = [category.nome for category in self.categorie]
        duplicates = {name for name in names if names.count(name) > 1}
        if duplicates:
            raise ValueError(f"categorie ripetute: {', '.join(sorted(duplicates))}")
        if OTHER not in names:
            self.categorie.append(CategorySpec(nome=OTHER, descrizione=OTHER_DESCRIPTION))
        return self

    @property
    def names(self) -> list[str]:
        """I nomi di tutte le categorie, compresa "altro"."""
        return [category.nome for category in self.categorie]

    def get(self, name: str) -> CategorySpec:
        """La categoria con questo nome."""
        return next(category for category in self.categorie if category.nome == name)


# Traduzione dei messaggi di Pydantic più comuni.
MESSAGES = {
    "missing": "manca (è obbligatorio)",
    "string_pattern_mismatch": "usa solo lettere minuscole, numeri e trattino basso",
    "string_too_short": "non può essere vuoto",
    "bool_parsing": "deve essere true oppure false",
    "list_type": "deve essere un elenco",
    "string_type": "deve essere un testo",
    "too_short": "servono almeno due campi",
    "union_tag_invalid": "tipo di controllo non ammesso: usa somma oppure date_in_ordine",
    "union_tag_not_found": "manca il tipo del controllo (somma oppure date_in_ordine)",
}

# Come si chiama un elemento di ogni elenco del file, nei messaggi di errore.
LIST_LABELS = {"categorie": "categoria", "campi": "campo", "controlli": "controllo"}


def translate(item: dict) -> str:
    """Il messaggio di un errore di Pydantic, in italiano quando possibile."""
    kind = item["type"]
    if kind == "literal_error":
        allowed = item["ctx"]["expected"].replace(" or ", " oppure ")
        return f"valore non ammesso: usa uno tra {allowed}"
    if kind == "value_error":
        return str(item["ctx"]["error"])  # i nostri messaggi, già in italiano
    return MESSAGES.get(kind, item["msg"])


class ConfigError(Exception):
    """Il file delle categorie non esiste o contiene errori."""


def describe_errors(error: ValidationError, data: dict) -> list[str]:
    """Traduce gli errori di Pydantic in frasi che indicano dove correggere il file.

    Pydantic indica la posizione con una sequenza come
    ("categorie", 2, "campi", 0, "tipo"): la trasformiamo in
    "categoria 'cv', campo 1, tipo", più facile da ritrovare nel file.
    """
    messages = []
    for item in error.errors():
        place, node = [], data
        for step in item["loc"]:
            if isinstance(step, int) and isinstance(node, list):
                node = node[step] if step < len(node) else {}
                name = node.get("nome") if isinstance(node, dict) else None
                label = LIST_LABELS.get(place[-1] if place else "", "elemento")
                place[-1:] = [f"{label} '{name}'" if name else f"{label} {step + 1}"]
            elif isinstance(node, dict) and node.get("tipo") == step:
                continue  # Pydantic aggiunge il tipo del controllo: non serve
            else:
                place.append(str(step))
                node = node.get(step, {}) if isinstance(node, dict) else {}
        where = ", ".join(place) or "file"
        messages.append(f"{where}: {translate(item)}")
    return messages


def load_config(path: str | Path) -> Config:
    """Legge e valida il file di configurazione delle categorie.

    Se il file non esiste, non è un YAML valido o contiene errori, solleva
    ConfigError con un messaggio che spiega cosa correggere e dove.
    """
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Il file delle categorie {path} non esiste.")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ConfigError(f"{path} non è un file YAML valido:\n{error}") from error
    if not isinstance(data, dict):
        raise ConfigError(f"{path} deve contenere l'elenco 'categorie'.")
    try:
        return Config.model_validate(data)
    except ValidationError as error:
        lines = "\n".join(f"  - {message}" for message in describe_errors(error, data))
        raise ConfigError(f"Errori nel file {path}:\n{lines}") from error


def main() -> None:
    """Controlla un file delle categorie e ne mostra il contenuto.

    Uso: python -m document_pipeline.config [file]   (default: categorie.yaml)
    """
    import sys

    path = sys.argv[1] if len(sys.argv) > 1 else "categorie.yaml"
    try:
        config = load_config(path)
    except ConfigError as error:
        raise SystemExit(str(error))
    print(f"{path}: {len(config.categorie)} categorie, nessun errore.")
    for category in config.categorie:
        fields = ", ".join(
            field.nome + ("*" if field.obbligatorio else "") for field in category.campi
        )
        print(f"  {category.nome:<20} {fields or '(nessun campo)'}")
        for check in category.controlli:
            print(f"  {'':<20} controllo: {check.describe()}")
    print("  (* = campo obbligatorio)")


if __name__ == "__main__":
    main()
