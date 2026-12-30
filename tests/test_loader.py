"""Reading, column matching, cleaning and filtering."""

import io
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from src import loader

MESSY_FILE = Path(__file__).parent.parent / "data" / "messy_sales.csv"


def load(content, filename="test.csv", day_first=True):
    """Read, guess the columns and clean, like the app does."""
    table, _ = loader.read_file(content, filename)
    mapping = loader.guess_columns(list(table.columns))
    return loader.clean(table, mapping, day_first)


def counts(result):
    return dict(zip(result.summary["Reason"], result.summary["Rows excluded"]))


# ---------- The messy file ----------

def test_messy_file_counts():
    # Counted by hand in data/messy_sales.csv.
    result = load(MESSY_FILE.read_bytes())
    assert counts(result) == {
        "Empty row": 0,
        "Missing date": 4,
        "Invalid date": 2,
        "Missing amount": 2,
        "Invalid amount": 1,
        "Exact duplicate": 3,
    }
    assert result.total_rows == 50
    assert len(result.data) == 38
    assert len(result.excluded) == 12
    assert result.returns == 2


def test_messy_file_columns_are_guessed():
    table, _ = loader.read_file(MESSY_FILE.read_bytes(), "messy.csv")
    assert loader.guess_columns(list(table.columns)) == {
        "order_date": "Order Dt",
        "order_id": "Invoice No",
        "sales_amount": "Total Amt (INR)",
        "customer_id": "Cust Code",
        "product": "Item",
        "category": "Dept",
        "region": "Zone",
        "cost": "Cost Price",
    }


# ---------- Small files ----------

def test_duplicates_keep_the_first_copy():
    result = load(
        b"date,order id,amount\n"
        b"01/01/2026,A1,100\n"
        b"01/01/2026,A1,100\n"
        b"01/01/2026,A1,50\n"
    )
    assert counts(result)["Exact duplicate"] == 1
    assert list(result.data["sales_amount"]) == [100, 50]


def test_row_with_two_problems_is_counted_once():
    result = load(b"date,order id,amount\n,A1,abc\n01/01/2026,A2,5\n")
    assert counts(result)["Missing date"] == 1
    assert counts(result)["Invalid amount"] == 0


def test_missing_optional_columns():
    result = load(b"date,order id,amount\n01/01/2026,A1,100\n")
    assert list(result.data.columns) == ["order_date", "order_id", "sales_amount"]


def test_missing_order_id_is_kept_and_counted():
    result = load(b"date,order id,amount\n01/01/2026,,100\n")
    assert len(result.data) == 1
    assert result.missing_order_ids == 1


def test_order_id_keeps_its_zeros():
    result = load(b"date,order id,amount\n01/01/2026,00123,100\n")
    assert result.data["order_id"][0] == "00123"


def test_excel_file():
    file = io.BytesIO()
    pd.DataFrame({
        "date": pd.to_datetime(["2026-11-05"]),
        "order id": [7],
        "amount": [99.5],
    }).to_excel(file, index=False)
    # Real Excel dates must not change with the day/month setting.
    for day_first in (True, False):
        data = load(file.getvalue(), "test.xlsx", day_first).data
        assert data["order_date"][0] == pd.Timestamp(2026, 11, 5)
        assert data["order_id"][0] == "7"
        assert data["sales_amount"][0] == 99.5


# ---------- Dates and amounts ----------

@pytest.mark.parametrize("text, day_first, expected", [
    ("05/11/2026", True, "2026-11-05"),
    ("05/11/2026", False, "2026-05-11"),
    ("2026-11-05", True, "2026-11-05"),
    ("5 Nov 2026", True, "2026-11-05"),
])
def test_valid_dates(text, day_first, expected):
    dates = loader.parse_dates(pd.Series([text]), day_first)
    assert dates[0] == pd.Timestamp(expected)


@pytest.mark.parametrize("text", ["31/02/2026", "not known", "today", "2026"])
def test_invalid_dates(text):
    assert loader.parse_dates(pd.Series([text])).isna()[0]


@pytest.mark.parametrize("text, expected", [
    ("₹1,200", 1200),
    ("12,34,567", 1234567),
    ("Rs. 950.50", 950.5),
    ("-₹500", -500),
    ("(500)", -500),
])
def test_valid_amounts(text, expected):
    assert loader.parse_amounts(pd.Series([text]))[0] == expected


@pytest.mark.parametrize("text", ["to be confirmed", "1.200,50", "5%", "inf"])
def test_invalid_amounts(text):
    assert loader.parse_amounts(pd.Series([text])).isna()[0]


# ---------- Files that cannot be used ----------

@pytest.mark.parametrize("content, filename, message", [
    (b"", "a.csv", "empty"),
    (b"a,b,c\n", "a.csv", "no data rows"),
    (b"a,b\n1,2\n", "a.csv", "at least 3 columns"),
    (b"a,b,c\n1,2,3,4\n", "a.csv", "more values"),
    (b"not excel", "a.xlsx", "could not be opened"),
    (b"hello", "a.pdf", ".csv or .xlsx"),
    (b"a" * (20 * 1024 * 1024 + 1), "a.csv", "larger than 20 MB"),
], ids=["empty", "header only", "2 columns", "long row", "bad excel", "pdf",
        "too big"])
def test_bad_files_give_a_friendly_message(content, filename, message):
    with pytest.raises(loader.LoadError, match=message):
        loader.read_file(content, filename)


def test_required_and_repeated_columns_are_checked():
    good = {"order_date": "a", "order_id": "b", "sales_amount": "c"}
    assert loader.check_mapping(good) is None
    assert "order id" in loader.check_mapping({**good, "order_id": None})
    assert "more than once" in loader.check_mapping({**good, "order_id": "a"})


# ---------- Filters ----------

def test_filters(make_sales):
    data = make_sales(
        "order_date order_id sales_amount region",
        ("2026-01-01", "A1", 1.0, "North"),
        ("2026-01-15", "A2", 2.0, "South"),
        ("2026-01-31", "A3", 4.0, None),
        ("2026-02-01", "A4", 8.0, "North"),
    )

    def total(start, end, regions):
        rows = loader.filter_rows(data, start, end, {"region": regions})
        return rows["sales_amount"].sum()

    january = date(2026, 1, 1), date(2026, 1, 31)
    assert total(*january, []) == 7  # both end dates are included
    assert total(*january, ["North"]) == 1
    assert total(*january, ["South", loader.BLANK]) == 6
