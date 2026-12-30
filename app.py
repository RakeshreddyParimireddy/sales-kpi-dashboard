"""The screen. It shows results but does not calculate them.

src/loader.py reads, cleans and filters the file. src/kpis.py calculates the
numbers. src/charts.py draws the charts. src/insights.py writes the summary.
"""

import json
import re
from pathlib import Path

import pandas as pd
import streamlit as st

from src import charts, insights, kpis, loader
from src.formats import month_name, percent, rupees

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


@st.cache_data(max_entries=5, ttl=3600, show_spinner="Calculating...")
def calculate(data, first_date, last_date):
    return kpis.calculate(data, first_date, last_date)


@st.cache_data(max_entries=5, ttl=3600, show_spinner=False)
def to_csv(data):
    # utf-8-sig lets Excel show ₹ and Indian languages correctly.
    return data.to_csv(index=False).encode("utf-8-sig")


# The facts depend on the data and the filters, so the same facts give the saved
# summary. An AIError is not saved, so the user can try again.
@st.cache_data(max_entries=200, ttl=86400, show_spinner="Writing the summary...")
def ai_summary(facts_text):
    return insights.write_summary(json.loads(facts_text))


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
            "kept in revenue but cannot be counted as orders, so the average "
            "order value may look too high."
        )
    if result.invalid_costs:
        st.warning(
            f"{result.invalid_costs:,} rows have a cost that is not a number. "
            "They are kept, and their cost is treated as missing."
        )


def show_cards(result, columns):
    """Show the KPI cards. Cards whose column is missing are left out."""
    periods = result.periods
    if periods.previous:
        compared = f"{month_name(periods.latest)} vs {month_name(periods.previous)}"
    else:
        compared = "Needs two full months"

    cards = [
        ("Revenue", rupees(result.revenue), "All selected rows"),
        ("Orders", f"{result.orders:,}", "Different order IDs"),
        ("Average order value", rupees(result.average_order_value),
         "Revenue ÷ orders"),
        ("Revenue growth", percent(result.growth_percent, "+"), compared),
    ]
    if "cost" in columns:
        coverage = percent(result.margin_coverage_percent)
        cards.append(("Profit margin", percent(result.margin_percent),
                      f"Rows with a cost cover {coverage} of revenue"))
    if "customer_id" in columns:
        cards.append(("Repeat customers",
                      percent(result.repeat_customer_percent),
                      "Customers with 2 or more orders"))

    st.subheader("KPIs")
    for start in range(0, len(cards), 2):  # two per line, so long amounts fit
        for area, (label, value, note) in zip(
            st.columns(2), cards[start:start + 2]
        ):
            area.metric(label, value, border=True)
            area.caption(note)

    if not periods.last_month_finished:
        st.info(
            f"{month_name(periods.last_date)} is not finished: the selected data "
            f"ends on {periods.last_date:%d %b %Y}. Growth and changes ignore this "
            "month. The other cards include it."
        )
    # A first month that starts late makes the month after it look too good.
    first = periods.first_date
    if periods.previous == first.replace(day=1) and first.day > 1:
        st.warning(
            f"The selected data starts on {first:%d %b %Y}, so {month_name(first)} may "
            "be incomplete and the growth may look too high."
        )


def choose_filters(data, key):
    """Show the sidebar filters. Returns (first date, last date, choices)."""
    first = data["order_date"].min().date()
    last = data["order_date"].max().date()
    # A new file, column or date setting gives new keys, so filters reset.
    key = f"{key}-{first}-{last}"

    with st.sidebar:
        st.header("Filters")
        limits = {"min_value": first, "max_value": last, "format": "DD/MM/YYYY"}
        start = st.date_input("From", first, key=f"{key}-from", **limits)
        end = st.date_input("To", last, key=f"{key}-to", **limits)
        choices = {}
        for field in ("region", "category"):
            if field in data:
                options = sorted(data[field].fillna(loader.BLANK).unique())
                choices[field] = st.multiselect(
                    LABELS[field], options, placeholder="All",
                    key=f"{key}-{field}-{'|'.join(options)}",
                )
    return start, end, choices


def show_charts(result):
    """Show the three charts. On a phone, columns stack under each other."""
    def draw(area, title, figure, name):
        area.subheader(title)
        area.plotly_chart(figure, config=charts.CONFIG, key=name)

    draw(st, "Revenue by month", charts.monthly_revenue(result.monthly), "month")

    left, right = st.columns(2)
    if "product" in result.breakdowns:
        products = result.breakdowns["product"]
        count = min(len(products), charts.TOP_PRODUCTS)
        title = f"Top {count} products by revenue" if count > 1 else "Top product"
        draw(left, title, charts.top_products(products), "products")
    else:
        left.info("Choose a product column below to see the top products.")

    periods = result.periods
    if "region" not in result.breakdowns:
        right.info("Choose a region column below to see changes by region.")
    elif not periods.previous:
        right.info("Changes by region need two full months.")
    else:
        regions = result.breakdowns["region"]
        draw(right, "Revenue change by region",
             charts.region_change(regions), "regions")
        note = f"{month_name(periods.latest)} vs {month_name(periods.previous)}"
        if len(regions) > charts.MAX_REGIONS:
            note += f". Only the {charts.MAX_REGIONS} biggest changes are shown."
        right.caption(note)


