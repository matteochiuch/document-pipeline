# document-pipeline

Pipeline in Python che classifica e archivia automaticamente i documenti
di una cartella: fatture, CV, contratti e altro.

Progetto di studio: tutti i documenti di esempio sono sintetici.

## Cosa fa

1. Legge i file `.txt` della cartella `data/inbox`.
2. Riconosce i duplicati dal contenuto (impronta SHA-256), anche se hanno nomi diversi.
3. Classifica ogni documento con regole a parole chiave oppure, con `--ai`,
   con un modello di Anthropic.
4. Sposta ogni documento nella cartella della sua categoria in `data/archive`.
5. Manda in `da_controllare` i documenti su cui il classificatore non è sicuro.
6. Manda in `errori` i file che non riesce a leggere, senza fermarsi.
7. Tiene un registro dei documenti elaborati in `data/registro.json`.

## Installazione

```bash
git clone https://github.com/matteochiuch/document-pipeline.git
cd document-pipeline
python -m venv .venv
source .venv/Scripts/activate
pip install -e .
```

Su macOS e Linux il venv si attiva con `source .venv/bin/activate`.

## Utilizzo

```bash
mkdir -p data/inbox
cp examples/*.txt data/inbox/
python -m document_pipeline.main
```

### Opzioni

- `--ai`: classifica con il modello AI invece che con le regole.
- `-v`, `--verbose`: mostra a schermo anche i messaggi di dettaglio.
- `--data-dir CARTELLA`: usa un'altra cartella dei dati (default: `data`).

### Log

Ogni esecuzione aggiunge i suoi messaggi a `data/logs/pipeline.log`,
compresi quelli di dettaglio che a schermo non compaiono.

## Classificazione con l'AI

Con l'opzione `--ai` la classificazione la fa un modello di Anthropic:
il modello sceglie la categoria, indica quanto è sicuro (alta, media, bassa)
e spiega il motivo. Va in revisione solo ciò su cui il modello stesso è incerto.

### Configurazione

1. Crea una chiave API su [console.anthropic.com](https://console.anthropic.com).
2. Copia il modello di configurazione e inserisci la tua chiave nel file `.env`:

```bash
cp .env.example .env
```

Il file `.env` resta solo sul tuo computer ed è escluso da Git.

### Utilizzo

```bash
python -m document_pipeline.main --ai
```

Il modello di default è `claude-haiku-5-5`. Si può cambiare con la
variabile `DOCUMENT_PIPELINE_MODEL` nel file `.env`.

### Come funziona

- Il modello risponde compilando uno schema fisso (categoria, confidenza,
  motivazione), poi validato con Pydantic.
- Se la chiamata fallisce o la risposta non è valida, il documento va in
  revisione: nessun documento viene perso.
- Le regole restano come controllo incrociato: un eventuale disaccordo
  viene solo registrato nel log, senza cambiare la decisione.

## Test

Per lo sviluppo, installa anche le dipendenze di test:

```bash
pip install -e ".[dev]"
pytest -v
```

I test non chiamano l'API: il classificatore AI viene provato con un client finto.

## Valutazione dell'accuratezza

La cartella `evaluation/` contiene un set di prova di 16 documenti sintetici,
in una sottocartella per categoria: il nome della cartella è la categoria giusta.

```bash
python -m document_pipeline.evaluate
python -m document_pipeline.evaluate --ai
python -m document_pipeline.evaluate --ai --model claude-sonnet-5-5
```

Il rapporto mostra l'accuratezza complessiva e per categoria e gli
**errori silenziosi**: documenti classificati male con confidenza alta,
che quindi non passerebbero dalla revisione.

| Classificatore | Accuratezza | Errori silenziosi | In revisione |
|---|---|---|---|
| Regole | 50% | 3 | 8 |
| AI (claude-haiku-5-5) | 100% | 0 | 1 |

Il set è piccolo e sintetico: i risultati vanno confermati su documenti reali.
