# swing-heatmap

Finviz-style percent-change treemap of the BarelySwingTrade universe,
sized by market cap, grouped tier → sector. Standalone tool — reads the
universe from the BarelySwingTrade backend but shares no code with it.

![layout] tier (CORE / THEME / SPEC) → sector → ticker tiles.
Color = % change (saturating diverging scale), tile area = market cap.

## Machines

| Script | Runs on | Why |
|---|---|---|
| `export_universe.py` | **guildenstern** (ocelia, `backend/`, venv active) | Universe truth lives in the backend's `universe.py` — export, don't duplicate |
| `swing_heatmap.py` | **rosencrantz** | yfinance is durably rate-limited from the Azure IP; residential is fine |

## Setup (rosencrantz, once)

```bash
pip install -r requirements.txt
```

## Workflow

```bash
# 1. guildenstern — export the universe (rerun whenever universe.py changes)
cd ~/apps/barelyswingtrade/backend
source .venv/bin/activate
python export_universe.py            # writes universe.json

# 2. rosencrantz — pull it into the repo dir
scp guildenstern:apps/barelyswingtrade/backend/universe.json .

# 3. rosencrantz — render
python swing_heatmap.py              # writes + opens swing_heatmap.html
```

## Options

```
--days N            lookback in trading days (default 1; intraday if market open)
--scale X           % change at which color fully saturates
                    (default 2.0 for 1d, auto-scales with sqrt(days))
--refresh-caps      force market-cap cache refresh (else auto at 7 days)
--include-regime    include regime_only symbols (SGOV/BIL); excluded by default
```

## Data notes

- **Prices:** one batched yfinance daily-bar download. 1-day change uses the
  live intraday price against prior close when the market is open.
- **Market caps:** cached in `market_caps.json`, refreshed weekly — sizing
  doesn't need daily precision. ETFs fall back to `totalAssets` (AUM);
  anything still missing sizes by 20-day average dollar volume and is
  marked `*` on its tile.
- **Color scale:** neutral slate at 0%, steep ramp, pins at ±scale. On a
  flat day the map is honestly gray — lower `--scale` if you want quiet
  days to pop.

## Generated files (gitignored)

`universe.json`, `market_caps.json`, `swing_heatmap.html` — all derived
artifacts. `universe.json` is deliberately not committed: the backend's
`universe.py` is the single source of truth, and a committed copy here
would drift.

## Future

Planned JARVIS HUD integration: a `heatmap` publisher on guildenstern
(Alpaca IEX snapshots + scp'd cap cache) feeding an expandable HUD widget
via the standard publisher/WebSocket-replay path. This repo stays the
standalone/desktop version.
