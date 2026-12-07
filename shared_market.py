"""Authoritative SwingMap historical performance client."""

import json
import math
import os
from html import escape
from urllib.request import Request, urlopen

import plotly.graph_objects as go


API_URL = os.environ.get(
    "SWINGMAP_API_URL",
    "https://guildenstern-1.tailce93bf.ts.net:8443/market/heatmap",
)

SCALES = {
    "1d": 2,
    "5d": 5,
    "1m": 10,
    "3m": 20,
    "ytd": 30,
}

FINVIZ_SCALE = [
    [0.00, "#f63538"],
    [0.25, "#bf4045"],
    [0.45, "#8b444e"],
    [0.50, "#414554"],
    [0.55, "#35764e"],
    [0.75, "#2f9e4f"],
    [1.00, "#30cc5a"],
]


def finite(value):
    return (
        isinstance(value, (float, int))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def valid_cap(value):
    return finite(value) and value > 0


def fetch_market():
    request = Request(
        API_URL,
        headers={"Accept": "application/json"},
    )

    with urlopen(request, timeout=20) as response:
        payload = json.load(response)

    if payload.get("schema_version") != 2:
        raise ValueError("Unsupported market schema")

    rows = payload["symbols"]

    if len(rows) != payload["count"]:
        raise ValueError("Instrument count mismatch")

    if len({r["ticker"] for r in rows}) != len(rows):
        raise ValueError("Duplicate instruments")

    for period in SCALES:
        coverage = sum(
            finite(r["returns"][period]) for r in rows
        )

        if coverage != payload["coverage"][period]:
            raise ValueError(f"Coverage mismatch: {period}")

    return payload


def format_return(value):
    return f"{value:+.2f}%" if finite(value) else "N/A"


def human(value):
    for unit in ("", "K", "M", "B", "T"):
        if abs(value) < 1000:
            return f"{value:,.1f}{unit}"
        value /= 1000

    return f"{value:,.1f}Q"


def build_trace(rows, period, scale, visible=True):
    root = "BarelySwingTrade"

    ids = [root]
    labels = [root]
    parents = [""]
    values = [0]
    colors = [0]
    hover = [""]

    seen = {root}

    def branch(identifier, label, parent):
        if identifier in seen:
            return

        seen.add(identifier)
        ids.append(identifier)
        labels.append(label)
        parents.append(parent)
        values.append(0)
        colors.append(0)
        hover.append("")

    for row in rows:
        cap = row["cap"]

        if not valid_cap(cap):
            continue

        ticker = escape(row["ticker"])
        tier = escape(row["tier"])
        sector = escape(row["sector"])

        tier_id = f"{root}/{tier}"
        sector_id = f"{tier_id}/{sector}"

        branch(tier_id, tier, root)
        branch(sector_id, sector, tier_id)

        pct = row["returns"].get(period)
        pct_text = format_return(pct)

        source = escape(row["cap_source"])
        proxy = "*" if "proxy" in source else ""

        ids.append(f"{sector_id}/{ticker}")
        labels.append(f"{ticker}{proxy}<br>{pct_text}")
        parents.append(sector_id)
        values.append(cap)
        colors.append(pct if finite(pct) else "#666666")

        details = [
            f"{ticker} — {pct_text} ({period.upper()})",
            f"size ${human(cap)}",
            f"source: {source}",
        ]

        if finite(row.get("price")):
            details.append(
                f"price ${row['price']:,.2f}"
            )

        if row.get("enabled") is False:
            details.append("Trading disabled")

        if row.get("history_ready") is False:
            details.append("History warming")

        flags = (
            row.get("quality_flags", [])
            + row.get("cap_quality_flags", [])
        )

        details.extend(escape(str(f)) for f in flags)

        hover.append("<br>".join(details))

    return go.Treemap(
        ids=ids,
        labels=labels,
        parents=parents,
        values=values,
        branchvalues="remainder",
        marker=dict(
            colors=colors,
            colorscale=FINVIZ_SCALE,
            cmid=0,
            cmin=-scale,
            cmax=scale,
            colorbar=dict(
                title=f"% chg ({period.upper()})"
            ),
        ),
        hovertext=hover,
        hoverinfo="text",
        textfont=dict(size=13),
        tiling=dict(pad=2),
        visible=visible,
        name=period.upper(),
    )


def historical_title(payload, period):
    return (
        f"BarelySwingTrade · {period.upper()}"
        f" · COMPLETED SESSION: {payload['as_of']}"
        f" · AREA ∝ CAP / AUM"
    )


def historical_annotations(payload, period):
    unavailable = []

    for row in payload["symbols"]:
        if valid_cap(row["cap"]):
            continue

        status = (
            " [DISABLED]"
            if row.get("enabled") is False
            else ""
        )

        unavailable.append(
            f"{escape(row['ticker'])} "
            f"{format_return(row['returns'].get(period))}"
            f"{status}"
        )

    details = [
        f"Return coverage: "
        f"{payload['coverage'][period]}/{payload['count']}",
        "Adjusted close · Cached SPY sessions",
    ]

    if unavailable:
        details.append(
            "VALUATION UNAVAILABLE: " + ", ".join(unavailable)
        )

    details.extend(
        escape(str(f))
        for f in payload.get("cap_cache_flags", [])
    )

    return [
        dict(
            text="<br>".join(details),
            x=0,
            y=-0.025,
            xref="paper",
            yref="paper",
            xanchor="left",
            yanchor="top",
            showarrow=False,
            align="left",
            font=dict(size=12, color="#cccccc"),
        )
    ]


def build_historical(payload, selected="1d", scale=None):
    periods = list(SCALES)

    fig = go.Figure()

    for period in periods:
        fig.add_trace(
            build_trace(
                payload["symbols"],
                period,
                scale if scale is not None else SCALES[period],
                visible=(period == selected),
            )
        )

    buttons = []

    for index, period in enumerate(periods):
        buttons.append(
            dict(
                label=period.upper(),
                method="update",
                args=[
                    {
                        "visible": [
                            i == index
                            for i in range(len(periods))
                        ]
                    },
                    {
                        "title.text": historical_title(
                            payload, period
                        ),
                        "annotations": historical_annotations(
                            payload, period
                        ),
                    },
                ],
            )
        )

    fig.update_layout(
        title=historical_title(payload, selected),
        annotations=historical_annotations(
            payload, selected
        ),
        updatemenus=[
            dict(
                type="buttons",
                direction="right",
                active=periods.index(selected),
                buttons=buttons,
                x=0,
                y=1.025,
                xanchor="left",
                yanchor="bottom",
                bgcolor="#16404a",
                bordercolor="#287c91",
                borderwidth=1,
                font=dict(color="#b8edf7", size=12),
            )
        ],
        height=850,
        margin=dict(t=100, l=5, r=5, b=90),
        paper_bgcolor="#080d11",
        plot_bgcolor="#080d11",
        template="plotly_dark",
    )

    return fig
