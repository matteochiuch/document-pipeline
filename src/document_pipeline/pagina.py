"""Una pagina locale per usare il programma dal browser, fatta con Streamlit.

Si avvia con:

    python -m document_pipeline.pagina

e si apre nel browser all'indirizzo http://localhost:8501. La pagina gira
sul computer di chi la avvia e non è raggiungibile da altri: legge e scrive
le stesse cartelle della riga di comando, con le stesse regole.
"""

import argparse
import logging
import os
import sys
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from document_pipeline.batch import STATE_NAME, load_state
from document_pipeline.config import ConfigError, load_config
from document_pipeline.corrections import analyze_corrections
from document_pipeline.costs import (
    PRICES_CHECKED, SPENDING_NAME, estimate_folder, format_cost, load_spending,
)
from document_pipeline.dashboard import (
    STATUSES, archive_rows, inbox_files, save_uploads, spending_summary, status_counts,
)
from document_pipeline.logging_config import setup_logging
from document_pipeline.main import run
from document_pipeline.pipeline import REVIEW_FOLDER
from document_pipeline.reader import DEFAULT_MAX_PAGES
from document_pipeline.registry import Registry
from document_pipeline.summary import SUMMARY_NAME

logger = logging.getLogger(__name__)

MODES = {
    "Regole: gratis, solo documenti con testo": "regole",
    "Modello AI, subito": "ai",
    "Modello AI a lotti: metà prezzo, risultati entro 24 ore": "lotti",
}


