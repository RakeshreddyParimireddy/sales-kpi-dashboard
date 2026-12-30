"""Read a sales file, match its columns, clean it and report the bad rows.

This file knows nothing about the screen. app.py calls these functions
and shows the results.
"""

import io
import re
from dataclasses import dataclass

import pandas as pd

MAX_MB = 20

REQUIRED = ["order_date", "order_id", "sales_amount"]
OPTIONAL = ["customer_id", "product", "category", "region", "cost"]

# Names we recognise for each field, best match first.
KNOWN_NAMES = {
    "order_date": ["order date", "order dt", "invoice date", "bill date",
                   "sale date", "sales date", "transaction date",
                   "purchase date", "date", "dt"],
    "order_id": ["order id", "order no", "order number", "order", "invoice no",
                 "invoice id", "invoice number", "invoice", "bill no",
                 "bill number", "receipt no", "transaction id"],
    "cost": ["cost", "total cost", "cost amount", "cost price", "cogs"],
    "sales_amount": ["sales amount", "sale amount", "total amount",
                     "total amt", "net amount", "order amount", "order value",
                     "amount", "amt", "revenue", "total sales", "sales",
                     "total"],
    "customer_id": ["customer id", "cust id", "customer code", "cust code",
                    "customer no", "client id", "customer", "client"],
    "category": ["category", "product category", "item category", "dept",
                 "department", "product type"],
    "product": ["product", "product name", "item", "item name", "sku",
                "product id"],
    "region": ["region", "zone", "territory", "area", "state", "city"],
}
# Too vague to match inside a longer name: "Sales Rep" is not an amount.
WHOLE_NAME_ONLY = {"sales", "total", "order", "invoice", "dt"}

# Reasons for leaving a row out. A row gets the first reason that fits.
REASONS = [
    "Empty row",
    "Missing date",
    "Invalid date",
    "Missing amount",
    "Invalid amount",
    "Exact duplicate",
]


BLANK = "(blank)"  # how a missing region or category is shown


class LoadError(Exception):
    """A problem with the file, with a message that is safe to show users."""


@dataclass
class CleanResult:
    data: pd.DataFrame  # the good rows, with our own column names
    excluded: pd.DataFrame  # the bad rows as they were, with the reason
    summary: pd.DataFrame  # one line per reason, with a count
    total_rows: int
    returns: int  # good rows with a negative amount
    missing_order_ids: int  # good rows without an order ID
    invalid_costs: int  # good rows whose cost is not a number
    other_order_fixes: int  # invalid dates that fit the other day/month order


# ---------- 1. Reading ----------

def read_file(content, filename):
    """Turn the bytes of a file into a table where every value is text.

    Returns the table and a note for the user (or None).
    """
    extension = filename.lower().rsplit(".", 1)[-1]
    if extension not in ("csv", "xlsx"):
        raise LoadError("Please upload a .csv or .xlsx file.")
    if len(content) > MAX_MB * 1024 * 1024:
        raise LoadError(f"This file is larger than {MAX_MB} MB.")
    if not content.strip():
        raise LoadError("This file is empty.")

    note = None
    if extension == "csv":
        table = _read_csv(content)
    else:
        table, note = _read_excel(content)

    table.columns = [str(name) for name in table.columns]
    if not table.columns.is_unique:
        raise LoadError("Two columns have the same name. Please rename one.")

    # Remove spaces around values, and treat "" as missing.
    for name in table.columns:
        text = table[name].astype("str").str.strip()
        table[name] = text.mask(text == "")

    if table.dropna(how="all").empty:
        raise LoadError("This file has no data rows.")
    if len(table.columns) < len(REQUIRED):
        raise LoadError(
            "This file needs at least 3 columns: order date, order ID and "
            "sales amount."
        )
    return table, note


def _read_csv(content):
    text = _decode(content)
    first_line = text.strip().splitlines()[0]
    separator = max([",", ";", "\t", "|"], key=first_line.count)
    try:
        # dtype=str keeps values exactly as written, such as order ID 00123.
        # keep_default_na=False stops pandas reading a region "NA" as blank.
        table = pd.read_csv(
            io.StringIO(text), sep=separator, dtype=str, keep_default_na=False
        )
    except (pd.errors.ParserError, pd.errors.EmptyDataError):
        table = None
    # If rows are longer than the header, pandas can shift the columns.
    if table is None or not isinstance(table.index, pd.RangeIndex):
        raise LoadError(
            "Some rows have more values than there are column names. Amounts "
            'with commas need quotes, such as "1,200".'
        )
    return table


