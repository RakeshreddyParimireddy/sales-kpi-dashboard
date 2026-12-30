# Sales KPI Dashboard

A Streamlit app. Users upload a sales CSV or Excel file and see KPIs,
charts and a short AI-written summary.

## Stack
Python 3.12, Streamlit, pandas, DuckDB, Plotly, google-genai, pytest.

## Files
- app.py: screen only, no calculations
- src/loader.py: read files, match columns, clean, report bad rows
- src/kpis.py: all KPI SQL, run with DuckDB
- src/charts.py: Plotly charts
- src/insights.py: builds the facts and calls Gemini
- src/formats.py: writes rupees, percentages and month names as text
- scripts/make_sample_data.py: creates the sample file
- tests/: pytest tests

## Rules
- Calculate every number in SQL in src/kpis.py. The AI never calculates.
- Send Gemini only calculated totals. Never send raw rows, order IDs or
  customer IDs.
- Read the API key from st.secrets. Never write a key in code.
- .streamlit/secrets.toml, .venv and uploaded files stay in .gitignore.
- Never drop bad rows silently. Show how many and why.
- Do only the step I ask for, then stop.
- I am a beginner in Python and I know basic Java. After each step,
  explain the new code in simple words.
