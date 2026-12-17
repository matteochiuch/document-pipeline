# document-pipeline

Pipeline per l'elaborazione automatica di documenti: acquisizione, classificazione e archiviazione.

Progetto di studio, sviluppato a tappe. Usa solo dati di esempio.

## Cosa fa

1. legge i documenti `.txt` dalla cartella `data/inbox`
2. li classifica (fatture, CV, contratti, altro) indicando anche una confidenza (alta, media, bassa) e una motivazione
3. sposta i documenti classificati con confidenza alta in `data/archive/<categoria>/`
4. sposta i documenti incerti in `data/archive/da_controllare/`, per la revisione da parte di una persona
5. tiene un registro dei documenti già elaborati: un documento identico, anche con un nome diverso, viene riconosciuto come duplicato

I dati (risultati della classificazione e voci del registro) sono descritti e validati con Pydantic.

## Installazione

```
git clone https://github.com/matteochiuch/document-pipeline.git
cd document-pipeline
python -m venv .venv
source .venv/Scripts/activate   # su Mac/Linux: source .venv/bin/activate
pip install -e .
```

## Utilizzo

```
mkdir -p data/inbox
cp examples/*.txt data/inbox/
python -m document_pipeline.main
```
