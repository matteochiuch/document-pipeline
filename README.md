# document-pipeline

[![tests](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**English** | [Italiano](README.it.md)

A Python pipeline that classifies the documents in a folder, extracts their
data and archives them, with an Excel summary. Document categories, the data
to extract and the consistency checks are defined in a configuration file.

This is a study project: all sample documents are synthetic.

## What it does

1. Reads back the corrections made since the last run: values edited in the
   Excel summary, categories chosen during review, documents moved by hand.
2. Reads the `.txt` files in `data/inbox`.
3. Detects duplicates by content (SHA-256 hash), even when file names differ.
4. Classifies each document into one of the configured categories and
   extracts its data, either with an Anthropic AI model (`--ai`) or, in a
   much more limited way, with keyword rules.
5. Checks that the extracted data is consistent (for example net amount + VAT
   = total), without using the AI model.
6. Archives each document in its category folder under `data/archive`, with a
   JSON file next to it containing its data. Two different documents with the
   same name never overwrite each other: the second one becomes `name_2.txt`.
7. Sends to `da_controllare` (to review) the documents the classifier is not
   sure about, those missing most of their required data, and those that fail
   a consistency check.
8. Flags as "to complete" the documents missing some required data.
9. Moves unreadable files to `errori` (errors) without stopping.
10. Updates the summary `data/archive/riepilogo.xlsx`.

## Installation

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

### Options

- `--ai`: classify and extract data with the AI model (without it, keyword rules are used).
- `--config FILE`: use another categories file (default: `categorie.yaml`).
- `--data-dir FOLDER`: use another data folder (default: `data`).
- `-v`, `--verbose`: also show detailed messages on screen.

Each run appends its messages to `data/logs/pipeline.log`.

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

## AI classification and extraction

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

### Privacy

With `--ai`, the text of the documents is sent to the Anthropic API. The Excel
summary gathers the data of all documents in a single file, including personal
data (payslips, identity documents...): protect it like a confidential archive.

## Tests

```bash
pip install -e ".[dev]"
pytest -v
```

Tests never call the API: the AI classifier is tested with a fake client.
They also run automatically on GitHub Actions, on Python 3.10, 3.12 and 3.14,
at every push to `main` and on every pull request.

## Evaluation

There are two test sets of synthetic documents, in one subfolder per
category. Next to the documents, `.atteso.json` files contain the expected
values of the data; several acceptable answers are written as
`{"oppure": [...]}`.

- **`evaluation/`, development set** (37 documents): includes edge cases
  between similar categories (a taxi receipt, a quote with a signature line,
  an order confirmation...). The category descriptions were improved by
  looking at its errors.
- **`evaluation_finale/`, held-out set** (17 documents): written in a
  different style (an invoice with a messy layout, a quote inside an email,
  OCR errors, English documents...). It is never used to improve the
  configuration: it is only measured at the start and at the end of a stage,
  to see how the program behaves on documents it has never seen.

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

| Classifier               | Development (37) | Held-out (17)  | Silent errors |
|--------------------------|------------------|----------------|---------------|
| Keyword rules (baseline) | 20 / 37 (54%)    | 9 / 17 (53%)   | 5 / 0         |
| AI (claude-haiku-5-5)    | 37 / 37 (100%)   | 17 / 17 (100%) | 0 / 0         |

**Data extraction (AI)**

| Test set         | Fields | Correct    | Invented | Wrong | Missed |
|------------------|--------|------------|----------|-------|--------|
| Development (37) | 202    | 201 (99%)  | 1        | 0     | 0      |
| Held-out (17)    | 97     | 95 (98%)   | 0        | 2     | 0      |

Results vary slightly from run to run, because the model does not always
answer in exactly the same way: on the development set between 201 and 202
correct fields, on the held-out set between 94 and 95. On the held-out set,
one of the two wrong values is a real error (an email address instead of the
customer's name); the other is a correct answer written with more words than
expected (see the limitations). The consistency checks sent no document with
correct data to review.

## Known limitations

- The test sets are small and synthetic: results must be confirmed on real
  documents.
- The evaluation compares words exactly: a correct value written differently
  (for example a longer description of a contract's duration) is counted as
  wrong, unless it is listed among the acceptable answers.
- On documents without a date that refer to other documents (a credit note
  that cites the original invoice, for example), the model sometimes takes
  the date of the cited document.
- Consistency checks cover sums and the order of dates only.
- Only text files (`.txt`) are read; PDFs and scans are not supported yet.
- Amounts are floats, not `Decimal`: fine for analysis and summaries, not for
  exact accounting.
- The program's messages, the categories file and the code comments are in Italian.

## License

[MIT](LICENSE)