def page_args() -> argparse.Namespace:
    """Le cartelle passate all'avvio, dopo --: valori iniziali della barra laterale."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--inbox", default="")
    parser.add_argument("--config", default="categorie.yaml")
    args, _ = parser.parse_known_args()
    return args


def api_key_ready() -> bool:
    """True se nel file .env (o nell'ambiente) c'è una chiave API."""
    load_dotenv()
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    return bool(key) and key != "inserisci-qui-la-tua-chiave"


def model_name() -> str:
    from document_pipeline.ai_classifier import DEFAULT_MODEL

    return os.environ.get("DOCUMENT_PIPELINE_MODEL", DEFAULT_MODEL)


def processing_tab(data_dir: Path, inbox: Path, config) -> None:
    st.subheader("Documenti da elaborare")
    uploads = st.file_uploader(
        "Aggiungi documenti alla inbox (testi, PDF, JPG e PNG)",
        type=["txt", "pdf", "jpg", "jpeg", "png"], accept_multiple_files=True,
    )
    if uploads and st.button("Aggiungi alla inbox"):
        saved = save_uploads([(f.name, f.getvalue()) for f in uploads], inbox)
        st.success(f"{len(saved)} documenti aggiunti alla inbox.")

    files = inbox_files(inbox)
    st.write(f"Nella inbox (`{inbox}`) ci sono **{len(files)} documenti**.")
    if files:
        with st.expander("Vedi i file"):
            st.write("\n".join(f"- {path.name}" for path in files))

    state = load_state(data_dir / STATE_NAME)
    if state is not None:
        st.info(
            f"C'è un lotto in corso: {state.documents} documenti inviati il "
            f"{state.sent_at}. Elabora a lotti per raccogliere i risultati, se è finito."
        )
    if not files and state is None:
        return

    if files:
        st.subheader("Stima del costo")
        model = model_name()
        estimate = estimate_folder(inbox, config, DEFAULT_MAX_PAGES)
        columns = st.columns(3)
        columns[0].metric("Documenti", estimate.documents)
        columns[1].metric("Subito", format_cost(estimate.cost(model), model))
        columns[2].metric("A lotti", format_cost(estimate.cost(model, batch=True), model))
        st.caption(
            f"Stima approssimativa con {model} e i prezzi di {PRICES_CHECKED}: "
            "nessun token è stato usato. Scansioni e foto le legge solo il modello AI."
        )

    st.subheader("Elaborazione")
    choice = st.radio("Come elaborare", list(MODES))
    mode = MODES[choice]
    if mode != "regole" and not api_key_ready():
        st.warning("Per il modello AI serve la chiave API: copia .env.example in .env e inseriscila.")
        return
    if not st.button("Elabora", type="primary"):
        return

    setup_logging(data_dir / "logs" / "pipeline.log")
    with st.spinner("Elaborazione in corso..."):
        try:
            result = run(data_dir, inbox, config, mode)
        except SystemExit as error:  # per esempio la chiave API mancante
            st.error(str(error))
            return
    summary = result.summary
    columns = st.columns(5)
    columns[0].metric("Archiviati", summary.get("elaborati", 0))
    columns[1].metric("Da completare", summary.get("da_completare", 0))
    columns[2].metric("Da controllare", summary.get("da_controllare", 0))
    columns[3].metric("Duplicati", summary.get("duplicati", 0))
    columns[4].metric("Errori", summary.get("errori", 0))
    if result.corrections:
        st.write(f"Prima di elaborare ho letto {result.corrections} correzioni dall'Excel.")
    if mode == "lotti" and summary.get("in_attesa"):
        st.info(
            f"{summary['in_attesa']} documenti aspettano il lotto: torna più tardi "
            "e premi di nuovo Elabora, con i lotti, per raccogliere i risultati."
        )
    if result.usage is not None and result.usage.calls:
        st.write(
            f"Costo di questa elaborazione: **{format_cost(result.cost, result.model)}** "
            f"({result.usage.calls} documenti)."
        )


def archive_tab(data_dir: Path, config) -> None:
    registry = Registry(data_dir / "registro.json")
    if not registry.entries:
        st.write("L'archivio è vuoto: elabora qualche documento per iniziare.")
        return
    counts = status_counts(registry)
    columns = st.columns(len(counts))
    labels = {"archiviato": "Archiviati", "da completare": "Da completare", "da controllare": "Da controllare"}
    for column, (name, count) in zip(columns, counts.items()):
        column.metric(labels[name], count)

    options = ["tutte"] + config.names + [REVIEW_FOLDER]
    left, right = st.columns(2)
    category = left.selectbox("Cartella", options)
    statuses = right.multiselect("Stato", STATUSES, default=list(STATUSES))
    rows = archive_rows(
        registry, config, None if category == "tutte" else category, tuple(statuses),
    )
    st.dataframe(rows, hide_index=True)
    st.caption(
        "La tabella si legge e basta: le correzioni si fanno nel riepilogo Excel, "
        "che il programma rilegge alla prossima elaborazione."
    )
    excel = data_dir / "archive" / SUMMARY_NAME
    if excel.exists():
        st.download_button("Scarica il riepilogo Excel", excel.read_bytes(), file_name=SUMMARY_NAME)


def costs_tab(data_dir: Path) -> None:
    records = load_spending(data_dir / SPENDING_NAME)
    if not records:
        st.write("Ancora nessuna spesa: con le regole il programma non usa il modello AI.")
        return
    totals = spending_summary(records)
    columns = st.columns(3)
    columns[0].metric("Spesa totale", f"${totals['costo']:.4f}")
    columns[1].metric("Documenti letti dal modello", totals["documenti"])
    if totals["per_documento"] is not None:
        columns[2].metric("Ogni 1.000 documenti", f"${totals['per_documento'] * 1000:.2f}")
    if totals["senza_prezzo"]:
        st.caption(f"{totals['senza_prezzo']} esecuzioni con un modello senza prezzi in tabella.")
    st.write("Per mese")
    st.dataframe(
        [{"Mese": m["mese"], "Documenti": m["documenti"], "Costo ($)": m["costo"]}
         for m in totals["mesi"]],
        hide_index=True,
    )
    st.write("Tutte le esecuzioni, dalla più recente")
    st.dataframe([
        {
            "Data": r["data"].replace("T", " "), "Modello": r["modello"],
            "A lotti": "sì" if r["lotti"] else "no", "Documenti": r["documenti"],
            "Token in ingresso": r["input"], "Scritti in cache": r["cache_write"],
            "Letti dalla cache": r["cache_read"], "In uscita": r["output"],
            "Costo ($)": r["costo"],
        }
        for r in reversed(records)
    ], hide_index=True)


def corrections_tab(data_dir: Path, config) -> None:
    st.write(
        "Le correzioni fatte nell'Excel, raggruppate. Solo gli errori ripetuti su più "
        "documenti valgono una modifica a `categorie.yaml`: i casi isolati no."
    )
    minimum = st.number_input("Documenti minimi per un errore ripetuto", 2, 20, 3)
    st.code(analyze_corrections(data_dir / "correzioni.jsonl", config, int(minimum)), language=None)


def app() -> None:
    st.set_page_config(page_title="Document pipeline", layout="wide")
    st.title("Document pipeline")
    args = page_args()
    with st.sidebar:
        st.header("Cartelle")
        data_dir = Path(st.text_input("Cartella dei dati", args.data_dir))
        inbox_text = st.text_input("Inbox (vuoto: quella nella cartella dei dati)", args.inbox)
        config_path = st.text_input("File delle categorie", args.config)
    inbox = Path(inbox_text) if inbox_text else data_dir / "inbox"
    try:
        config = load_config(config_path)
    except ConfigError as error:
        st.error(str(error))
        return

    tabs = st.tabs(["Elabora", "Archivio", "Costi", "Correzioni"])
    with tabs[0]:
        processing_tab(data_dir, inbox, config)
    with tabs[1]:
        archive_tab(data_dir, config)
    with tabs[2]:
        costs_tab(data_dir)
    with tabs[3]:
        corrections_tab(data_dir, config)


def main() -> None:
    """Avvia Streamlit su questo file, passando le opzioni dopo --.

    La pagina ascolta solo su localhost, quindi dagli altri computer della
    rete non si raggiunge, e Streamlit non invia statistiche d'uso.
    """
    from streamlit.web import cli

    sys.argv = [
        "streamlit", "run", __file__,
        "--server.address", "localhost",
        "--browser.gatherUsageStats", "false",
        "--client.toolbarMode", "viewer",  # niente pulsante "Deploy": la pagina resta locale
        "--", *sys.argv[1:],
    ]
    sys.exit(cli.main())


if __name__ == "__main__":
    from streamlit import runtime

    if runtime.exists():
        app()  # dentro Streamlit: disegna la pagina
    else:
        main()  # da python -m: avvia Streamlit
