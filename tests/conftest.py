"""Shared helpers. pytest loads this file by itself before the tests."""

import pandas as pd
import pytest
from google import genai


@pytest.fixture
def make_sales():
    """Give tests a function that builds a small cleaned sales table."""
    def build(columns, *rows):
        table = pd.DataFrame(rows, columns=columns.split())
        table["order_date"] = pd.to_datetime(table["order_date"])
        return table
    return build


@pytest.fixture(autouse=True)
def no_real_gemini(monkeypatch):
    """Runs before every test: any real Gemini call fails at once."""
    def blocked(*args, **kwargs):
        pytest.fail("A test tried to use the real Gemini API")
    monkeypatch.setattr(genai, "Client", blocked)
