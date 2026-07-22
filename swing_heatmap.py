#!/usr/bin/env python3
"""
swing_heatmap.py — % change treemap of the BarelySwingTrade universe,
sized by market cap, grouped tier -> sector. Finviz-style.

RUN ON:  rosencrantz (Windows, Git Bash), NOT guildenstern — yfinance is
         durably rate-limited from the Azure IP, but fine from residential.

Setup (once):
    pip install yfinance plotly pandas

Usage:
    python swing_heatmap.py                  # 1-day % change (intraday if market open)
    python swing_heatmap.py --days 5         # 5-trading-day % change
    python swing_heatmap.py --refresh-caps   # force refresh the market-cap cache
    python swing_heatmap.py --include-regime # include SGOV/BIL etc. (excluded by default)

Inputs:
    universe.json        (exported from guildenstern via export_universe.py)
Outputs:
    swing_heatmap.html   (opens automatically in default browser)
    market_caps.json     (cache, auto-refreshed when older than CAP_CACHE_DAYS)

Sizing rules:
    stocks -> marketCap
    ETFs   -> totalAssets (AUM) when marketCap is absent
    fallback -> 20-day average dollar volume (marked with * in the label)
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

UNIVERSE_FILE = "universe.json"
CAP_CACHE_FILE = "market_caps.json"
OUT_FILE = "swing_heatmap.html"
CAP_CACHE_DAYS = 7  # refresh cadence for market caps; sizing doesn't need daily precision


# ---------------------------------------------------------------- universe
def load_universe(include_regime: bool):
    if not os.path.exists(UNIVERSE_FILE):
        sys.exit(
            f"ABORT: {UNIVERSE_FILE} not found.\n"
            "Export it on guildenstern with export_universe.py, then scp it here:\n"
            "  scp barelysmash:... (or through your usual jump path) ./universe.json"
        )
    with open(UNIVERSE_FILE) as f:
        rows = json.load(f)
    if not include_regime:
        rows = [r for r in rows if r["sector"] != "regime_only"]
    return rows


# ---------------------------------------------------------------- market caps
def load_cap_cache():
    if os.path.exists(CAP_CACHE_FILE):
        with open(CAP_CACHE_FILE) as f:
            cache = json.load(f)
        age_days = (time.time() - cache.get("_fetched_at", 0)) / 86400
        return cache, age_days
    return {"_fetched_at": 0, "caps": {}}, math.inf


def refresh_caps(tickers, cache):
    """Fetch marketCap (stocks) or totalAssets (ETFs) per ticker. ~93 calls,
    throttled lightly to stay polite with Yahoo."""
    caps = cache.get("caps", {})
    print(f"refreshing market caps for {len(tickers)} symbols "
          f"(~{len(tickers) * 0.4:.0f}s)...")
    for i, t in enumerate(tickers, 1):
        try:
            info = yf.Ticker(t).fast_info
            cap = None
            try:
                cap = info["marketCap"]
            except (KeyError, TypeError):
                cap = None
            if not cap:
                # ETFs: fall back to fund AUM via slower .info
                full = yf.Ticker(t).info
                cap = full.get("totalAssets") or full.get("marketCap")
            caps[t] = {"cap": cap, "source": "marketCap" if cap else "none"}
        except Exception as e:
            caps[t] = {"cap": None, "source": f"error: {e}"}
        if i % 10 == 0:
            print(f"  {i}/{len(tickers)}")
        time.sleep(0.35)
    cache["caps"] = caps
    cache["_fetched_at"] = time.time()
    with open(CAP_CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=2)
    print(f"wrote {CAP_CACHE_FILE}")
    return cache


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


# ---------------------------------------------------------------- treemap
# Finviz-style diverging scale: saturates quickly, thin neutral band at 0
FINVIZ_SCALE = [
    [0.00, "#f63538"],   # <= -scale : full red
    [0.25, "#bf4045"],
    [0.45, "#8b444e"],
    [0.50, "#414554"],   # ~0% : neutral gray
    [0.55, "#35764e"],
    [0.75, "#2f9e4f"],
    [1.00, "#30cc5a"],   # >= +scale : full green
]


def build_treemap(rows, changes, prices, caps, dollar_vol, days, scale):
    labels, parents, values, colors, text, ids = [], [], [], [], [], []

    # hierarchy: root -> tier -> sector -> ticker
    root = "BarelySwingTrade"
    ids.append(root); labels.append(root); parents.append("")
    values.append(0); colors.append(0); text.append("")

    seen_tier, seen_sector = set(), set()
    for r in rows:
        t = r["ticker"]
        if t not in changes:
            continue
        tier, sector = r["tier"], r["sector"]
        tier_id = f"{root}/{tier}"
        sector_id = f"{tier_id}/{sector}"
        if tier_id not in seen_tier:
            seen_tier.add(tier_id)
            ids.append(tier_id); labels.append(tier); parents.append(root)
            values.append(0); colors.append(0); text.append("")
        if sector_id not in seen_sector:
            seen_sector.add(sector_id)
            ids.append(sector_id); labels.append(sector); parents.append(tier_id)
            values.append(0); colors.append(0); text.append("")

        cap_entry = caps.get("caps", {}).get(t, {})
        cap = cap_entry.get("cap")
        approx = ""
        if not cap:
            cap = dollar_vol.get(t, 1e8)  # proxy: 20d avg dollar volume
            approx = "*"
        pct = changes[t]
        ids.append(f"{sector_id}/{t}")
        labels.append(f"{t}{approx}<br>{pct:+.2f}%")
        parents.append(sector_id)
        values.append(cap)
        colors.append(pct)
        text.append(
            f"{t} — {pct:+.2f}% ({days}d)<br>"
            f"price ${prices[t]:,.2f}<br>"
            f"size {'$' + human(cap) if not approx else '$' + human(cap) + ' (dollar-vol proxy)'}"
        )

    fig = go.Figure(go.Treemap(
        ids=ids, labels=labels, parents=parents, values=values,
        branchvalues="remainder",
        marker=dict(
            colors=colors, colorscale=FINVIZ_SCALE, cmid=0,
            cmin=-scale, cmax=scale,
            colorbar=dict(title=f"% chg ({days}d)"),
        ),
        hovertext=text, hoverinfo="text",
        textfont=dict(size=13),
        tiling=dict(pad=2),
    ))
    fig.update_layout(
        title=(f"BarelySwingTrade universe — {days}-day % change, sized by market cap"
               f" — {datetime.now():%Y-%m-%d %H:%M}"),
        margin=dict(t=50, l=5, r=5, b=5),
        height=850,
        template="plotly_dark",
    )
    return fig


def human(n):
    for unit in ["", "K", "M", "B", "T"]:
        if abs(n) < 1000:
            return f"{n:,.1f}{unit}"
        n /= 1000
    return f"{n:,.1f}Q"


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=1, help="lookback in trading days")
    ap.add_argument("--refresh-caps", action="store_true")
    ap.add_argument("--include-regime", action="store_true",
                    help="include regime_only symbols (SGOV/BIL)")
    ap.add_argument("--scale", type=float, default=None,
                    help="%% change at which color fully saturates "
                         "(default: 2 for 1d, scales with sqrt(days))")
    args = ap.parse_args()
    if args.scale is None:
        args.scale = round(2.0 * math.sqrt(args.days), 1)

    rows = load_universe(args.include_regime)
    tickers = [r["ticker"] for r in rows]
    print(f"universe: {len(tickers)} symbols")

    cache, age = load_cap_cache()
    if args.refresh_caps or age > CAP_CACHE_DAYS:
        cache = refresh_caps(tickers, cache)
    else:
        print(f"market-cap cache is {age:.1f}d old (refresh at {CAP_CACHE_DAYS}d) — using cached")

    changes, prices, dollar_vol = fetch_changes(tickers, args.days)
    if not changes:
        sys.exit("ABORT: no price data returned — likely a Yahoo hiccup, retry in a minute")

    fig = build_treemap(rows, changes, prices, cache, dollar_vol, args.days, args.scale)
    fig.write_html(OUT_FILE, include_plotlyjs="cdn")
    print(f"wrote {OUT_FILE} ({len(changes)}/{len(tickers)} symbols plotted)")
    webbrowser.open("file://" + os.path.abspath(OUT_FILE))


if __name__ == "__main__":
    main()
