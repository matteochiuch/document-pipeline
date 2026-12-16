# document-pipeline

Pipeline per l'elaborazione automatica di documenti: acquisizione, classificazione e archiviazione.

Progetto di studio, sviluppato a tappe. Usa solo dati di esempio.

## Cosa fa

1. legge i documenti `.txt` dalla cartella `data/inbox`
2. li classifica (fatture, CV, contratti, altro) tramite parole chiave
3. li sposta in `data/archive/<categoria>/`
4. tiene un registro dei documenti già elaborati: un documento identico, anche con un nome diverso, viene riconosciuto come duplicato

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
