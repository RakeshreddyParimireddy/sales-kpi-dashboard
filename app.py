"""The screen. All reading and cleaning happens in src/loader.py."""

from pathlib import Path

import streamlit as st

from src import loader

SAMPLE_FILE = Path(__file__).parent / "data" / "sample_sales.csv"
NOT_IN_FILE = "(not in my file)"
LABELS = {
    "order_date": "Order date",
    "order_id": "Order ID",
    "sales_amount": "Sales amount",
    "customer_id": "Customer ID",
    "product": "Product",
    "category": "Category",
    "region": "Region",
    "cost": "Cost",
}
HELP = {
    "sales_amount": "The total for the line, not the price of one unit.",
    "cost": "The total cost for the line, not the cost of one unit.",
}


# Streamlit runs this whole file again after every click. Caching keeps the
# last results, so the same file is not read and cleaned every time.
@st.cache_data(max_entries=5, ttl=3600, show_spinner="Reading the file...")
def read_file(content, filename):
    return loader.read_file(content, filename)


@st.cache_data(max_entries=5, ttl=3600, show_spinner="Cleaning the data...")
def clean(table, mapping, day_first):
    return loader.clean(table, mapping, day_first)


def set_sample(value):
    st.session_state.use_sample = value


def choose_file():
    """Show the upload box and sample button. Returns (content, name, key)."""
    uploaded = st.file_uploader(
        "Upload your sales file (.csv or .xlsx)",
        type=["csv", "xlsx"],
        on_change=set_sample,
        args=(False,),
    )
    st.button("Try sample data", on_click=set_sample, args=(True,))
    st.caption("Use only sample or public data. Do not upload private files.")

    if st.session_state.get("use_sample"):
        if not SAMPLE_FILE.exists():
            raise loader.LoadError("The sample file is missing.")
        return SAMPLE_FILE.read_bytes(), SAMPLE_FILE.name, "sample"
    if uploaded is not None:
        return uploaded.getvalue(), uploaded.name, uploaded.file_id
    return None


def choose_columns(table, key):
    """Show one dropdown per field, already set to our best guess."""
    guess = loader.guess_columns(list(table.columns))
    mapping = {}

    def dropdown(area, field, choices):
        choice = area.selectbox(
            LABELS[field],
            choices,
            index=choices.index(guess[field]) if guess[field] else 0,
            help=HELP.get(field),
            key=f"{key}-{field}",
        )
        mapping[field] = None if choice == NOT_IN_FILE else choice

    choices = [NOT_IN_FILE] + list(table.columns)
    st.subheader("Match your columns")
    st.write("We guessed these. Please correct any that are wrong.")
    st.markdown("**Required**")
    for area, field in zip(st.columns(3), loader.REQUIRED):
        dropdown(area, field, choices)
    st.markdown("**Optional**")
    for area, field in zip(st.columns(5), loader.OPTIONAL):
        dropdown(area, field, choices)

    day_first = st.radio(
        "How are dates such as 05/11/2026 written?",
        [True, False],
        format_func=lambda first: "Day first (5 November)" if first
        else "Month first (May 11)",
        horizontal=True,
        key=f"{key}-day-first",
    )
    return mapping, day_first


def show_report(result):
    """Show how many rows were kept, and how many were left out and why."""
    st.subheader("Data check")
    kept, excluded = len(result.data), len(result.excluded)
    for area, label, value in zip(
        st.columns(4),
        ["Rows in file", "Rows used", "Rows excluded", "Returns (kept)"],
        [result.total_rows, kept, excluded, result.returns],
    ):
        area.metric(label, f"{value:,}")

    st.dataframe(result.summary, hide_index=True)
    st.caption(
        "Each excluded row is counted once, under the first problem found. "
        "For duplicates, the first copy is kept. Returns are rows with a "
        "negative amount."
    )
    if excluded:
        with st.expander("See the excluded rows"):
            st.write("Data row 1 is the first row under the column names.")
            st.dataframe(result.excluded, hide_index=True)

    if result.other_order_fixes:
        st.warning(
            f"{result.other_order_fixes:,} invalid dates would be valid with "
            "the other day/month setting. Please check your choice above."
        )
    if result.missing_order_ids:
        st.warning(
            f"{result.missing_order_ids:,} rows have no order ID. They are "
            "kept, but cannot be counted as orders."
        )
    if result.invalid_costs:
        st.warning(
            f"{result.invalid_costs:,} rows have a cost that is not a number. "
            "They are kept, and their cost is treated as missing."
        )


def main():
    st.set_page_config(page_title="Sales KPI Dashboard", layout="wide")
    st.title("Sales KPI Dashboard")

    try:
        chosen = choose_file()
        if chosen is None:
            st.info("Upload a file or try the sample data to begin.")
            return
        content, filename, key = chosen
        table, note = read_file(content, filename)
    except loader.LoadError as error:
        st.error(str(error))
        return

    st.success(f"Loaded {filename}")
    if note:
        st.info(note)

    mapping, day_first = choose_columns(table, key)
    problem = loader.check_mapping(mapping)
    if problem:
        st.error(problem)
        return

    result = clean(table, mapping, day_first)
    show_report(result)
    if result.data.empty:
        st.error(
            "No usable rows are left. Please check the columns and the date "
            "setting above."
        )
        return

    st.subheader("Cleaned data")
    st.write("The first 20 rows:")
    st.dataframe(
        result.data.head(20),
        hide_index=True,
        column_config={
            "order_date": st.column_config.DateColumn(format="DD MMM YYYY")
        },
    )


main()
