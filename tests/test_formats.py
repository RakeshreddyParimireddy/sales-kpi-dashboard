import pytest

from src.formats import percent, rupees


@pytest.mark.parametrize("value, expected", [
    (0, "₹0"),
    (999, "₹999"),
    (1000, "₹1,000"),
    (100000, "₹1,00,000"),
    (1234567, "₹12,34,567"),
    (-1234567, "-₹12,34,567"),
    (None, "n/a"),
])
def test_rupees(value, expected):
    assert rupees(value) == expected


def test_plus_sign_and_percent():
    assert rupees(500, "+") == "+₹500"
    assert percent(25, "+") == "+25.0%"
    assert percent(None) == "n/a"
