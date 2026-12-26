# document-pipeline

[![tests](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[English](README.md) | **Italiano**

Pipeline in Python che classifica i documenti di una cartella, ne estrae i
dati e li archivia, con un riepilogo in Excel. Le categorie, i dati da
estrarre e i controlli di coerenza si personalizzano in un file di
configurazione.

Progetto di studio: tutti i documenti di esempio sono sintetici.

## Cosa fa

1. Rilegge le correzioni fatte dall'ultima esecuzione: valori modificati
   nell'Excel, categorie scelte durante la revisione, documenti spostati a mano.
2. Legge i file `.txt` della cartella `data/inbox`.
3. Riconosce i duplicati dal contenuto (impronta SHA-256), anche se hanno nomi diversi.
4. Classifica ogni documento in una delle categorie configurate ed estrae i
   suoi dati: con un modello AI di Anthropic (`--ai`) oppure, in modo molto
   più limitato, con regole a parole chiave.
5. Controlla che i dati estratti siano coerenti (per esempio imponibile + IVA
   = totale), senza usare il modello AI.
6. Archivia ogni documento nella cartella della sua categoria in `data/archive`,
   con accanto un file JSON con i suoi dati. Due documenti diversi con lo
   stesso nome non si sovrascrivono: il secondo diventa `nome_2.txt`.
7. Manda in `da_controllare` i documenti su cui il classificatore non è sicuro,
   quelli a cui mancano troppi dati obbligatori e quelli che non superano un
   controllo di coerenza.
8. Segna come "da completare" i documenti a cui manca qualche dato obbligatorio.
9. Manda in `errori` i file che non riesce a leggere, senza fermarsi.
10. Aggiorna il riepilogo `data/archive/riepilogo.xlsx`.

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
  motivazione, dati estratti, campi calcolati, campi mancanti e controlli
  non superati.
- **Un Excel di riepilogo** con un foglio per categoria (sempre presente,
  anche se vuoto) e uno per i documenti da controllare. Ogni foglio ha una
  colonna per campo, un link che apre il documento, la colonna "Da completare",
  una colonna "Nota" libera e le celle con valori **calcolati** dal modello
  colorate in giallo. Date e importi sono valori veri: si possono ordinare,
  filtrare e sommare. Il foglio dei documenti da controllare mostra anche i
  controlli di coerenza non superati. L'Excel viene rigenerato a ogni
  esecuzione con tutto l'archivio: se è aperto, il programma avvisa di
  chiuderlo.

## Correggere i risultati

Le correzioni si fanno dove l'utente lavora già, e non si perdono quando
l'Excel viene rigenerato. A ogni esecuzione, prima di elaborare i nuovi
documenti, il programma le rilegge:

- **I valori modificati nell'Excel** (nei fogli delle categorie) vengono
  salvati nell'archivio. Un valore corretto non è più colorato come calcolato,
  e un documento a cui sono stati aggiunti i dati mancanti non è più "da
  completare". Un valore non valido (per esempio un testo in un importo)
  viene ignorato e segnalato nel log.
- **Nel foglio dei documenti da controllare**, scrivendo il nome di una
  categoria nella colonna "Categoria corretta" il documento viene spostato in
  quella categoria. Se è la categoria proposta, i dati estratti restano;
  altrimenti il documento arriva "da completare", perché i campi della nuova
  categoria sono diversi.
- **I documenti spostati a mano** tra le cartelle dell'archivio vengono
  ritrovati grazie all'impronta, e la loro categoria viene aggiornata.
- **La colonna "Nota"** viene conservata così com'è.

Le righe vengono riconosciute grazie a una colonna ID nascosta, quindi i fogli
si possono ordinare e filtrare liberamente. Cancellare una riga non cancella
il documento. Ogni correzione viene aggiunta al file `data/correzioni.jsonl`
(data, documento, campo, valore vecchio e nuovo): una traccia di dove sbaglia
il modello. Tutto avviene in Python, senza chiamare il modello AI.

## Personalizzare le categorie

Le categorie sono nel file `categorie.yaml`, che si può modificare liberamente:
aggiungere, togliere o cambiare categorie e campi. Per ogni categoria si
indicano un nome, una descrizione per il modello AI e i campi da estrarre,
ciascuno con un tipo (`testo`, `data`, `importo`, `numero`, `elenco`, `si_no`),
una descrizione facoltativa e l'indicazione se è obbligatorio.

Per ogni categoria si possono aggiungere anche dei **controlli di coerenza**
(`controlli`), eseguiti dal programma sui dati estratti:

```yaml
controlli:
  - {tipo: somma, campi: [imponibile, iva], uguale_a: totale}
  - {tipo: date_in_ordine, prima: data_rilascio, dopo: data_scadenza}
```

- `somma`: la somma dei campi è uguale all'ultimo, con un centesimo di tolleranza;
- `date_in_ordine`: la prima data non viene dopo la seconda.

Un documento che non supera un controllo va in revisione, con una spiegazione
come `imponibile + iva (1000.00 + 220.00 = 1220.00) diverso da totale (1250.00)`.
Se manca uno dei campi, il controllo viene saltato.

Dopo ogni modifica, controlla il file:

```bash
python -m document_pipeline.config
```

Gli errori vengono spiegati in italiano, con la posizione nel file, compresi i
controlli che usano un campo inesistente o del tipo sbagliato. Il file di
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
- **I controlli di coerenza li fa il codice**, non il modello: i modelli
  linguistici non sono affidabili con i conti, e i controlli non costano token.
- **Nessun documento viene perso**: se la chiamata fallisce, il documento va
  in revisione.
- **Le regole fanno da controllo incrociato**: un disaccordo con il modello
  viene solo registrato nel log.
- **Prompt caching**: istruzioni e strumenti, uguali per ogni documento,
  vengono memorizzati dall'API e dalla seconda chiamata costano circa un
  decimo.

### Costi

Con `claude-haiku-5-5` e le 14 categorie di default, sui set di prova, ogni
documento usa circa 8.000 token letti dalla cache, 300–400 in ingresso e
300–350 in uscita: circa **0,03 centesimi di dollaro a documento**, cioè circa
30 centesimi ogni 1.000 documenti. Le correzioni e i controlli di coerenza
non costano nulla.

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

Ci sono due set di prova di documenti sintetici, in una sottocartella per
categoria. Accanto ai documenti, i file `.atteso.json` contengono i valori
attesi dei dati; più risposte accettabili si scrivono come `{"oppure": [...]}`.

- **`evaluation/`, set di sviluppo** (37 documenti): comprende casi di confine
  tra categorie simili (una ricevuta di taxi, un'offerta con lo spazio per la
  firma, una conferma d'ordine...). Le descrizioni delle categorie sono state
  migliorate guardando i suoi errori.
- **`evaluation_finale/`, set mai visto** (17 documenti): scritto in uno stile
  diverso (una fattura impaginata male, un preventivo dentro una mail, errori
  di OCR, documenti in inglese...). Non si usa mai per migliorare la
  configurazione: si misura solo all'inizio e alla fine di una tappa, per
  vedere come si comporta il programma con documenti che non ha mai visto.

```bash
python -m document_pipeline.evaluate
python -m document_pipeline.evaluate --ai
python -m document_pipeline.evaluate --ai --dataset evaluation_finale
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

| Classificatore                 | Sviluppo (37)  | Mai visto (17) | Errori silenziosi |
|--------------------------------|----------------|----------------|-------------------|
| Regole a parole chiave (base)  | 20 / 37 (54%)  | 9 / 17 (53%)   | 5 / 0             |
| AI (claude-haiku-5-5)          | 37 / 37 (100%) | 17 / 17 (100%) | 0 / 0             |

**Estrazione dei dati (AI)**

| Set di prova     | Campi | Giusti     | Inventati | Sbagliati | Mancati |
|------------------|-------|------------|-----------|-----------|---------|
| Sviluppo (37)    | 202   | 201 (99%)  | 1         | 0         | 0       |
| Mai visto (17)   | 97    | 95 (98%)   | 0         | 2         | 0       |

I risultati variano leggermente da un'esecuzione all'altra, perché il modello
non risponde sempre esattamente allo stesso modo: sul set di sviluppo tra 201
e 202 campi giusti, sul set mai visto tra 94 e 95. Sul set mai visto, uno dei
due valori sbagliati è un errore vero (un indirizzo email al posto del nome
del cliente); l'altro è una risposta giusta scritta con più parole del
previsto (vedi i limiti). I controlli di coerenza non hanno mandato in
revisione nessun documento con dati giusti.

## Limiti noti

- I set di prova sono piccoli e sintetici: i risultati vanno confermati su
  documenti reali.
- La valutazione confronta le parole in modo esatto: un valore giusto scritto
  in modo diverso (per esempio una descrizione più lunga della durata di un
  contratto) viene contato come sbagliato, se non è tra le risposte accettabili.
- Nei documenti senza data che citano altri documenti (per esempio una nota di
  credito che cita la fattura originale), il modello a volte prende la data
  del documento citato.
- I controlli di coerenza coprono solo le somme e l'ordine delle date.
- Vengono letti solo file di testo (`.txt`); PDF e scansioni non ancora.
- Gli importi sono numeri decimali (`float`), non `Decimal`: vanno bene per
  analisi e riepiloghi, non per calcoli contabili esatti.

## Licenza

[MIT](LICENSE)
