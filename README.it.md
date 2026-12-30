# document-pipeline

[![tests](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[English](README.md) | **Italiano**

Pipeline in Python che classifica i documenti di una cartella (file di
testo, PDF, scansioni e foto), ne estrae i dati e li archivia, con un
riepilogo in Excel. Le categorie, i dati da estrarre e i controlli di
coerenza si personalizzano in un file di configurazione.

Si può usare in due modi:

|                       | Skill di Claude                             | Riga di comando con l'API                        |
|-----------------------|---------------------------------------------|--------------------------------------------------|
| Chi legge i documenti | Claude, nell'app o in Claude Code           | un modello di Anthropic, tramite l'API           |
| Costo                 | compreso nel piano Claude, senza chiave API | circa 0,30 $ ogni 1.000 documenti (0,15 a lotti) |
| Volumi                | decine di documenti al giorno               | migliaia di documenti                            |
| Installazione         | ti guida Claude                             | Python, terminale e chiave API                   |

In entrambi i casi è lo stesso programma a controllare i risultati, archiviare
i documenti e preparare il riepilogo Excel. Chi usa la riga di comando può
lavorare anche da una [pagina locale](#la-pagina-locale) nel browser. In tutti e due i modi la
pipeline può funzionare [in automatico](#tutto-in-automatico), dalla mail
all'archivio.

Progetto di studio: tutti i documenti di esempio sono sintetici.

## Cosa fa

1. Rilegge le correzioni fatte dall'ultima esecuzione: valori modificati
   nell'Excel, categorie scelte durante la revisione, documenti spostati a mano.
2. Legge i documenti della cartella `data/inbox`: file di testo, PDF,
   scansioni e foto (`.txt`, `.pdf`, `.jpg`, `.png`).
3. Riconosce i duplicati dal contenuto (impronta SHA-256), anche se hanno nomi diversi.
4. Classifica ogni documento in una delle categorie configurate ed estrae i
   suoi dati con un modello AI: Claude stesso con la skill, oppure un modello
   di Anthropic tramite l'API con `--ai`. Le regole a parole chiave fanno lo
   stesso in modo molto più limitato, senza costi.
5. Controlla che i dati estratti siano coerenti (per esempio imponibile + IVA
   = totale), senza usare il modello AI.
6. Archivia ogni documento nella cartella della sua categoria in `data/archive`,
   con accanto un file JSON con i suoi dati. Due documenti diversi con lo
   stesso nome non si sovrascrivono: il secondo diventa `nome_2.txt`.
7. Manda in `da_controllare` i documenti su cui il classificatore non è sicuro,
   quelli a cui mancano troppi dati obbligatori e quelli che non superano un
   controllo di coerenza.
8. Segna come "da completare" i documenti a cui manca qualche dato obbligatorio.
9. Manda in `errori` i file che non riesce a leggere e i formati non
   supportati, spiegando il perché, senza fermarsi.
10. Aggiorna il riepilogo `data/archive/riepilogo.xlsx`.

## Usarlo come skill di Claude

Con la skill i documenti li legge Claude, con il tuo piano: niente chiave API e
nessun costo in più. Claude ti parla in modo semplice e lancia il programma al
posto tuo, quindi non serve il terminale.

**Installarla.** Scarica `document-pipeline.zip` dall'[ultima
release](https://github.com/matteochiuch/document-pipeline/releases/latest),
oppure crealo dal repository:

```bash
python scripts/crea_skill.py    # crea dist/document-pipeline.zip
```

In Claude apri **Personalizza > Skill**, clicca **+**, poi **Crea skill >
Carica una skill**, e scegli lo ZIP. Deve essere attiva l'esecuzione del codice
(**Impostazioni > Funzionalità**). Una skill aggiunta all'account Claude è
disponibile anche in Claude Code, se accedi con lo stesso account. Lo ZIP
contiene anche il programma, quindi non serve scaricare niente da GitHub.

**Usarla.** Chiedi con parole tue, per esempio:
- "Prepara l'archivio dei documenti": la prima volta Claude controlla Python,
  crea la cartella dell'archivio e installa quello che serve, spiegando ogni
  passo;
- "Archivia questi documenti" (con i file allegati), oppure "elabora i
  documenti della mia cartella inbox";
- "Perché questa fattura è tra quelle da controllare?";
- "Aggiungi una categoria per le bollette": Claude scrive la modifica a
  `categorie.yaml`, te la mostra e la salva solo dopo il tuo sì;
- "Il programma sbaglia sempre lo stesso campo": vedi sotto.

**Come funziona.** Il programma prepara il lavoro (`python -m
document_pipeline.skill prepara`): estrae il testo dei PDF, sceglie le pagine
delle scansioni e scrive le istruzioni per Claude, generate da
`categorie.yaml`, quindi le personalizzazioni valgono. Claude legge ogni
documento e scrive il risultato in un file JSON. Poi il programma controlla i
risultati esattamente come quelli dell'API (categoria, dati, campi
obbligatori, controlli di coerenza), archivia i documenti e aggiorna l'Excel
(`python -m document_pipeline.skill archivia`). Un documento senza risultato
resta nella inbox; un risultato non valido lo manda in revisione. Claude non
sposta mai i documenti e non modifica l'Excel da solo.

**Imparare dalle correzioni.** Le correzioni che fai nell'Excel vengono
annotate in `correzioni.jsonl`. `python -m document_pipeline.skill correzioni`
le raggruppa: gli errori **ripetuti** su almeno tre documenti diversi sono
candidati per migliorare la descrizione di un campo o di una categoria; i
casi **isolati** non bastano per cambiare le regole, perché una regola scritta
per un documento tende a peggiorare gli altri. Per un errore ripetuto Claude
propone una descrizione riscritta e più breve (riscrivere invece di aggiungere
tiene le descrizioni chiare), e la salva solo dopo la tua approvazione.

**Limiti.** Ogni documento usa una parte dei limiti del tuo piano, quindi la
skill va bene per decine di documenti al giorno, non migliaia. Nella chat web
di claude.ai l'archivio non sopravvive alla conversazione: Claude offre uno ZIP
dell'archivio da conservare e ricaricare la volta dopo. In Claude Code, o
nell'app desktop con l'accesso a una cartella, l'archivio resta sul computer.

## Installazione (riga di comando)

Serve Python 3.10 o successivo (3.11 per la [pagina locale](#la-pagina-locale)).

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

Con `--ai` serve una chiave API (vedi [Configurazione](#configurazione)).
Senza, il programma usa le regole a parole chiave, che non costano nulla ma
classificano soltanto, e solo i documenti con testo.

### Opzioni

- `--ai`: classifica ed estrae i dati con il modello AI (senza, usa le regole).
- `--batch`: usa il modello AI a lotti, a metà prezzo, con i risultati entro 24 ore
  (vedi [Grandi volumi](#grandi-volumi)).
- `--attendi`: con `--batch`, aspetta che il lotto finisca invece di fermarsi.
- `--stima`: stima il costo dei documenti nella inbox, senza elaborarli e senza
  usare token.
- `--inbox CARTELLA`: legge i documenti da un'altra cartella, per esempio una
  sincronizzata con OneDrive (default: `inbox` dentro la cartella dei dati).
- `--config FILE`: usa un altro file delle categorie (default: `categorie.yaml`).
- `--data-dir CARTELLA`: usa un'altra cartella dei dati (default: `data`).
- `--max-pages N`: manda al modello al massimo N pagine di una scansione (default: 5).
- `-v`, `--verbose`: mostra a schermo anche i messaggi di dettaglio.

Ogni esecuzione aggiunge i suoi messaggi a `data/logs/pipeline.log`.

## La pagina locale

Per chi preferisce il browser al terminale, per esempio un analista dati, c'è
una pagina che gira sul proprio computer, fatta con Streamlit. Serve Python
3.11 o successivo:

```bash
pip install -e ".[pagina]"
python -m document_pipeline.pagina
```

La pagina si apre all'indirizzo http://localhost:8501 e ha quattro schede:

- **Elabora**: aggiungi i documenti alla inbox, vedi la stima del costo,
  scegli tra le regole, il modello AI subito o i lotti a metà prezzo, e avvia;
- **Archivio**: i documenti archiviati, con i filtri per cartella e stato e i
  documenti da controllare; da qui si scarica il riepilogo Excel;
- **Costi**: quanto hai speso finora, per mese e per esecuzione, e il costo
  medio ogni 1.000 documenti;
- **Correzioni**: l'analisi delle correzioni, la stessa di `skill
  correzioni`, con gli errori ripetuti separati dai casi isolati.

Usa le stesse cartelle e le stesse regole della riga di comando; la cartella
dei dati, la inbox e il file delle categorie si cambiano nella barra laterale
(oppure all'avvio, con `python -m document_pipeline.pagina -- --data-dir
CARTELLA`). La pagina ascolta solo su `localhost`, quindi dagli altri computer
non si raggiunge, e le statistiche d'uso di Streamlit sono spente. Le
correzioni si fanno sempre nel riepilogo Excel, che il programma rilegge alla
prossima esecuzione.

![La scheda Archivio della pagina locale](docs/pagina.png)

## Documenti supportati

- **File di testo** (`.txt`, UTF-8).
- **PDF con testo**, generati da un programma: il testo viene estratto in
  Python, senza costi. Nei PDF lunghi le pagine vuote (una copertina senza
  testo, le pagine bianche) vengono saltate, e il testo viene raccolto fino a
  20.000 caratteri, circa 5.000 token.
- **Scansioni e foto**: PDF scansionati, file `.jpg` e `.png`. Non contengono
  testo, quindi vengono mandati al modello, che li legge. Le pagine bianche
  vengono saltate (il programma misura l'inchiostro di ogni pagina) e si
  mandano al massimo 5 pagine scritte, perché ogni pagina costa circa 2.000
  token.

Quando il modello vede solo alcune pagine di un documento lungo, glielo si
dice (per esempio "documento di 127 pagine: ti mostro le pagine 1, 4-6"). I
file che non si possono leggere (PDF protetti da password o rovinati,
immagini oltre i 5 MB, altri formati come Word) vanno in `errori`, con il
motivo nel log.

## Come arrivano i documenti

Il programma legge una sola cartella. Come ci arrivano i documenti lo decide
ogni azienda con gli strumenti che ha già, così il programma non ha bisogno di
accedere alla casella di posta di nessuno:

- **A mano**: si copiano i file nella inbox (con la skill nella chat web, si
  allegano alla conversazione).
- **Gmail**: con la skill e il connettore Gmail, Claude può scaricare nella
  inbox gli allegati delle mail che indichi (per esempio con un'etichetta).
- **Outlook / Microsoft 365**: un flusso di Power Automate "quando arriva una
  mail con allegati, salva gli allegati in una cartella di OneDrive", con la
  cartella sincronizzata sul computer (impostata su "Mantieni sempre su questo
  dispositivo") e indicata con `--inbox`. Escludere gli allegati incorporati
  evita di elaborare loghi e firme come documenti.
- **Google Workspace**: lo stesso schema con uno script di Google Apps Script
  che salva gli allegati delle mail con un'etichetta in una cartella di Drive,
  sincronizzata con Drive per desktop.

Lo stesso allegato arrivato due volte viene riconosciuto dall'impronta e
messo tra i duplicati.

## Tutto in automatico

Messi insieme, i passi qui sopra rendono automatica tutta la pipeline, dalla
mail all'archivio indicizzato:

1. **I documenti arrivano da soli** in una cartella del computer, con una delle
   ricette qui sopra (per esempio Power Automate che salva gli allegati delle
   mail in una cartella di OneDrive sincronizzata).
2. **Claude li elabora a un orario fisso.** Nell'app desktop di Claude dai a
   Claude l'accesso alla cartella dell'archivio e chiedigli di creare
   un'attività programmata, per esempio: "ogni mattina alle 8 archivia i
   documenti nuovi della inbox della mia cartella archivio". L'attività usa la
   skill e il tuo piano Claude, e non fa domande.
3. **L'archivio è pronto**: ogni documento nella cartella della sua categoria,
   l'Excel di riepilogo aggiornato, i duplicati messi da parte e i documenti
   incerti in `da_controllare`.

Restano a mano solo il controllo dei documenti da controllare e, dopo ogni
esecuzione, **svuotare la inbox**. Dall'app desktop Claude può copiare i file
nell'archivio ma non cancellarli dal computer, quindi gli originali restano
nella inbox. Lo dice anche il report alla fine di ogni esecuzione. Se ci si
dimentica non si perde niente: all'esecuzione successiva i documenti già
archiviati vengono riconosciuti e messi tra i duplicati. All'ora
dell'attività il computer deve essere acceso, con l'app di Claude aperta.

In una prova, un'attività programmata ha archiviato 4 documenti sintetici (un
CV, un contratto in PDF, un DDT scansionato e una fattura in inglese) con tutti
i 31 campi giusti, e ha messo da parte una copia del CV come duplicato, senza
nessuno davanti al computer.

Per chi è più tecnico c'è anche una strada del tutto senza interventi, che
svuota anche la inbox: la riga di comando con l'API, avviata dall'Utilità di
pianificazione di Windows (o da `cron` su macOS e Linux), per esempio ogni ora
con `python -m document_pipeline.main --ai --inbox CARTELLA`.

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

![Il foglio delle fatture nel riepilogo Excel](docs/riepilogo-excel.png)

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

## Classificazione ed estrazione con l'AI (riga di comando)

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

Scansioni e foto costano di più, perché il modello legge l'immagine: circa
2.000 token in ingresso per pagina, cioè circa 0,05 centesimi di dollaro per
una scansione di una pagina e circa 0,13 centesimi per una di cinque.

Ogni esecuzione con il modello AI viene annotata in `data/costi.jsonl`, con i
token usati e il loro costo; la [pagina locale](#la-pagina-locale) li somma.

### Grandi volumi

**Stimare prima di spendere.** `--stima` conta i documenti nella inbox (testi,
scansioni e loro pagine) e stima il costo, sia con l'elaborazione normale sia a
lotti. Non chiama l'API e non sposta nessun file. Sui 44 documenti del set di
sviluppo stima 0,0145 dollari; l'esecuzione vera è costata 0,0135.

```bash
python -m document_pipeline.main --stima
```

**Lotti a metà prezzo.** Con `--batch` i documenti vengono inviati alla
[Message Batches API](https://platform.claude.com/docs/en/build-with-claude/batch-processing),
dove ogni token costa la metà. I risultati arrivano di solito entro un'ora, al
massimo entro 24.

```bash
python -m document_pipeline.main --batch            # invia i documenti nuovi, poi si ferma
python -m document_pipeline.main --batch            # più tardi: raccoglie i risultati
python -m document_pipeline.main --batch --attendi  # invia e aspetta, controllando ogni minuto
```

- Mentre un lotto è in corso, i suoi documenti restano nella inbox, e il numero
  del lotto è salvato in `data/lotto_in_corso.json`. Ogni esecuzione con
  `--batch` raccoglie il lotto se è finito, poi invia i documenti nuovi.
- I documenti vengono archiviati esattamente come con l'elaborazione normale
  (cartelle, controlli, Excel). Due copie dello stesso file partono una volta sola.
- Nessun documento si perde: uno che arriva durante un lotto aspetta il
  successivo; un errore temporaneo o un lotto scaduto rimettono il documento in
  coda; una richiesta rifiutata dall'API manda il documento in revisione, perché
  riprovare non servirebbe.
- A lotti la cache dura un'ora invece di cinque minuti, e scriverla costa un po'
  di più: con pochi documenti il risparmio è minore (35% in una prova con tre
  documenti), con migliaia si avvicina al 50%.

**Tante categorie.** Ogni categoria aggiunge uno "strumento" alle istruzioni,
quindi più token in cache. Visto che i token in cache costano un decimo, il costo
cresce lentamente (stima fatta con `--stima`, documenti di testo di circa 800
caratteri):

| Categorie    | 1.000 documenti, normale | a lotti |
|--------------|--------------------------|---------|
| 14 (default) | 0,30 $                   | 0,15 $  |
| 27           | 0,38 $                   | 0,19 $  |
| 53           | 0,52 $                   | 0,26 $  |
| 105          | 0,82 $                   | 0,41 $  |

Oltre le 150 categorie circa le istruzioni superano i 100.000 token, la soglia
oltre la quale il listino fa pagare di più ogni token: a quel punto converrebbe
classificare in due passaggi (prima il gruppo di categorie, poi la categoria).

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
finto, e i PDF e le immagini che servono vengono creati al momento. La pagina
viene provata con lo strumento di test di Streamlit, senza browser: quei test
girano solo se Streamlit è installato (`pip install -e ".[dev,pagina]"`),
altrimenti vengono saltati. Girano anche in automatico su GitHub Actions, con
Python 3.10, 3.12 e 3.14, a ogni push su `main` e a ogni pull request; i test
della pagina con 3.12 e 3.14.

## Valutazione

Ci sono due set di prova di documenti sintetici, in una sottocartella per
categoria. Accanto ai documenti, i file `.atteso.json` contengono i valori
attesi dei dati; più risposte accettabili si scrivono come `{"oppure": [...]}`.

- **`evaluation/`, set di sviluppo** (44 documenti): comprende casi di confine
  tra categorie simili (una ricevuta di taxi, un'offerta con lo spazio per la
  firma, una conferma d'ordine...). Le descrizioni delle categorie sono state
  migliorate guardando i suoi errori.
- **`evaluation_finale/`, set mai visto** (22 documenti): scritto in uno stile
  diverso (una fattura impaginata male, un preventivo dentro una mail, errori
  di OCR, documenti in inglese...). Non si usa mai per migliorare la
  configurazione: si misura solo all'inizio e alla fine di una tappa, per
  vedere come si comporta il programma con documenti che non ha mai visto.

Entrambi i set comprendono versioni in PDF, scansionate e fotografate di
alcuni documenti, e due documenti lunghi (un PDF di 30 pagine e una
scansione di 12, con copertina, pagina bianca e indice). Li crea uno script
a partire dalle versioni di testo:

```bash
python scripts/crea_documenti_di_prova.py
```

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

| Classificatore                | Sviluppo (44)  | Mai visto (22) | Errori silenziosi |
|-------------------------------|----------------|----------------|-------------------|
| Regole a parole chiave (base) | 24 / 44 (55%)  | 10 / 22 (45%)  | 5 / 0             |
| AI (claude-haiku-5-5)         | 44 / 44 (100%) | 22 / 22 (100%) | 0 / 0             |

Le regole a parole chiave non sanno leggere scansioni e foto: quelle vanno
sempre in revisione.

**Estrazione dei dati (AI)**

| Set di prova   | Campi | Giusti     | Inventati | Sbagliati | Mancati |
|----------------|-------|------------|-----------|-----------|---------|
| Sviluppo (44)  | 250   | 250 (100%) | 0         | 0         | 0       |
| Mai visto (22) | 129   | 124 (96%)  | 1         | 4         | 0       |

**Per formato (AI, entrambi i set)**

| Formato                                   | Campi giusti |
|-------------------------------------------|--------------|
| PDF con testo (anche uno di 30 pagine)    | 37 / 37      |
| Scansioni e foto (anche una di 12 pagine) | 42 / 43      |

Il modello legge scansioni e foto bene quanto i testi: l'unica differenza
sulle scansioni è una risposta giusta scritta con più parole del previsto.

**Modalità skill.** In una prima prova completa della skill, Claude ha letto 5
documenti di sviluppo (un testo, un PDF, un PDF di 30 pagine, una foto e una
scansione) con 33 campi giusti su 33; il duplicato e un file non supportato li
ha gestiti il programma. In una seconda prova, con la skill caricata in Claude
e usata da una chat web nuova senza cartelle collegate, Claude ha archiviato
altri 3 documenti di sviluppo (un PDF con testo, una foto e una scansione) con
tutti i valori uguali a quelli attesi. Sono campioni piccoli: il modello usato
dipende dal piano dell'utente.

I risultati variano leggermente da un'esecuzione all'altra, perché il modello
non risponde sempre esattamente allo stesso modo. Sul set mai visto, un
valore sbagliato è un errore vero (un indirizzo email al posto del nome del
cliente) e tre sono risposte giuste formulate in modo diverso da quelle
attese (vedi i limiti). Il dato inventato è un caso di confine: una nota
spese con tre esercenti, in cui il modello ne ha scritti due in un campo
pensato per uno solo. I controlli di coerenza non hanno mandato in revisione
nessun documento con dati giusti.

## Limiti noti

- La skill usa una parte del piano Claude dell'utente per ogni documento: è
  pensata per decine di documenti al giorno. Nella chat web l'archivio dura
  solo quanto la conversazione, a meno di conservarne lo ZIP.
- I risultati dei lotti possono arrivare fino a 24 ore dopo, e i prezzi usati per
  costi e stime sono scritti in `costs.py` (solo `claude-haiku-5-5`): vanno
  aggiornati quando cambia il listino. La stima è approssimativa.
- I set di prova sono piccoli e sintetici: i risultati vanno confermati su
  documenti reali.
- La valutazione confronta le parole in modo esatto: un valore giusto scritto
  in modo diverso (per esempio una descrizione più lunga della durata di un
  contratto) viene contato come sbagliato, se non è tra le risposte accettabili.
- Dei documenti lunghi vengono lette solo le prime pagine utili: un dato che
  compare solo più avanti (per esempio un importo a pagina 80) non viene
  estratto.
- Le pagine bianche delle scansioni si riconoscono dalla quantità di
  inchiostro: una pagina con pochissime parole potrebbe essere saltata (la
  soglia è volutamente bassa).
- Le immagini oltre i 5 MB (un limite dell'API) non vengono elaborate, e i
  formati come Word (`.docx`) non sono ancora supportati.
- Quando un campo prevede un solo valore (un esercente) e il documento ne ha
  diversi, il modello può elencarli tutti.
- Nei documenti senza data che citano altri documenti (per esempio una nota di
  credito che cita la fattura originale), il modello a volte prende la data
  del documento citato.
- I controlli di coerenza coprono solo le somme e l'ordine delle date.
- Gli importi sono numeri decimali (`float`), non `Decimal`: vanno bene per
  analisi e riepiloghi, non per calcoli contabili esatti.

## Licenza

[MIT](LICENSE)
