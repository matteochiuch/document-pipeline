"""Test del registro dei documenti elaborati."""

from datetime import datetime

from document_pipeline.models import Confidence, RegistryEntry
from document_pipeline.registry import Registry


def make_entry(name: str = "doc.txt") -> RegistryEntry:
    return RegistryEntry(
        file=name,
        folder="fatture",
        category="fatture",
        confidence=Confidence.ALTA,
        reason="test",
        processed_at=datetime(2026, 12, 21, 10, 0, 0),
    )


def test_registro_nuovo_e_vuoto(tmp_path):
    registry = Registry(tmp_path / "registro.json")
    assert registry.entries == {}
    assert not registry.contains("abc")


def test_salva_e_ricarica(tmp_path):
    path = tmp_path / "registro.json"
    registry = Registry(path)
    registry.add("abc", make_entry())
    registry.save()

    ricaricato = Registry(path)
    assert ricaricato.contains("abc")
    assert ricaricato.entries["abc"] == make_entry()