def _decode(content):
    """Turn bytes into text. Excel can save CSV files in several encodings."""
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ["utf-16"]
    elif b"\x00" in content:  # text files do not contain zero bytes
        encodings = []
    else:
        encodings = ["utf-8-sig", "cp1252"]
    for encoding in encodings:
        try:
            text = content.decode(encoding)
        except UnicodeDecodeError:
            continue
        if text.strip():
            return text
        raise LoadError("This file is empty.")
    raise LoadError("This does not look like a real CSV file.")


def _read_excel(content):
    try:
        with pd.ExcelFile(io.BytesIO(content), engine="openpyxl") as book:
            sheets = book.sheet_names
            table = pd.read_excel(
                book, sheet_name=sheets[0], dtype=str, keep_default_na=False
            )
    except Exception as error:  # a damaged file can fail in many ways
        raise LoadError(
            "This Excel file could not be opened. It may be damaged, "
            "password-protected or not a real .xlsx file."
        ) from error
    note = None
    if len(sheets) > 1:
        note = f'This file has {len(sheets)} sheets. Only "{sheets[0]}" is used.'
    return table, note


# ---------- 2. Matching columns ----------

def guess_columns(names):
    """Guess which column holds each field. Returns {field: name or None}."""
    words = {name: _to_words(name) for name in names}
    guess = dict.fromkeys(REQUIRED + OPTIONAL)

    def find(field, matches):
        for known in KNOWN_NAMES[field]:
            for name in names:
                if name not in guess.values() and matches(known, words[name]):
                    return name
        return None

    def same(known, name):  # "orderdate" also equals "order date"
        return known.replace(" ", "") == name.replace(" ", "")

    def inside(known, name):  # "total amt" is inside "total amt inr"
        if known in WHOLE_NAME_ONLY or "unit" in name.split():
            return False
        return f" {known} " in f" {name} "

    # Whole-name matches first, so a weak match cannot take their column.
    for matches in (same, inside):
        for field in KNOWN_NAMES:
            if guess[field] is None:
                guess[field] = find(field, matches)
    return guess


def _to_words(name):
    """'OrderDate', 'order_date' and 'Order Date' all become 'order date'."""
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    return " ".join(re.findall(r"[a-z0-9]+", name.lower()))


def check_mapping(mapping):
    """Return a message if the chosen columns cannot be used, else None."""
    missing = [f for f in REQUIRED if mapping.get(f) is None]
    if missing:
        names = ", ".join(f.replace("_", " ") for f in missing)
        return f"Please choose a column for: {names}."
    chosen = [name for name in mapping.values() if name is not None]
    repeated = sorted({name for name in chosen if chosen.count(name) > 1})
    if repeated:
        return f"Used more than once: {', '.join(repeated)}. Choose each column once."
    return None


# ---------- 3. Cleaning ----------

def parse_dates(text, day_first=True):
    """Turn text into dates. Anything that is not a real date becomes NaT."""
    # Drop a time such as " 14:30:00", then write 12/11/2026 as 12-11-2026.
    text = text.str.replace(r"[T\s]+\d{1,2}:\d{2}.*$", "", regex=True)
    text = text.str.replace(r"[/.,\s-]+", "-", regex=True)
    # A date needs a digit. Without this, pandas reads "today" as today's date.
    text = text.where(text.str.contains(r"\d").eq(True))

    order = "%d-%m" if day_first else "%m-%d"
    formats = [
        "%Y-%m-%d", f"{order}-%Y", f"{order}-%y",
        "%d-%b-%Y", "%d-%b-%y", "%d-%B-%Y", "%d-%B-%y",  # 12 Nov 2026
        "%b-%d-%Y", "%B-%d-%Y",  # Nov 12, 2026
    ]
    dates = pd.Series(pd.NaT, index=text.index, dtype="datetime64[ns]")
    for date_format in formats:
        todo = dates.isna() & text.notna()
        if not todo.any():
            break
        parsed = pd.to_datetime(text[todo], format=date_format, errors="coerce")
        dates[todo] = parsed.where(parsed.dt.year.between(1900, 2200))
    return dates


