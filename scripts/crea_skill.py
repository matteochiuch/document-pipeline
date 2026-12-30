"""Crea lo ZIP della skill, da caricare in Claude (Personalizza > Skill).

Lo ZIP contiene una cartella document-pipeline con:
- SKILL.md:        le istruzioni per Claude;
- categorie.yaml:  le categorie di default, che il setup copia nell'archivio;
- scripts/:        il programma, che Claude lancia con PYTHONPATH=scripts.
Il programma viaggia dentro la skill, così non serve scaricarlo da GitHub.

Uso (dalla cartella del progetto):  python scripts/crea_skill.py
Risultato:                           dist/document-pipeline.zip
"""

import zipfile
from pathlib import Path

NAME = "document-pipeline"
ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "dist" / f"{NAME}.zip"


def files() -> list[tuple[Path, str]]:
    """I file da mettere nello ZIP, con il loro percorso dentro lo ZIP."""
    items = [
        (ROOT / "skill" / NAME / "SKILL.md", f"{NAME}/SKILL.md"),
        (ROOT / "categorie.yaml", f"{NAME}/categorie.yaml"),
    ]
    package = ROOT / "src" / "document_pipeline"
    for path in sorted(package.glob("*.py")):
        items.append((path, f"{NAME}/scripts/document_pipeline/{path.name}"))
    return items


def main() -> None:
    TARGET.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(TARGET, "w", zipfile.ZIP_DEFLATED) as archive:
        for source, name in files():
            archive.write(source, name)
    print(f"creato {TARGET.relative_to(ROOT)} ({TARGET.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
