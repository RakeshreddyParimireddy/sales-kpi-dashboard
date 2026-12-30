"""Draw the Plotly charts. The numbers arrive ready-made from src/kpis.py."""

import math
from html import escape

import plotly.graph_objects as go

from src.formats import month_name, percent, rupees

# This pair stays easy to tell apart for colour-blind readers, and is clear
# on both the light and the dark theme.
BLUE = "#2a78d6"
RED = "#e34948"

TOP_PRODUCTS = 10
MAX_REGIONS = 10
BAR_HEIGHT = 34  # pixels for each bar, so labels never overlap

# Passed to st.plotly_chart: hides the zoom buttons, which cover the chart
# on a phone.
CONFIG = {"displayModeBar": False}


def monthly_revenue(monthly):
    """Line chart: revenue by month. Unfinished months get a hollow dot."""
    names = monthly["month"].map(month_name)
    notes = monthly["finished"].map({True: "", False: " (not finished)"})
    figure = go.Figure(go.Scatter(
        x=monthly["month"],
        y=monthly["revenue"],
        mode="lines+markers",
        line={"color": BLUE, "width": 2},
        marker={
            "size": 8,
            "symbol": [
                "circle" if done else "circle-open"
                for done in monthly["finished"]
            ],
        },
        customdata=names + notes,
        text=monthly["revenue"].map(rupees),
        hovertemplate="%{customdata}<br><b>%{text}</b><extra></extra>",
    ))
    # Plotly cannot write 12,34,567 itself, so we give it the axis labels.
    ticks = _round_steps(monthly["revenue"].min(), monthly["revenue"].max())
    figure.update_yaxes(
        tickvals=ticks,
        ticktext=[rupees(tick) for tick in ticks],
        range=[ticks[0], ticks[-1]],
    )
    # At most 5 month names, so they also fit on a phone.
    shown = monthly["month"].iloc[::math.ceil(len(monthly) / 5)]
    figure.update_xaxes(
        tickvals=shown, ticktext=shown.map(month_name), showgrid=False
    )
    return _finish(figure, height=340, hovermode="x")


def top_products(products):
    """Bar chart: the products with the most revenue, biggest at the top."""
    top = products.head(TOP_PRODUCTS)  # the SQL already sorted them
    figure = go.Figure(_bars(
        top, range(len(top)), "revenue", BLUE,
        labels=top["revenue"].map(rupees),
        details=top["revenue"].map(rupees),
    ))
    return _finish_bars(figure, top, "revenue")


def region_change(regions):
    """Bar chart: change by region, with rises in blue and falls in red."""
    # If there are many regions, keep the biggest changes in either direction.
    biggest = regions["change"].abs().nlargest(MAX_REGIONS).index
    table = regions.loc[biggest].sort_values("change", ascending=False)
    table = table.reset_index(drop=True)

    figure = go.Figure()
    falls = table["change"] < 0
    for name, color, rows in (
        ("Rise", BLUE, table[~falls]), ("Fall", RED, table[falls])
    ):
        if rows.empty:
            continue
        labels = rows["change"].map(lambda value: rupees(value, "+"))
        figure.add_trace(_bars(
            rows, rows.index, "change", color,
            labels=labels,
            details=labels + " (" + rows["change_percent"].map(
                lambda value: percent(value, "+")
            ) + ")",
            name=name,
        ))
    figure.add_vline(x=0, line_width=1, line_color="gray")
    figure = _finish_bars(figure, table, "change")
    return figure.update_layout(
        showlegend=True,
        legend={"orientation": "h", "x": 0, "y": 1, "yanchor": "bottom"},
    )


# ---------- Helpers ----------

def _bars(rows, positions, column, color, labels, details, name=None):
    return go.Bar(
        x=rows[column],
        y=list(positions),
        orientation="h",
        name=name,
        marker={"color": color, "cornerradius": 4},
        text=labels,
        textposition="outside",
        cliponaxis=False,
        # escape() shows names as plain text, even if they contain HTML.
        customdata=list(zip(rows["name"].map(escape), details)),
        hovertemplate="%{customdata[0]}<br><b>%{customdata[1]}</b><extra></extra>",
    )


def _finish_bars(figure, table, column):
    # Leave empty space beyond the bars for the rupee labels.
    low, high = min(0, table[column].min()), max(0, table[column].max())
    space = (high - low) * 0.55 or 1
    figure.update_xaxes(
        range=[low - space if low < 0 else 0, high + space if high > 0 else 0]
        if low or high else [-1, 1],
        visible=False,
    )
    figure.update_yaxes(
        tickvals=list(range(len(table))),
        ticktext=table["name"].map(_shorten),
        range=[len(table) - 0.5, -0.5],  # reversed: the first row is on top
        showgrid=False,
        zeroline=False,
    )
    figure.update_layout(bargap=0.35, barmode="overlay")
    return _finish(figure, height=70 + BAR_HEIGHT * len(table))


def _finish(figure, height, hovermode="closest"):
    # fixedrange and dragmode stop a finger from zooming the chart when the
    # user only wants to scroll the page.
    figure.update_xaxes(fixedrange=True)
    figure.update_yaxes(fixedrange=True, automargin=True)
    return figure.update_layout(
        height=height,
        margin={"l": 0, "r": 10, "t": 30, "b": 10},
        showlegend=False,
        dragmode=False,
        hovermode=hovermode,
    )


def _shorten(name, length=20):
    return escape(name if len(name) <= length else name[:length - 1] + "…")


def _round_steps(low, high):
    """Return about 5 round numbers that cover low to high and include 0."""
    low, high = min(0, low), max(0, high)
    if low == high:
        return [0, 1]
    rough = (high - low) / 4
    power = 10 ** math.floor(math.log10(rough))
    step = next(n * power for n in (1, 2, 2.5, 5, 10) if n * power >= rough)
    step = max(1, step)
    first, last = math.floor(low / step), math.ceil(high / step)
    return [number * step for number in range(first, last + 1)]
