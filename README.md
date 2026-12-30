# document-pipeline

[![tests](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**English** | [Italiano](README.it.md)

A Python pipeline that classifies the documents in a folder (text files,
PDFs, scans and photos), extracts their data and archives them, with an Excel
summary. Document categories, the data to extract and the consistency checks
are defined in a configuration file.

It can be used in two ways:

|                         | Claude skill                             | Command line with the API                          |
|-------------------------|------------------------------------------|----------------------------------------------------|
| Who reads the documents | Claude, in the Claude app or Claude Code | an Anthropic model, through the API                |
| Cost                    | included in your Claude plan, no API key | about $0.30 per 1,000 documents ($0.15 in batches) |
| Volumes                 | tens of documents a day                  | thousands of documents                             |
| Setup                   | Claude guides you                        | Python, terminal and an API key                    |

In both cases the same program checks the results, archives the documents and
builds the Excel summary. Command line users can also work from a
[local page](#the-local-page) in the browser. Either way, the whole pipeline
can run [fully automatically](#fully-automatic), from the email to the archive.

This is a study project: all sample documents are synthetic.

## What it does

1. Reads back the corrections made since the last run: values edited in the
   Excel summary, categories chosen during review, documents moved by hand.
2. Reads the documents in `data/inbox`: text files, PDFs, scans and photos
   (`.txt`, `.pdf`, `.jpg`, `.png`).
3. Detects duplicates by content (SHA-256 hash), even when file names differ.
4. Classifies each document into one of the configured categories and
   extracts its data with an AI model: Claude itself with the skill, or an
   Anthropic model through the API with `--ai`. Keyword rules do the same in a
   much more limited way, at no cost.
5. Checks that the extracted data is consistent (for example net amount + VAT
   = total), without using the AI model.
6. Archives each document in its category folder under `data/archive`, with a
   JSON file next to it containing its data. Two different documents with the
   same name never overwrite each other: the second one becomes `name_2.txt`.
7. Sends to `da_controllare` (to review) the documents the classifier is not
   sure about, those missing most of their required data, and those that fail
   a consistency check.
8. Flags as "to complete" the documents missing some required data.
9. Moves unreadable files and unsupported formats to `errori` (errors),
   explaining why, without stopping.
10. Updates the summary `data/archive/riepilogo.xlsx`.

## Use it as a Claude skill

With the skill, Claude reads the documents with your Claude plan: no API key
and no extra cost. Claude talks to you in plain language and runs the program
for you, so no terminal is needed.

**Install it.** Download `document-pipeline.zip` from the
[latest release](https://github.com/matteochiuch/document-pipeline/releases/latest),
or build it from the repository:

```bash
python scripts/crea_skill.py    # creates dist/document-pipeline.zip
```

In Claude, open **Customize > Skills**, click **+**, then **Create skill >
Upload a skill**, and choose the ZIP. Code execution must be on (**Settings >
Capabilities**). A skill added to your Claude account is also available in
Claude Code when you sign in with the same account. The ZIP contains the
program too, so nothing has to be downloaded from GitHub.

**Use it.** Ask in your own words, for example:
- "Set up the document archive" — the first time, Claude checks Python,
  creates the archive folder and installs what is needed, explaining each step;
- "Archive these documents" (with attached files), or "process the documents
  in my inbox folder";
- "Why is this invoice in the review folder?";
- "Add a category for utility bills" — Claude writes the change to
  `categorie.yaml` and shows it to you, and saves it only after your yes;
- "The program keeps getting the same field wrong" — see below.

**How it works.** The program prepares the work (`python -m
document_pipeline.skill prepara`): it extracts the text of PDFs, picks the
pages of scans and writes Claude's instructions, generated from
`categorie.yaml`, so customizations apply. Claude reads each document and
writes its result in a JSON file. The program then checks the results exactly
like the API's (category, data, required fields, consistency checks), archives
the documents and updates the Excel (`python -m document_pipeline.skill
archivia`). A document without a result stays in the inbox; an invalid result
sends it to review. Claude never moves documents or edits the Excel itself.

**Learning from corrections.** The corrections you make in the Excel are
logged in `correzioni.jsonl`. `python -m document_pipeline.skill correzioni`
groups them: errors **repeated** on at least three different documents are
candidates for a better field or category description; **isolated** cases are
not enough to change the rules, because a rule written for one document tends
to make the others worse. For a repeated error Claude proposes a rewritten,
shorter description (rewriting instead of appending keeps descriptions clear),
and writes it only after your approval.

**Limits.** Each document uses part of your plan's usage, so the skill suits
tens of documents a day, not thousands. In the web chat of claude.ai the
archive does not survive the conversation: Claude offers a ZIP of the archive
to keep and upload next time. In Claude Code, or in the desktop app with access
to a folder, the archive stays on your computer.

## Installation (command line)

Requires Python 3.10 or later (3.11 for the [local page](#the-local-page)).

```bash
git clone https://github.com/matteochiuch/document-pipeline.git
cd document-pipeline
python -m venv .venv
source .venv/Scripts/activate
pip install -e .
```

On macOS and Linux, activate the virtual environment with `source .venv/bin/activate`.

## Usage

```bash
mkdir -p data/inbox
cp examples/*.txt data/inbox/
python -m document_pipeline.main --ai
```

`--ai` needs an API key (see [Setup](#setup)). Without it the program uses the
keyword rules, which cost nothing but only classify, and only documents with
text.

### Options

- `--ai`: classify and extract data with the AI model (without it, keyword rules are used).
- `--batch`: use the AI model in batches, at half price, with results within 24 hours
  (see [Large volumes](#large-volumes)).
- `--attendi`: with `--batch`, wait for the batch to finish instead of stopping.
- `--stima`: estimate the cost of the documents in the inbox, without processing them
  and without using any tokens.
- `--inbox FOLDER`: read the documents from another folder, for example one
  synchronized with OneDrive (default: `inbox` inside the data folder).
- `--config FILE`: use another categories file (default: `categorie.yaml`).
- `--data-dir FOLDER`: use another data folder (default: `data`).
- `--max-pages N`: send at most N pages of a scan to the model (default: 5).
- `-v`, `--verbose`: also show detailed messages on screen.

Each run appends its messages to `data/logs/pipeline.log`.

## The local page

For those who prefer the browser to the terminal, for example data analysts,
there is a page that runs on your own computer, made with Streamlit. It needs
Python 3.11 or later:

```bash
pip install -e ".[pagina]"
python -m document_pipeline.pagina
```

The page opens at http://localhost:8501. Like the rest of the program it is in
Italian, and it has four tabs:

- **Elabora** (process): add documents to the inbox, see the estimated cost, choose
  between the rules, the AI model straight away or batches at half price, and
  start;
- **Archivio** (archive): the archived documents, with filters by folder and status and
  the documents to review; from here you can download the Excel summary;
- **Costi** (costs): how much has been spent so far, by month and by run, and the
  average cost per 1,000 documents;
- **Correzioni** (corrections): the analysis of the corrections, the same as `skill
  correzioni`, with repeated errors kept apart from isolated cases.

It uses the same folders and rules as the command line, and the data folder,
the inbox and the categories file can be changed in the sidebar (or at start,
with `python -m document_pipeline.pagina -- --data-dir FOLDER`). The page only
listens on `localhost`, so it cannot be reached from other computers, and
Streamlit's usage statistics are turned off. Corrections are still made in the
Excel summary, which the program reads back at the next run.

![The Archivio tab of the local page](docs/pagina.png)

## Supported documents

- **Text files** (`.txt`, UTF-8).
- **PDFs with text**, generated by a program: the text is extracted in
  Python, at no cost. In long PDFs, empty pages (a cover without text, blank
  pages) are skipped, and the text is collected up to 20,000 characters,
  about 5,000 tokens.
- **Scans and photos**: scanned PDFs, `.jpg` and `.png` files. They contain
  no text, so they are sent to the model, which reads them. Blank pages are
  skipped (the program measures the ink on each page), and at most 5 written
  pages are sent, because each page costs about 2,000 tokens.

When the model sees only some pages of a long document, it is told so (for
example "a 127-page document: these are pages 1, 4-6"). Files that cannot be
read (password-protected or damaged PDFs, images over 5 MB, other formats such
as Word) go to `errori` with the reason in the log.

## How documents arrive

The program reads a single folder. How documents get there is up to the tools
each company already has, so the program needs no access to anyone's mailbox:

- **By hand**: copy the files into the inbox (with the skill in the web chat,
  attach them to the conversation).
- **Gmail**: with the skill and the Gmail connector, Claude can download the
  attachments of the emails you indicate (for example with a label) into the
  inbox.
- **Outlook / Microsoft 365**: a Power Automate flow "when an email with
  attachments arrives, save the attachments to a OneDrive folder", with the
  folder synchronized on the computer (set to "Always keep on this device") and
  passed with `--inbox`. Excluding inline attachments avoids processing logos
  and signatures as documents.
- **Google Workspace**: the same pattern with a Google Apps Script that saves
  the attachments of labeled emails to a Drive folder, synchronized with Drive
  for desktop.

The same attachment arriving twice is recognized by its hash and set aside as
a duplicate.

## Fully automatic

Put together, the steps above make the whole pipeline automatic, from the
email to the indexed archive:

1. **Documents arrive by themselves** in a folder on your computer, with one of
   the recipes above (for example Power Automate saving email attachments to a
   synchronized OneDrive folder).
2. **Claude processes them at a fixed time.** In the Claude desktop app, give
   Claude access to the archive folder and ask it to create a scheduled task,
   for example: "every morning at 8, archive the new documents in the inbox of
   my archive folder". The task uses the skill and your Claude plan, and asks
   no questions.
3. **The archive is ready**: each document in its category folder, the Excel
   summary updated, duplicates set aside and uncertain documents in
   `da_controllare`.

The only manual steps are reviewing the documents to check and, after each
run, **emptying the inbox**. Through the desktop app Claude can copy files
into the archive but cannot delete them from your computer, so the originals
stay in the inbox. The report at the end of each run says so. Nothing is lost
if you forget: at the next run the documents already archived are recognized
and set aside among the duplicates. The computer must be on, with the Claude
app open, at the time of the task.

In a tested run, a scheduled task archived 4 synthetic documents (a CV, a PDF
contract, a scanned delivery note and an English invoice) with all 31 fields
correct, and set aside a copy of the CV as a duplicate, with no one at the
computer.

For technical users there is also a fully unattended option, which also empties
the inbox: the command line with the API, started by the Windows Task
Scheduler (or `cron` on macOS and Linux), for example every hour with
`python -m document_pipeline.main --ai --inbox FOLDER`.

## Output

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

- **A JSON file next to each document**, with category, confidence, reason,
  extracted data, calculated fields, missing fields and failed checks.
- **An Excel summary** with one sheet per category (always present, even when
  empty) and one for the documents to review. Each sheet has one column per
  field, a link that opens the document, a "to complete" column, a free "Nota"
  (note) column, and the values **calculated** by the model highlighted in
  yellow. Dates and amounts are real values: they can be sorted, filtered and
  summed. The review sheet also shows the failed consistency checks. The
  summary is rebuilt with the whole archive at every run; if it is open in
  Excel, the program asks to close it.

![The invoices sheet of the Excel summary](docs/riepilogo-excel.png)

## Correcting the results

Corrections are made where the user already works, and are never lost when
the summary is rebuilt. At every run, before processing new documents, the
program reads them back:

- **Values edited in the Excel** (in the category sheets) are saved to the
  archive. A corrected value is no longer highlighted as calculated, and a
  document whose missing data has been filled in is no longer "to complete".
  An invalid value (text in an amount, for example) is ignored and logged.
- **In the review sheet**, writing a category name in the "Categoria corretta"
  column moves the document to that category. If it is the proposed category,
  the extracted data is kept; otherwise the document arrives "to complete",
  because the fields of the new category are different.
- **Documents moved by hand** between the archive folders are found again by
  their hash, and their category is updated.
- The **"Nota" column** is kept as it is.

Rows are recognized by a hidden ID column, so the sheets can be sorted and
filtered freely. Deleting a row does not delete the document. Every
correction is appended to `data/correzioni.jsonl` (date, document, field, old
and new value): a record of where the model goes wrong. All of this happens in
Python, without calling the AI model.

## Customizing the categories

Categories are defined in `categorie.yaml`, which can be freely edited to add,
remove or change categories and fields. Each category has a name, a
description for the AI model and the fields to extract. Each field has a type
(`testo` text, `data` date, `importo` amount, `numero` number, `elenco` list,
`si_no` yes/no), an optional description and a flag for required fields.

Each category can also have **consistency checks** (`controlli`), run by the
program on the extracted data:

```yaml
controlli:
  - {tipo: somma, campi: [imponibile, iva], uguale_a: totale}
  - {tipo: date_in_ordine, prima: data_rilascio, dopo: data_scadenza}
```

- `somma` (sum): the sum of the fields equals the last one, within one cent;
- `date_in_ordine` (dates in order): the first date is not after the second.

A document that fails a check goes to review, with an explanation such as
`imponibile + iva (1000.00 + 220.00 = 1220.00) diverso da totale (1250.00)`.
A check is skipped when one of its fields is missing.

After every change, check the file:

```bash
python -m document_pipeline.config
```

Errors are explained (in Italian) with their position in the file, including
checks that use a missing field or a field of the wrong type. The default
file contains 14 categories for a typical company: invoices, expense receipts,
bank statements, quotes, purchase orders, delivery notes, contracts, insurance
policies, CVs, payslips, identity documents, certificates, minutes and other.

Tips for writing descriptions:
- say what does **not** belong to a category
  (for example "quotes are not invoices");
- use field descriptions to remove ambiguity
  (for example "only the job title, without the company") and to allow or
  forbid calculations ("do not calculate it from the transactions").

## AI classification and extraction (command line)

### Setup

1. Create an API key at [console.anthropic.com](https://console.anthropic.com).
2. Copy the configuration template and add your key to `.env`:

```bash
cp .env.example .env
```

The `.env` file stays on your computer and is excluded from Git. The default
model is `claude-haiku-5-5`; it can be changed with the
`DOCUMENT_PIPELINE_MODEL` variable in `.env`.

### How it works

- **One API call per document.** The model receives one "tool" per category,
  with the fields to fill in: choosing the tool classifies the document,
  filling it in extracts the data.
- **The model states how confident it is** about the category (high, medium,
  low) and why. Only what the model is unsure about goes to review.
- **Only data written in the document.** The model may calculate a value with
  arithmetic on numbers or dates written in the document (for example the net
  amount from the total and the VAT rate) and must declare it; it must never
  infer data through reasoning. If a value is missing, the field stays empty.
- **Extracted data is validated** with Pydantic: a date that is not a date or
  an amount that is not a number sends the document to review.
- **Consistency checks are done in code**, not by the model: language models
  are not reliable at arithmetic, and the checks cost no tokens.
- **No document is ever lost**: if the API call fails, the document goes to review.
- **Keyword rules act as a cross-check**: disagreements with the model are only logged.
- **Prompt caching**: instructions and tools, identical for every document,
  are cached by the API and cost about a tenth from the second call on.

### Costs

With `claude-haiku-5-5` and the 14 default categories, on the test sets each
document uses about 8,000 cached tokens, 300–400 input tokens and 300–350
output tokens: about **$0.0003 per document**, or about $0.30 per 1,000
documents. Corrections and consistency checks add no cost.

Scans and photos cost more, because the model reads the image: about 2,000
input tokens per page, that is about $0.0005 for a one-page scan and about
$0.0013 for a five-page one.

Every run with the AI model is logged in `data/costi.jsonl`, with the tokens
used and their cost; the [local page](#the-local-page) adds them up.

### Large volumes

**Estimate before spending.** `--stima` counts the documents in the inbox (texts,
scans and their pages) and estimates the cost, both with normal processing and in
batches. It calls no API and moves no file. On the 44 documents of the development
set it estimates $0.0145; the real run cost $0.0135.

```bash
python -m document_pipeline.main --stima
```

**Batches at half price.** With `--batch`, the documents are sent to the
[Message Batches API](https://platform.claude.com/docs/en/build-with-claude/batch-processing),
where every token costs half. Results usually arrive within an hour, at most
within 24.

```bash
python -m document_pipeline.main --batch            # sends the new documents, then stops
python -m document_pipeline.main --batch            # later: collects the results
python -m document_pipeline.main --batch --attendi  # sends and waits, checking every minute
```

- While a batch is in progress, its documents stay in the inbox, and the batch
  number is saved in `data/lotto_in_corso.json`. Each run with `--batch`
  collects the batch if it has finished, then sends the new documents.
- Documents are archived exactly as with normal processing (folders, checks,
  Excel). Two copies of the same file are sent only once.
- No document is lost: one that arrives during a batch waits for the next one;
  a temporary error or an expired batch puts the document back in the queue; a
  request the API rejects sends the document to review, since retrying would
  not help.
- In batches the cache lasts one hour instead of five minutes, and writing it
  costs a little more: with a few documents the saving is smaller (35% on a
  three-document test), with thousands it is close to 50%.

**Many categories.** Each category adds a "tool" to the instructions, so more
tokens in cache. Since cached tokens cost a tenth, the cost grows slowly
(estimated with `--stima`, text documents of about 800 characters):

| Categories   | 1,000 documents, normal | in batches |
|--------------|-------------------------|------------|
| 14 (default) | $0.30                   | $0.15      |
| 27           | $0.38                   | $0.19      |
| 53           | $0.52                   | $0.26      |
| 105          | $0.82                   | $0.41      |

Beyond about 150 categories the instructions exceed 100,000 tokens, where the
price list charges more per token: at that point it would be better to classify
in two steps (first the group of categories, then the category).

### Privacy

With `--ai`, the text of the documents is sent to the Anthropic API. The Excel
summary gathers the data of all documents in a single file, including personal
data (payslips, identity documents...): protect it like a confidential archive.

## Tests

```bash
pip install -e ".[dev]"
pytest -v
```

Tests never call the API: the AI classifier is tested with a fake client,
and the PDFs and images they need are created on the fly. The page is tested
with Streamlit's testing tool, without a browser: those tests run only if
Streamlit is installed (`pip install -e ".[dev,pagina]"`) and are skipped
otherwise. They also run automatically on GitHub Actions, on Python 3.10, 3.12 and 3.14,
at every push to `main` and on every pull request; the page tests run on 3.12
and 3.14.

## Evaluation

There are two test sets of synthetic documents, in one subfolder per
category. Next to the documents, `.atteso.json` files contain the expected
values of the data; several acceptable answers are written as
`{"oppure": [...]}`.

- **`evaluation/`, development set** (44 documents): includes edge cases
  between similar categories (a taxi receipt, a quote with a signature line,
  an order confirmation...). The category descriptions were improved by
  looking at its errors.
- **`evaluation_finale/`, held-out set** (22 documents): written in a
  different style (an invoice with a messy layout, a quote inside an email,
  OCR errors, English documents...). It is never used to improve the
  configuration: it is only measured at the start and at the end of a stage,
  to see how the program behaves on documents it has never seen.

Both sets include PDF, scanned and photographed versions of some documents,
and two long ones (a 30-page PDF and a 12-page scan, with cover, blank page
and index). They are created from the text versions by a script:

```bash
python scripts/crea_documenti_di_prova.py
```

```bash
python -m document_pipeline.evaluate
python -m document_pipeline.evaluate --ai
python -m document_pipeline.evaluate --ai --dataset evaluation_finale
python -m document_pipeline.evaluate --ai --model claude-sonnet-5-5
```

The report measures:
- **classification**: accuracy and **silent errors**, documents with the wrong
  category and high confidence, which would not be sent to human review;
- **extraction**: correct fields and three kinds of errors, from the most to
  the least severe: **invented** values (not in the document), **wrong** values
  and **missed** values;
- the **tokens** used, by type.

### Results

**Classification**

| Classifier               | Development (44) | Held-out (22)  | Silent errors |
|--------------------------|------------------|----------------|---------------|
| Keyword rules (baseline) | 24 / 44 (55%)    | 10 / 22 (45%)  | 5 / 0         |
| AI (claude-haiku-5-5)    | 44 / 44 (100%)   | 22 / 22 (100%) | 0 / 0         |

Keyword rules cannot read scans and photos: those always go to review.

**Data extraction (AI)**

| Test set         | Fields | Correct    | Invented | Wrong | Missed |
|------------------|--------|------------|----------|-------|--------|
| Development (44) | 250    | 250 (100%) | 0        | 0     | 0      |
| Held-out (22)    | 129    | 124 (96%)  | 1        | 4     | 0      |

**By format (AI, both sets)**

| Format                                     | Fields correct |
|--------------------------------------------|----------------|
| PDFs with text (including a 30-page one)   | 37 / 37        |
| Scans and photos (including a 12-page one) | 42 / 43        |

The model reads scans and photos as well as text: the only difference on
scans is a correct answer written with more words than expected.

**Skill mode.** In a first end-to-end run of the skill, Claude read 5
development documents (a text, a PDF, a 30-page PDF, a photo and a scan) and
got 33 of 33 fields right; the duplicate and an unsupported file were handled
by the program. A second run, with the skill uploaded to Claude and used from a
new web chat with no folder connected, archived 3 more development documents
(a text PDF, a photo and a scan) with every value matching the expected ones.
These are small samples: the model used depends on the user's plan.

Results vary slightly from run to run, because the model does not always
answer in exactly the same way. On the held-out set, one wrong value is a
real error (an email address instead of the customer's name) and three are
correct answers worded differently from the expected ones (see the
limitations). The invented value is an edge case: an expense report with
three merchants, where the model wrote two of them in a field meant for one.
The consistency checks sent no document with correct data to review.

## Known limitations

- The skill uses part of the user's Claude plan for every document: it is meant
  for tens of documents a day. In the web chat the archive lasts only for the
  conversation, unless the user keeps its ZIP.
- Batch results can take up to 24 hours, and the prices used for costs and
  estimates are written in `costs.py` (only `claude-haiku-5-5`): they must be
  updated when the price list changes. The estimate is approximate.
- The test sets are small and synthetic: results must be confirmed on real
  documents.
- The evaluation compares words exactly: a correct value written differently
  (for example a longer description of a contract's duration) is counted as
  wrong, unless it is listed among the acceptable answers.
- In long documents, only the first useful pages are read: data that appears
  only further on (an amount on page 80, for example) is not extracted.
- Blank pages of scans are recognized by the amount of ink: a page with very
  little writing could be skipped (the threshold is deliberately low).
- Images over 5 MB (an API limit) are not processed, and formats such as Word
  (`.docx`) are not supported yet.
- When a field is meant for a single value (one merchant) and the document
  has several, the model may list them all.
- On documents without a date that refer to other documents (a credit note
  that cites the original invoice, for example), the model sometimes takes
  the date of the cited document.
- Consistency checks cover sums and the order of dates only.
- Amounts are floats, not `Decimal`: fine for analysis and summaries, not for
  exact accounting.
- The program's messages, the categories file and the code comments are in Italian.

## License

[MIT](LICENSE)