CURRENCY = r"(?:₹|\$|€|£|¥|rs\.?|inr|usd|eur|gbp)"
# Either plain digits, or commas in the right places: 1,200 or 12,34,567.
NUMBER = r"[+-]?(?:\d+|\d{1,3}(?:,\d{2,3})*,\d{3})?(?:\.\d+)?(?:e[+-]?\d+)?"


def parse_amounts(text):
    """Turn text such as '₹1,200' into 1200.0. Bad values become NaN."""
    text = text.str.lower().str.replace("−", "-").str.replace(r"\s", "", regex=True)
    # Accountants write minus 500 as (500).
    text = text.str.replace(r"^\((.+)\)$", r"-\1", regex=True)
    # Remove a currency at the start (after any minus sign) or at the end.
    text = text.str.replace(f"^([+-]?){CURRENCY}", r"\1", regex=True)
    text = text.str.replace(f"{CURRENCY}$", "", regex=True)
    # Refuse anything else instead of guessing, such as "1.200,50".
    text = text.where(text.str.fullmatch(NUMBER, flags=re.ASCII).eq(True))
    numbers = pd.to_numeric(text.str.replace(",", ""), errors="coerce")
    return numbers.astype("float64").replace([float("inf"), float("-inf")], float("nan"))


def clean(table, mapping, day_first=True):
    """Split the table into good and bad rows and count each problem."""
    raw_date = table[mapping["order_date"]]
    raw_amount = table[mapping["sales_amount"]]
    dates = parse_dates(raw_date, day_first)
    amounts = parse_amounts(raw_amount)

    # One True/False value per row for each problem, in the REASONS order.
    problems = [
        table.isna().all(axis=1),
        raw_date.isna(),
        dates.isna(),
        raw_amount.isna(),
        amounts.isna(),
        table.duplicated(),  # True for the 2nd copy onwards, so one is kept
    ]
    reason = pd.Series(None, index=table.index, dtype="object")
    for name, has_problem in zip(REASONS, problems):
        reason[reason.isna() & has_problem] = name
    good = reason.isna()

    data = pd.DataFrame(index=table.index)
    for field in REQUIRED + OPTIONAL:
        if mapping.get(field) is not None:
            data[field] = table[mapping[field]]
    data["order_date"] = dates
    data["sales_amount"] = amounts
    invalid_costs = 0
    if "cost" in data:
        costs = parse_amounts(data["cost"])
        invalid_costs = int((good & data["cost"].notna() & costs.isna()).sum())
        data["cost"] = costs
    data = data[good].reset_index(drop=True)

    excluded = table[~good].copy()
    excluded.insert(0, "Reason", reason[~good], allow_duplicates=True)
    excluded.insert(0, "Data row", excluded.index + 1, allow_duplicates=True)

    invalid_dates = raw_date[reason == "Invalid date"]
    other_way = parse_dates(invalid_dates, not day_first)

    return CleanResult(
        data=data,
        excluded=excluded.reset_index(drop=True),
        summary=pd.DataFrame({
            "Reason": REASONS,
            "Rows excluded": [int((reason == name).sum()) for name in REASONS],
        }),
        total_rows=len(table),
        returns=int((data["sales_amount"] < 0).sum()),
        missing_order_ids=int(data["order_id"].isna().sum()),
        invalid_costs=invalid_costs,
        other_order_fixes=int(other_way.notna().sum()),
    )


# ---------- 4. Filtering ----------

def filter_rows(data, first_date, last_date, choices):
    """Keep the rows that match the filters.

    choices looks like {"region": ["North"], "category": []}.
    An empty list means "keep everything".
    """
    keep = data["order_date"].between(
        pd.Timestamp(first_date), pd.Timestamp(last_date)
    )
    for field, chosen in choices.items():
        if chosen:
            keep &= data[field].fillna(BLANK).isin(chosen)
    return data[keep].reset_index(drop=True)