def show_summary(facts):
    """Show the "Write summary" button, the summary and the facts behind it."""
    st.subheader("Summary")
    facts_text = json.dumps(facts, ensure_ascii=False)
    # Remember summaries, so they stay on the screen after other clicks.
    saved = st.session_state.setdefault("summaries", {})

    if st.button("Write summary", type="primary"):
        try:
            saved[facts_text] = (ai_summary(facts_text), None)
        except insights.AIError as error:
            saved[facts_text] = (insights.simple_summary(facts), str(error))
    st.caption(
        f'The button sends only the totals under "Numbers used" to '
        f"{insights.AI_NAME}, never your rows, order IDs or customer IDs."
    )

    if facts_text in saved:
        summary, problem = saved[facts_text]
        if problem:
            st.info(f"{problem} This summary was made without AI.")
        if summary.wrong_numbers:
            st.warning(
                "Please check this summary. These numbers are not in the "
                f"facts: {plain(', '.join(summary.wrong_numbers))}"
            )
        with st.container(border=True):
            st.markdown(f"**{plain(summary.headline)}**")
            st.markdown("\n".join(f"- {plain(t)}" for t in summary.bullets))
            st.markdown("**To investigate**")
            st.markdown("\n".join(f"- {plain(t)}" for t in summary.investigate))
            if not problem:
                st.caption(
                    "Written by AI. The app checks that each number exists "
                    "in the facts, but not that each sentence is right."
                )
    with st.expander("Numbers used"):
        st.json(facts)


def plain(text):
    """Stop AI text from being shown as Markdown, links or images."""
    text = " ".join(text.split())
    # An invisible space stops web addresses from turning into links.
    text = re.sub(r"(://|www)", "\\1\u200b", text, flags=re.IGNORECASE)
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~$:&])", r"\\\1", text)


def show_tables(result):
    """Show the numbers behind the charts."""
    periods = result.periods
    latest = month_name(periods.latest) if periods.latest else "Latest month"
    previous = (
        month_name(periods.previous) if periods.previous else "Previous month"
    )
    names = ["Month"] + [LABELS[field] for field in result.breakdowns]
    tabs = st.tabs(names)

    monthly = result.monthly
    tabs[0].dataframe(
        pd.DataFrame({
            "Month": monthly["month"].map(month_name),
            "Revenue": monthly["revenue"].map(rupees),
            "Status": monthly["finished"].map(
                {True: "Full month", False: "Not finished"}
            ),
        }),
        hide_index=True,
    )
    for tab, (field, table) in zip(tabs[1:], result.breakdowns.items()):
        tab.dataframe(
            pd.DataFrame({
                LABELS[field]: table["name"],
                "Revenue (selected dates)": table["revenue"].map(rupees),
                latest: table["latest_revenue"].map(rupees),
                previous: table["previous_revenue"].map(rupees),
                "Change": table["change"].map(rupees),
                "Change %": table["change_percent"].map(
                    lambda value: percent(value, "+")
                ),
            }),
            hide_index=True,
        )


def main():
    st.set_page_config(page_title="Sales KPI Dashboard", layout="wide")
    st.title("Sales KPI Dashboard")
    # Keep a space at the top. We fill it below, once the data is clean.
    top = st.container()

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

    start, end, choices = choose_filters(result.data, key)
    if start > end:
        top.error('In the filters, "From" must not be later than "To".')
        return
    filtered = loader.filter_rows(result.data, start, end, choices)
    if filtered.empty:
        top.warning("No sales match these filters. Please widen them.")
        return

    # The cards, charts, tables and download all use the same filtered rows.
    numbers = calculate(filtered, start, end)
    with top:
        chosen_names = [name for names in choices.values() for name in names]
        st.caption(
            f"Showing {start:%d %b %Y} to {end:%d %b %Y}, "
            f"{', '.join(chosen_names) or 'all sales'}. "
            "Change the filters in the sidebar. On a phone, open it with the "
            "arrows at the top left."
        )
        show_cards(numbers, filtered.columns)
        show_summary(insights.build_facts(numbers, filtered.columns, choices))
        show_charts(numbers)
        with st.expander("See the numbers as tables"):
            show_tables(numbers)
        st.download_button(
            f"Download filtered data ({len(filtered):,} rows)",
            to_csv(filtered),
            file_name="filtered_sales.csv",
            mime="text/csv",
            on_click="ignore",  # downloading does not need a page reload
        )

    st.subheader("Cleaned data")
    st.write("The first 20 rows that match your filters:")
    st.dataframe(
        filtered.head(20),
        hide_index=True,
        column_config={
            "order_date": st.column_config.DateColumn(format="DD MMM YYYY")
        },
    )


main()
