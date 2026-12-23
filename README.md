# document-pipeline

[![tests](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/matteochiuch/document-pipeline/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**English** | [Italiano](README.it.md)

A Python pipeline that classifies the documents in a folder, extracts their
data and archives them, with an Excel summary. Document categories and the
data to extract are defined in a configuration file.

This is a study project: all sample documents are synthetic.

## What it does

1. Reads the `.txt` files in `data/inbox`.
2. Detects duplicates by content (SHA-256 hash), even when file names differ.
3. Classifies each document into one of the configured categories and
   extracts its data, either with an Anthropic AI model (`--ai`) or, in a
   much more limited way, with keyword rules.
4. Archives each document in its category folder under `data/archive`, with a
   JSON file next to it containing its data. Two different documents with the
   same name never overwrite each other: the second one becomes `name_2.txt`.
5. Sends to `da_controllare` (to review) the documents the classifier is not
   sure about, and those missing most of their required data.
6. Flags as "to complete" the documents missing some required data.
7. Moves unreadable files to `errori` (errors) without stopping.
8. Updates the summary `data/archive/riepilogo.xlsx`.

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
  extracted data, calculated fields and missing fields.
- **An Excel summary** with one sheet per category (always present, even when
  empty) and one for the documents to review. Each sheet has one column per
  field, a link that opens the document, a "to complete" column, and the
  values **calculated** by the model highlighted in yellow. Dates and amounts
  are real values: they can be sorted, filtered and summed. The summary is
  rebuilt with the whole archive at every run; if it is open in Excel, the
  program asks to close it.

## Customizing the categories

Categories are defined in `categorie.yaml`, which can be freely edited to add,
remove or change categories and fields. Each category has a name, a
description for the AI model and the fields to extract. Each field has a type
(`testo` text, `data` date, `importo` amount, `numero` number, `elenco` list,
`si_no` yes/no), an optional description and a flag for required fields.

After every change, check the file:

```bash
python -m document_pipeline.config
```

Errors are explained (in Italian) with their position in the file. The default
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
- **No document is ever lost**: if the API call fails, the document goes to review.
- **Keyword rules act as a cross-check**: disagreements with the model are only logged.
- **Prompt caching**: instructions and tools, identical for every document,
  are cached by the API and cost about a tenth from the second call on.

### Costs

With `claude-haiku-5-5` and the 14 default categories, on the test set each
document uses about 8,100 cached tokens, 300 input tokens and 300 output
tokens: about **$0.0003 per document**, or about $0.30 per 1,000 documents.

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

The `evaluation/` folder contains a test set of 37 synthetic documents, in one
subfolder per category, including edge cases between similar categories (a
taxi receipt, a quote with a signature line, an order confirmation...). Next
to the documents, `.atteso.json` files contain the expected values of the
data; several acceptable answers are written as `{"oppure": [...]}`.

```bash
python -m document_pipeline.evaluate
python -m document_pipeline.evaluate --ai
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

| Classifier               | Correct        | Silent errors |
|--------------------------|----------------|---------------|
| Keyword rules (baseline) | 20 / 37 (54%)  | 5             |
| AI (claude-haiku-5-5)    | 37 / 37 (100%) | 0             |

**Data extraction (AI)**

202 fields checked: 202 correct, 0 invented, 0 wrong, 0 missed.

## Known limitations

- The test set is small and synthetic, and the category descriptions were
  improved by looking at its errors: results must be confirmed on real,
  unseen documents.
- Language models are not reliable at multi-step arithmetic: consistency
  checks on calculated values are still to be done.
- Only text files (`.txt`) are read; PDFs and scans are not supported yet.
- Amounts are floats, not `Decimal`: fine for analysis and summaries, not for
  exact accounting.
- The program's messages, the categories file and the code comments are in Italian.

## License

[MIT](LICENSE)
