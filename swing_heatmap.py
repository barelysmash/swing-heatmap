#!/usr/bin/env python3
"""
SwingMap v2 — shared completed-session market performance.

Historical data and valuations originate from BarelySwingTrade.
Optional LIVE mode uses Yahoo Finance for intraday returns only.
Capitalization acquisition is managed separately by sync_caps.py.
"""
import argparse
import json
import math
import os
import sys
import time
import webbrowser
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import yfinance as yf

OUT_FILE = "swing_heatmap.html"


# ---------------------------------------------------------------- prices
def fetch_changes(tickers, days):
    """Batch download; % change = last close vs close `days` sessions prior.
    With days=1 during market hours, 'last close' is the live intraday price."""
    lookback = f"{max(days + 7, 10)}d"
    print(f"downloading {len(tickers)} symbols ({lookback} of daily bars)...")
    data = yf.download(
        tickers, period=lookback, interval="1d",
        auto_adjust=False, progress=False, group_by="ticker", threads=True,
    )
    changes, prices, dollar_vol = {}, {}, {}
    for t in tickers:
        try:
            df = data[t].dropna(subset=["Close"])
            if len(df) < days + 1:
                continue
            last = float(df["Close"].iloc[-1])
            prior = float(df["Close"].iloc[-1 - days])
            changes[t] = (last - prior) / prior * 100.0
            prices[t] = last
            tail = df.tail(20)
            dollar_vol[t] = float((tail["Close"] * tail["Volume"]).mean())
        except (KeyError, IndexError, TypeError):
            continue
    missing = [t for t in tickers if t not in changes]
    if missing:
        print(f"no price data for: {', '.join(missing)}")
    return changes, prices, dollar_vol



from shared_market import (
    SCALES,
    fetch_market,
    build_historical,
    build_trace,
)


def main():
    ap = argparse.ArgumentParser()

    ap.add_argument(
        "--period",
        choices=list(SCALES),
        default=None,
    )

    ap.add_argument(
        "--days",
        type=int,
        choices=[1, 5, 21, 63],
        default=None,
        help="Legacy alias for completed-session periods",
    )

    ap.add_argument(
        "--live",
        action="store_true",
        help="Yahoo Finance intraday returns",
    )

    ap.add_argument("--scale", type=float)
    ap.add_argument("--no-open", action="store_true")

    args = ap.parse_args()

    if args.scale is not None:
        if not math.isfinite(args.scale) or args.scale <= 0:
            ap.error("--scale must be finite and positive")

    if args.period and args.days is not None:
        ap.error("Choose --period or --days, not both")

    if args.live and (args.period or args.days is not None):
        ap.error("--live cannot be combined with historical periods")

    selected = args.period or {
        1: "1d",
        5: "5d",
        21: "1m",
        63: "3m",
    }.get(args.days, "1d")

    try:
        payload = fetch_market()
    except Exception as exc:
        sys.exit(f"ABORT: shared market feed unavailable: {exc}")

    print("Symbols:", payload["count"])
    print("As of:", payload["as_of"])
    print("Returns:", payload["coverage"])
    print("Sizing:", payload["sizing_coverage"])

    if args.live:
        rows = payload["symbols"]

        changes, prices, _ = fetch_changes(
            [r["ticker"] for r in rows], 1
        )

        if not changes:
            sys.exit("ABORT: no Yahoo Finance intraday data")

        for row in rows:
            ticker = row["ticker"]
            row["returns"]["live"] = changes.get(ticker)
            row["price"] = prices.get(ticker)

        fig = go.Figure(build_trace(
            rows,
            "live",
            args.scale or 2,
        ))

        unavailable = [
            r["ticker"]
            for r in rows
            if r["cap"] is None
        ]

        fig.update_layout(
            title=(
                "BarelySwingTrade · LIVE / YAHOO FINANCE"
                " · AREA ∝ SHARED CAP / AUM"
            ),
            template="plotly_dark",
            height=850,
            annotations=[dict(
                text=(
                    "Valuation unavailable: "
                    + ", ".join(unavailable)
                    + " · Yahoo daily-bar snapshot"
                ),
                x=0,
                y=-0.03,
                xref="paper",
                yref="paper",
                showarrow=False,
            )],
        )

    else:
        fig = build_historical(
            payload,
            selected,
            args.scale,
        )

    fig.write_html(
        OUT_FILE,
        include_plotlyjs=True,
        post_script="""
        const graph = document.getElementById('{plot_id}');

        function highlightPeriod() {
          const menu = graph.layout.updatemenus?.[0];
          if (!menu) return;

          const active = menu.active ?? 0;
          const buttons = graph.querySelectorAll(
            '.updatemenu-button'
          );

          buttons.forEach((button, index) => {
            button.classList.toggle(
              'selected-period',
              index === active
            );
          });
        }

        graph.on('plotly_buttonclicked', () => {
          requestAnimationFrame(highlightPeriod);
        });

        graph.on('plotly_afterplot', highlightPeriod);
        highlightPeriod();
        """,
    )

    from pathlib import Path

    output = Path(OUT_FILE)
    html = output.read_text(encoding="utf-8")

    css = """
    <style>
      html, body {
        margin: 0;
        padding: 0;
        background: #080d11;
      }
      .updatemenu-button rect {
        fill: #10232d !important;
        stroke: #287c91 !important;
      }
      .updatemenu-button text {
        fill: #b8edf7 !important;
      }
      .updatemenu-button:hover rect {
        fill: #205568 !important;
      }
      .updatemenu-button.selected-period rect {
        fill: #205568 !important;
        stroke: #22d3ee !important;
      }
    </style>
    """

    html = html.replace("</head>", css + "</head>", 1)
    output.write_text(html, encoding="utf-8")

    print(f"Wrote {OUT_FILE}")
    print("STANDALONE_RENDER=PASS")

    if not args.no_open:
        webbrowser.open(
            "file://" + os.path.abspath(OUT_FILE)
        )


if __name__ == "__main__":
    main()
