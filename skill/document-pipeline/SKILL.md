---
name: document-pipeline
description: Classifica e archivia documenti aziendali (fatture, scontrini, contratti, CV, buste paga, documenti d'identità e altri), ne estrae i dati e aggiorna un riepilogo Excel, leggendo testi, PDF, scansioni e foto. Usala quando l'utente chiede di elaborare, smistare, archiviare o estrarre dati da documenti o allegati, di preparare l'archivio la prima volta, di cambiare le categorie o i campi, di capire perché un documento è da controllare o di migliorare le regole partendo dalle correzioni.
---

# Archivio documenti

Con questa skill sei tu, Claude, a leggere i documenti: usi il piano dell'utente,
senza chiavi API e senza costi aggiuntivi. Il programma Python incluso fa il
resto: prepara il lavoro, controlla i tuoi risultati (categoria, dati, coerenza),
archivia i documenti nelle cartelle, aggiorna l'Excel e tiene il registro.

Regole fisse:
- Non chiedere mai una chiave API e non usare la modalità `--ai` o `--batch`: in
  questa skill il lavoro del modello lo fai tu.
- Non spostare, rinominare o modificare a mano i documenti, l'Excel o il
  registro: lo fa il programma. Tu scrivi solo i file dei risultati e, con
  l'approvazione dell'utente, il file delle categorie.
- Parla con l'utente in modo semplice: spiega cosa stai per fare e riferisci i
  risultati in parole sue, senza mostrare comandi se non li chiede.

## Dove si trova il programma

`SKILL_DIR` è la cartella di questa skill: in Claude Code e nell'app desktop è
`${CLAUDE_SKILL_DIR}`; nella chat di claude.ai è la cartella in cui è stata
copiata (contiene questo file). Il programma è in `SKILL_DIR/scripts`, e ogni
comando si lancia così:

```bash
PYTHONPATH="SKILL_DIR/scripts" python -m document_pipeline.skill COMANDO --data-dir ARCHIVIO --config ARCHIVIO/categorie.yaml
```

`ARCHIVIO` è la cartella dei dati dell'utente (vedi il setup). Su Windows, se
`python` non esiste, prova `py`; su macOS e Linux, `python3`. Con il venv del
setup usa il suo Python: `ARCHIVIO/.venv/bin/python` (macOS e Linux) oppure
`ARCHIVIO\.venv\Scripts\python.exe` (Windows).

## Setup (la prima volta)

Fallo quando l'utente chiede di iniziare, o quando un comando fallisce perché
manca qualcosa. Spiega ogni passo prima di farlo.

1. **Capisci dove stai lavorando.**
   - Claude Code o app desktop con accesso alle cartelle del computer:
     l'archivio resta sul computer dell'utente da una volta all'altra.
   - Chat di claude.ai senza accesso al computer: lavori nel tuo ambiente
     di esecuzione, e l'archivio sparisce a fine conversazione. Dillo
     all'utente, e alla fine di ogni lavoro offrigli lo ZIP della cartella
     `ARCHIVIO` da conservare (la volta dopo gli chiederai di caricarlo).
2. **Python 3.10 o più recente.** Controlla con `python --version` (o `py`,
   `python3`). Se manca sul computer dell'utente, spiegagli come installarlo
   da https://www.python.org/downloads/ (su Windows, spuntare "Add python.exe
   to PATH") e aspetta che lo faccia: non installare programmi sul suo
   computer senza il suo permesso.
3. **La cartella dell'archivio.** Chiedi all'utente dove vuole l'archivio
   (proponi `Documenti/Archivio documenti`) e creala, con dentro `inbox`.
4. **Le librerie**, in un ambiente separato dentro l'archivio, per non toccare
   il resto del computer:
   ```bash
   python -m venv ARCHIVIO/.venv
   ARCHIVIO/.venv/bin/python -m pip install "pydantic>=2" "pyyaml>=6" "openpyxl>=3.1" "pypdf>=5" "pillow>=10.1"
   ```
   Nella chat di claude.ai basta `pip install` delle stesse librerie (aggiungi
   `--break-system-packages` se richiesto), senza venv.
5. **Le categorie.** Copia `SKILL_DIR/categorie.yaml` in `ARCHIVIO/categorie.yaml`
   (solo se non c'è già: è la copia personale dell'utente) e controllala:
   ```bash
   PYTHONPATH="SKILL_DIR/scripts" python -m document_pipeline.config ARCHIVIO/categorie.yaml
   ```
6. **Prova.** Lancia `prepara`: deve rispondere "Documenti da leggere: 0".
7. **Come arrivano i documenti.** Chiedi all'utente da dove arrivano e
   aiutalo con una di queste strade (dettagli in fondo): a mano nella
   cartella `inbox`; allegati di Gmail presi da te con il connettore Gmail;
   una cartella di OneDrive o Google Drive riempita in automatico.
8. **Promemoria.** Scrivi in `ARCHIVIO/LEGGIMI.txt` dove sono archivio,
   inbox e categorie, così la volta dopo li ritrovi (se non sai dov'è
   l'archivio, chiedilo all'utente).

## Elaborare i documenti

1. **Prepara**: `... skill prepara --data-dir ARCHIVIO --config ARCHIVIO/categorie.yaml`
   (aggiungi `--inbox CARTELLA` se i documenti arrivano in un'altra cartella).
   Il comando sistema subito duplicati e file illeggibili, scrive le istruzioni
   in `ARCHIVIO/skill/istruzioni.md` e l'elenco dei documenti in
   `ARCHIVIO/skill/lavoro.json`. I documenti restano nella inbox.
2. **Leggi le istruzioni** in `istruzioni.md` (categorie, campi, regole e
   formato del risultato) e seguile alla lettera. Sono generate dal file delle
   categorie: valgono le personalizzazioni dell'utente.
3. **Per ogni documento dell'elenco** apri il file `leggi` (testo, PDF o
   immagine: leggilo tu, guardando davvero le immagini) e scrivi il risultato
   JSON nel file `risultato`. Non inventare dati: se un dato non c'è, null.
   Se c'è una `nota` (documento lungo di cui vedi solo alcune pagine), tienine
   conto.
4. **Archivia**: `... skill archivia --data-dir ARCHIVIO --config ARCHIVIO/categorie.yaml`
   (con lo stesso `--inbox`, se l'hai usato). Il comando legge anche le
   correzioni fatte dall'utente nell'Excel, controlla i tuoi risultati,
   archivia e aggiorna l'Excel. I documenti senza risultato restano nella inbox.
5. **Riferisci** in poche frasi: quanti archiviati e dove, quali da completare
   (con i dati mancanti), quali da controllare e perché. Offri di aprire o
   inviare l'Excel `ARCHIVIO/archive/riepilogo.xlsx`.

Molti documenti: ogni documento letto consuma un po' del piano dell'utente.
Oltre una trentina, dillo all'utente e procedi a gruppi di 20: leggi un gruppo,
archivia, poi passa al successivo, così il lavoro fatto è salvato. Per migliaia
di documenti al giorno questa skill non è adatta: il programma ha una modalità
con l'API di Anthropic, a pagamento, descritta nel README del progetto.

## Spiegare un documento da controllare

Accanto a ogni documento archiviato c'è un file JSON con gli stessi dati
dell'Excel: categoria, confidenza, motivazione, dati, campi mancanti e
controlli non superati. Per un documento in `ARCHIVIO/archive/da_controllare`
leggi il suo JSON e spiega il motivo: categoria incerta, troppi dati mancanti,
dati non validi o un controllo di coerenza non superato (per esempio
"imponibile + iva diverso da totale").

L'utente corregge nell'Excel, non nei file:
- nei fogli delle categorie può cambiare i valori e scrivere nella colonna Nota;
- nel foglio `da_controllare` può scrivere la categoria giusta nella colonna
  "Categoria corretta";
- può anche spostare un documento in un'altra cartella dell'archivio.
Il comando `archivia` legge queste correzioni la volta successiva. L'Excel deve
essere chiuso quando lanci i comandi.

## Cambiare categorie e campi

Il file è `ARCHIVIO/categorie.yaml`; il suo formato è spiegato nei commenti in
cima al file. Per ogni modifica:
1. leggi il file e scrivi la modifica proposta (la parte nuova o cambiata);
2. mostrala all'utente in parole semplici e **aspetta il suo sì**;
3. scrivila, poi controlla il file con il comando `document_pipeline.config`;
   se c'è un errore, correggilo e ricontrolla;
4. ricorda all'utente che le categorie nuove valgono per i documenti nuovi.

Per scrivere bene le descrizioni:
- di' anche cosa **non** appartiene alla categoria ("i preventivi non sono
  fatture");
- usa le descrizioni dei campi per togliere ambiguità ("solo il nome del
  ruolo, senza l'azienda") e per permettere o vietare i calcoli;
- nomi di categorie e campi in minuscolo, con il trattino basso;
- quando migliori una descrizione, **riscrivila** in modo più chiaro e breve
  invece di aggiungere frasi in fondo: descrizioni lunghe e piene di eccezioni
  peggiorano i risultati.

## Migliorare le regole dalle correzioni

Quando l'utente chiede perché il programma sbaglia, o vuole migliorarlo:
1. lancia `... skill correzioni --data-dir ARCHIVIO --config ARCHIVIO/categorie.yaml`;
2. guarda solo gli **errori ripetuti** (almeno 3 documenti diversi): per
   ognuno capisci cosa hanno in comune gli esempi e proponi la descrizione
   riscritta del campo o della categoria, spiegando quali errori risolve;
3. i **casi isolati** non bastano per cambiare le regole: dillo all'utente
   (cambiare le regole per un caso solo rischia di peggiorare gli altri);
4. segui la procedura "Cambiare categorie e campi": la modifica la scrivi tu,
   ma solo dopo il sì dell'utente.

## Come arrivano i documenti

- **A mano**: l'utente copia i file nella cartella `inbox` (nella chat di
  claude.ai, li allega alla conversazione e tu li metti nella inbox).
- **Gmail**: se il connettore Gmail è attivo, puoi cercare le mail con
  allegati (per esempio con un'etichetta concordata con l'utente), scaricare
  gli allegati e salvarli nella inbox. Ignora le immagini incorporate nelle
  mail, come loghi e firme.
- **Outlook / Microsoft 365**: un flusso di Power Automate "quando arriva una
  mail con allegati, salva gli allegati in una cartella di OneDrive", con la
  cartella sincronizzata sul computer (impostata su "Mantieni sempre su questo
  dispositivo") e usata con `--inbox`. Nel flusso conviene escludere gli
  allegati incorporati (loghi e firme).
- **Google Drive**: lo stesso schema con uno script di Google Apps Script che
  salva gli allegati delle mail con un'etichetta in una cartella di Drive,
  sincronizzata con Drive per desktop.

I formati letti sono `.txt`, `.pdf`, `.jpg`, `.png`; gli altri finiscono nella
cartella `errori` con il motivo. Lo stesso documento arrivato due volte viene
riconosciuto e messo tra i duplicati.

## Privacy

I documenti li leggi tu, nella conversazione con l'utente. L'Excel riunisce i
dati di tutti i documenti, compresi quelli personali (buste paga, documenti
d'identità): ricorda all'utente di custodirlo come un archivio riservato.
