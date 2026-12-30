"""Turn numbers into the text shown on the screen and in the charts."""

import pandas as pd


def rupees(value, sign=""):
    """1234567 becomes ₹12,34,567. sign="+" also marks rises with a plus."""
    if pd.isna(value):
        return "n/a"
    whole = round(value)
    digits = str(abs(whole))
    # The last 3 digits form one group. Before them, every 2 digits do.
    groups = [digits[-3:]]
    digits = digits[:-3]
    while digits:
        groups.insert(0, digits[-2:])
        digits = digits[:-2]
    prefix = "-" if whole < 0 else sign if whole > 0 else ""
    return f"{prefix}₹{','.join(groups)}"


def percent(value, sign=""):
    return "n/a" if pd.isna(value) else f"{value:{sign}.1f}%"


def month_name(day):
    return day.strftime("%b %Y")
