"""Configurazione delle categorie dei documenti, letta da un file YAML."""

from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, create_model, field_validator, model_validator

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


class CategorySpec(BaseModel):
    """La descrizione di una categoria di documenti."""

    nome: str = Field(pattern=NAME_PATTERN)
    descrizione: str = Field(min_length=1)
    parole_chiave: list[str] = []
    campi: list[FieldSpec] = []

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


def load_config(path: str | Path) -> Config:
    """Legge e valida il file di configurazione delle categorie."""
    with open(path, encoding="utf-8") as file:
        data = yaml.safe_load(file)
    return Config.model_validate(data)
