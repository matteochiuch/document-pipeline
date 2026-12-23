"""Configurazione delle categorie dei documenti, letta da un file YAML."""

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

OTHER = "altro"
OTHER_DESCRIPTION = (
    "Qualunque documento che non rientra in nessuna delle altre categorie "
    "(mail, appunti, promemoria, newsletter...)."
)


class CategorySpec(BaseModel):
    """La descrizione di una categoria di documenti."""

    nome: str = Field(pattern=r"^[a-z0-9_]+$")
    descrizione: str = Field(min_length=1)
    parole_chiave: list[str] = []

    @field_validator("parole_chiave")
    @classmethod
    def lowercase_keywords(cls, words: list[str]) -> list[str]:
        return [word.lower() for word in words]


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


def load_config(path: str | Path) -> Config:
    """Legge e valida il file di configurazione delle categorie."""
    with open(path, encoding="utf-8") as file:
        data = yaml.safe_load(file)
    return Config.model_validate(data)
