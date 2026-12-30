# Sales KPI Dashboard with AI summary

Upload a sales file and see the main sales numbers, charts and a short
summary written by AI. SQL calculates every number. The AI only explains them.

**Live app:** _add the link here after deploying_

**Screenshot:** _add a picture of the dashboard here_

> **The sample data is generated.** The shop, customers and sales in `data/`
> are invented by `scripts/make_sample_data.py`. They are not real results.

## What the app does

1. **Reads a file.** Upload a `.csv` or `.xlsx` file up to 20 MB, or click
   **Try sample data**.
2. **Matches the columns.** The app guesses which column is which, and you can
   correct it. Order date, order ID and sales amount are required. Customer ID,
   product, category, region and cost are optional.
3. **Checks the data.** It leaves out rows with a missing or invalid date or
   amount, empty rows and exact duplicates. It shows how many and why.
   Negative amounts are kept as returns.
4. **Shows the KPIs,** with charts for revenue by month, the top 10 products
   and the revenue change by region.
5. **Filters** by date, region and category. The cards, charts, tables, summary
   and CSV download all use the same filtered rows.
6. **Writes a summary** when you click **Write summary**.

## KPI formulas

| KPI | Formula | Needs |
|---|---|---|
| Revenue | Sum of sales amount | Sales amount |
| Orders | Count of different order IDs | Order ID |
| Average order value | Revenue ÷ orders | Both above |
| Revenue growth % | (Latest full month − month before) ÷ month before × 100 | Order date |
| Profit margin % | (Revenue − cost) ÷ revenue × 100, only for rows with a cost | Cost |
| Repeat customer % | Customers with 2 or more orders ÷ all customers × 100 | Customer ID |

- If the last month is not finished, growth ignores it and the app says so.
- If the month before is missing, zero or negative, growth shows "n/a".
- Cards that need a missing optional column are hidden.

## Run it on Windows

You need [Python 3.12](https://www.python.org/downloads/). Download this
project, open PowerShell in its folder and run:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m streamlit run app.py
```

The app opens in your browser. Press `Ctrl+C` in PowerShell to stop it.

### Turn on the AI summary (optional)

Without a key, the app writes a simple summary from fixed sentences instead.
To use AI, create a Gemini API key in
[Google AI Studio](https://aistudio.google.com/). Then create the file
`.streamlit/secrets.toml` with these two lines:

```toml
GEMINI_API_KEY = "paste-your-key-here"
GEMINI_MODEL = "gemini-3.8-flash"
```

Git ignores this file. Never put a key in the code or on GitHub.

### Run the tests

```powershell
.venv\Scripts\python -m pytest
```

The tests use a fake AI reply, so they need no key.

## How the AI summary is checked

1. The app sends Gemini only finished totals, plus the names of regions,
   categories and products. It never sends rows, order IDs or customer IDs.
   You can see exactly what is sent under **Numbers used**.
2. The app looks for every number in the reply among those totals. The unit
   must match too, so ₹27 and 27% are different.
3. If a number is not there, the app asks the AI once more. If it is still
   wrong, the summary is shown with a warning that lists the wrong numbers.
4. If the AI cannot be used, the app shows the simple summary and says why.

## Known limits

- The check finds wrong numbers, not wrong meaning. If the AI writes "rose"
  instead of "fell", the app does not notice.
- A month counts as finished only if the data reaches its last day. A shop
  with no sale on that day will see the month as unfinished.
- A return with its own order ID counts as an order.
- Rows without an order ID count in revenue but not in orders, so the average
  order value can look too high. The app warns about this.
- Two real sales that are identical in every column are treated as duplicates.
- All amounts are shown in rupees. The app does not convert currencies.
- Only the first sheet of an Excel file is used.
- The tests cover the calculations, cleaning and AI checks, but not the screen
  or the charts.
- Use only sample or public data. Do not upload private files.

## Files

| File | Job |
|---|---|
| `app.py` | The screen |
| `src/loader.py` | Reads, matches, cleans and filters the data |
| `src/kpis.py` | All KPI calculations, in SQL |
| `src/charts.py` | The charts |
| `src/insights.py` | The AI summary and its number check |
| `src/formats.py` | Rupee, percent and month text |
| `scripts/make_sample_data.py` | Creates the sample files |
| `tests/` | The tests |

Built with Python, Streamlit, pandas, DuckDB, Plotly and the Gemini API.
