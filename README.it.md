# document-pipeline

[![tests](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[English](README.md) | **Italiano**

Pipeline in Python che classifica i documenti di una cartella, ne estrae i
dati e li archivia, con un riepilogo in Excel. Le categorie e i dati da
estrarre si personalizzano in un file di configurazione.

Progetto di studio: tutti i documenti di esempio sono sintetici.

## Cosa fa

1. Legge i file `.txt` della cartella `data/inbox`.
2. Riconosce i duplicati dal contenuto (impronta SHA-256), anche se hanno nomi diversi.
3. Classifica ogni documento in una delle categorie configurate ed estrae i
   suoi dati: con un modello AI di Anthropic (`--ai`) oppure, in modo molto
   più limitato, con regole a parole chiave.
4. Archivia ogni documento nella cartella della sua categoria in `data/archive`,
   con accanto un file JSON con i suoi dati. Due documenti diversi con lo
   stesso nome non si sovrascrivono: il secondo diventa `nome_2.txt`.
5. Manda in `da_controllare` i documenti su cui il classificatore non è sicuro
   e quelli a cui mancano troppi dati obbligatori.
6. Segna come "da completare" i documenti a cui manca qualche dato obbligatorio.
7. Manda in `errori` i file che non riesce a leggere, senza fermarsi.
8. Aggiorna il riepilogo `data/archive/riepilogo.xlsx`.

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
python -m document_pipeline.main --ai
```

### Opzioni

- `--ai`: classifica ed estrae i dati con il modello AI (senza, usa le regole).
- `--config FILE`: usa un altro file delle categorie (default: `categorie.yaml`).
- `--data-dir CARTELLA`: usa un'altra cartella dei dati (default: `data`).
- `-v`, `--verbose`: mostra a schermo anche i messaggi di dettaglio.

Ogni esecuzione aggiunge i suoi messaggi a `data/logs/pipeline.log`.

## Cosa produce

```
data/archive/
├── riepilogo.xlsx
├── fatture/
│   ├── fattura_45.txt
│   └── fattura_45.json
├── cv/
├── ...
└── da_controllare/
```

- **Un file JSON accanto a ogni documento**, con categoria, confidenza,
  motivazione, dati estratti, campi calcolati e campi mancanti.
- **Un Excel di riepilogo** con un foglio per categoria (sempre presente,
  anche se vuoto) e uno per i documenti da controllare. Ogni foglio ha una
  colonna per campo, un link che apre il documento, la colonna "Da completare"
  e le celle con valori **calcolati** dal modello colorate in giallo. Date e
  importi sono valori veri: si possono ordinare, filtrare e sommare.
  L'Excel viene rigenerato a ogni esecuzione con tutto l'archivio: se è aperto,
  il programma avvisa di chiuderlo.

## Personalizzare le categorie

Le categorie sono nel file `categorie.yaml`, che si può modificare liberamente:
aggiungere, togliere o cambiare categorie e campi. Per ogni categoria si
indicano un nome, una descrizione per il modello AI e i campi da estrarre,
ciascuno con un tipo (`testo`, `data`, `importo`, `numero`, `elenco`, `si_no`),
una descrizione facoltativa e l'indicazione se è obbligatorio.

Dopo ogni modifica, controlla il file:

```bash
python -m document_pipeline.config
```

Gli errori vengono spiegati in italiano, con la posizione nel file. Il file di
default contiene 14 categorie: fatture, note spese, estratti conto, preventivi,
ordini di acquisto, DDT, contratti, polizze, CV, buste paga, documenti
d'identità, certificati, verbali e altro.

Consigli per le descrizioni:
- conviene scrivere anche cosa **non** appartiene a una categoria
  (per esempio "i preventivi non sono fatture");
- nei campi, la descrizione serve a togliere ambiguità
  (per esempio "solo il nome del ruolo, senza l'azienda") e a permettere o
  vietare i calcoli ("non calcolarlo dai movimenti").

## Classificazione ed estrazione con l'AI

### Configurazione

1. Crea una chiave API su [console.anthropic.com](https://console.anthropic.com).
2. Copia il modello di configurazione e inserisci la tua chiave nel file `.env`:

```bash
cp .env.example .env
```

Il file `.env` resta solo sul tuo computer ed è escluso da Git. Il modello di
default è `claude-haiku-5-5`; si può cambiare con la variabile
`DOCUMENT_PIPELINE_MODEL` nel file `.env`.

### Come funziona

- **Una chiamata per documento.** Il modello riceve uno "strumento" per ogni
  categoria, con i campi da compilare: scegliendo lo strumento classifica il
  documento, compilandolo ne estrae i dati.
- **Il modello dichiara quanto è sicuro** della categoria (alta, media, bassa)
  e il perché. Va in revisione solo ciò su cui è incerto.
- **Solo dati scritti nel documento.** Il modello può calcolare un dato con
  un'operazione aritmetica su numeri o date scritti (per esempio l'imponibile
  da totale e aliquota) e deve dichiararlo; non deve mai dedurre dati con un
  ragionamento. Se un dato non c'è, il campo resta vuoto.
- **I dati vengono controllati** con Pydantic: una data che non è una data o un
  importo che non è un numero mandano il documento in revisione.
- **Nessun documento viene perso**: se la chiamata fallisce, il documento va
  in revisione.
- **Le regole fanno da controllo incrociato**: un disaccordo con il modello
  viene solo registrato nel log.
- **Prompt caching**: istruzioni e strumenti, uguali per ogni documento,
  vengono memorizzati dall'API e dalla seconda chiamata costano circa un
  decimo.

### Costi

Con `claude-haiku-5-5` e le 14 categorie di default, sul set di prova, ogni
documento usa circa 8.100 token letti dalla cache, 300 in ingresso e 300 in
uscita: circa **0,03 centesimi di dollaro a documento**, cioè circa 30
centesimi ogni 1.000 documenti.

### Privacy

Con `--ai` il testo dei documenti viene inviato all'API di Anthropic. Il
riepilogo Excel raccoglie in un solo file i dati di tutti i documenti, compresi
quelli personali (buste paga, documenti d'identità...): va protetto come un
archivio riservato.

## Test

```bash
pip install -e ".[dev]"
pytest -v
```

I test non chiamano l'API: il classificatore AI viene provato con un client
finto. Girano anche in automatico su GitHub Actions, con Python 3.10, 3.12 e
3.14, a ogni push su `main` e a ogni pull request.

## Valutazione

La cartella `evaluation/` contiene un set di prova di 37 documenti sintetici,
in una sottocartella per categoria, compresi casi di confine tra categorie
simili (una ricevuta di taxi, un'offerta con lo spazio per la firma, una
conferma d'ordine...). Accanto ai documenti, i file `.atteso.json` contengono
i valori attesi dei dati; più risposte accettabili si scrivono come
`{"oppure": [...]}`.

```bash
python -m document_pipeline.evaluate
python -m document_pipeline.evaluate --ai
python -m document_pipeline.evaluate --ai --model claude-sonnet-5-5
```

Il rapporto misura:
- la **classificazione**: accuratezza ed **errori silenziosi**, cioè documenti
  classificati male con confidenza alta, che non passerebbero dalla revisione;
- l'**estrazione**: campi giusti e tre tipi di errore, dal più grave al meno
  grave: dati **inventati** (il documento non li contiene), **sbagliati** e
  **mancati**;
- i **token** usati, divisi per tipo.

### Risultati

**Classificazione**

| Classificatore                 | Giusti         | Errori silenziosi |
|--------------------------------|----------------|-------------------|
| Regole a parole chiave (base)  | 20 / 37 (54%)  | 5                 |
| AI (claude-haiku-5-5)          | 37 / 37 (100%) | 0                 |

**Estrazione dei dati (AI)**

202 campi controllati: 202 giusti, 0 inventati, 0 sbagliati, 0 mancati.

## Limiti noti

- Il set di prova è piccolo e sintetico, e le descrizioni delle categorie sono
  state migliorate guardando i suoi errori: i risultati vanno confermati su
  documenti reali e mai visti.
- I modelli linguistici non sono affidabili con l'aritmetica a più passaggi:
  i controlli di coerenza sui dati calcolati sono ancora da fare.
- Vengono letti solo file di testo (`.txt`); PDF e scansioni non ancora.
- Gli importi sono numeri decimali (`float`), non `Decimal`: vanno bene per
  analisi e riepiloghi, non per calcoli contabili esatti.

## Licenza

[MIT](LICENSE)
