"""The facts, the number check and the AI reply. Gemini is always fake."""

import json
from types import SimpleNamespace

import pytest
from google import genai
from google.genai import errors

from src import insights, kpis


@pytest.fixture
def facts(make_sales):
    """January 400, February 500: a rise of 25%.

    North goes from 100 to 400 (+300). West goes from 300 to 100 (-200).
    """
    data = make_sales(
        "order_date order_id sales_amount customer_id product region",
        ("2026-01-01", "ORDER-1", 100.0, "CUST-1", "Laptop 14 inch", "North"),
        ("2026-01-31", "ORDER-2", 300.0, "CUST-2", "Laptop 14 inch", "West"),
        ("2026-02-01", "ORDER-3", 400.0, "CUST-1", "Laptop 14 inch", "North"),
        ("2026-02-28", "ORDER-4", 100.0, "CUST-3", "Laptop 14 inch", "West"),
    )
    return insights.build_facts(
        kpis.calculate(data), data.columns, {"region": []}
    )


def reply(headline="Revenue rose 25.0% in Feb 2026."):
    """A fake AI reply in the right shape."""
    return json.dumps({
        "headline": headline,
        "bullets": ["West fell by ₹200.", "North rose by ₹300.", "All steady."],
        "investigate": ["Check West orders.", "Check North orders."],
    }, ensure_ascii=False)


@pytest.fixture
def fake_ai(monkeypatch):
    """Replace ask_ai with prepared replies. Returns the questions it got."""
    def prepare(*replies):
        waiting, questions = list(replies), []

        def fake(instructions, question):
            questions.append(question)
            answer = waiting.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(insights, "ask_ai", fake)
        return questions
    return prepare


# ---------- The facts ----------

def test_facts_are_formatted_totals(facts):
    assert facts["kpis"]["revenue"] == "₹900"
    assert facts["kpis"]["revenue_growth"] == "+25.0%"
    west = facts["changes"]["region"]["falls"][0]
    assert (west["name"], west["change"]) == ("West", "-₹200")


def test_facts_contain_no_ids(facts):
    text = json.dumps(facts)
    assert "ORDER-" not in text
    assert "CUST-" not in text


# ---------- The number check ----------

@pytest.mark.parametrize("text", [
    "Revenue rose 25.0% to ₹500 in February 2026.",
    "West fell by ₹200, from ₹300 to ₹100.",
    "Laptop 14 inch sold in all 2026 months.",  # 14 is part of a name
])
def test_right_numbers_pass(text, facts):
    assert insights.find_wrong_numbers(text, facts) == []


@pytest.mark.parametrize("text, wrong", [
    ("Revenue rose 26.0%.", "26.0%"),
    ("West fell by ₹201.", "₹201"),
    ("Growth was ₹25.0.", "₹25.0"),  # right number, wrong unit
    ("Revenue was ₹900 crore.", "₹900 crore"),
    ("West changed by +₹200.", "+₹200"),  # the fact is -₹200
    ("Sales rose in March 2026.", "March 2026"),
    ("We sold 14 items.", "14"),  # 14 is only allowed inside the name
])
def test_wrong_numbers_are_found(text, wrong, facts):
    assert insights.find_wrong_numbers(text, facts) == [wrong]


# ---------- Asking, checking and trying again ----------

def test_good_reply_needs_one_call(fake_ai, facts):
    questions = fake_ai(reply())
    summary = insights.write_summary(facts)
    assert summary.headline == "Revenue rose 25.0% in Feb 2026."
    assert summary.wrong_numbers == []
    assert len(questions) == 1


def test_wrong_number_is_tried_again(fake_ai, facts):
    questions = fake_ai(reply("Revenue rose 99.0%."), reply())
    assert insights.write_summary(facts).wrong_numbers == []
    assert "99.0%" in questions[1]  # the AI is told what was wrong


def test_wrong_number_twice_is_reported(fake_ai, facts):
    fake_ai(reply("Revenue rose 99.0%."), reply("Revenue rose 98.0%."))
    assert insights.write_summary(facts).wrong_numbers == ["98.0%"]


def test_long_reply_is_tried_again(fake_ai, facts):
    questions = fake_ai(reply("word " * 150), reply())
    assert insights.write_summary(facts).headline.startswith("Revenue")
    assert len(questions) == 2


def test_unreadable_reply_twice_is_an_error(fake_ai, facts):
    fake_ai("Hello!", '{"headline": "Only this"}')
    with pytest.raises(insights.AIError, match="could not be read"):
        insights.write_summary(facts)


# ---------- ask_ai with a fake Gemini library ----------

def fake_gemini(monkeypatch, result):
    class FakeClient:
        def __init__(self, **options):
            self.models = self

        def __enter__(self):
            return self

        def __exit__(self, *details):
            pass

        def generate_content(self, **request):
            if isinstance(result, Exception):
                raise result
            return SimpleNamespace(text=result)

    monkeypatch.setattr(genai, "Client", FakeClient)
    use_secrets(monkeypatch, {"GEMINI_API_KEY": "fake", "GEMINI_MODEL": "fake"})


def use_secrets(monkeypatch, secrets):
    # Replaces st.secrets, so tests never read .streamlit/secrets.toml.
    monkeypatch.setattr(insights, "st", SimpleNamespace(secrets=secrets))


def test_ask_ai_returns_the_text(monkeypatch):
    fake_gemini(monkeypatch, "hello")
    assert insights.ask_ai("rules", "question") == "hello"


@pytest.mark.parametrize("problem, message", [
    (errors.APIError(429, {"error": {"message": "private"}}), "limit"),
    (errors.APIError(403, {"error": {"message": "private"}}), "not accepted"),
    (TimeoutError("private"), "could not be reached"),
    (None, "empty reply"),
], ids=["limit", "bad key", "timeout", "empty"])
def test_ask_ai_problems_are_friendly(monkeypatch, problem, message):
    fake_gemini(monkeypatch, problem)
    with pytest.raises(insights.AIError, match=message) as caught:
        insights.ask_ai("rules", "question")
    assert "private" not in str(caught.value)


def test_missing_key_is_friendly(monkeypatch):
    use_secrets(monkeypatch, {})
    with pytest.raises(insights.AIError, match="No AI key"):
        insights.ask_ai("rules", "question")


# ---------- The summary without AI ----------

def test_simple_summary(facts):
    summary = insights.simple_summary(facts)
    assert summary.headline == (
        "Revenue rose 25.0% in Feb 2026 compared with Jan 2026."
    )
    assert "West (region) fell by ₹200 to ₹100." in summary.bullets
    text = " ".join([summary.headline, *summary.bullets, *summary.investigate])
    assert insights.find_wrong_numbers(text, facts) == []
