# SwingMap v2

Capitalization-weighted market-performance treemap for
the BarelySwingTrade universe.

## Architecture

BarelySwingTrade on Guildenstern is the authoritative
source of completed-session returns and valuations.

The standalone application and JARVIS HUD consume
the same schema-v2 historical market-performance feed.

## Installation

Run on Rosencrantz:

    python -m pip install -r requirements.txt

## Usage

    python swing_heatmap.py
    python swing_heatmap.py --period 5d
    python swing_heatmap.py --period 1m
    python swing_heatmap.py --period 3m
    python swing_heatmap.py --period ytd
    python swing_heatmap.py --live
    python swing_heatmap.py --no-open

Historical mode generates a self-contained HTML file
with five interactive period selectors.

## Periods

| Period | Definition | Color saturation |
|---|---|---|
| 1D | One completed trading session | +/-2% |
| 5D | Five trading sessions | +/-5% |
| 1M | 21 trading sessions | +/-10% |
| 3M | 63 trading sessions | +/-20% |
| YTD | Previous year-end baseline | +/-30% |

Historical returns use adjusted closing prices and
cached SPY trading sessions.

## Valuation policy

- Equities: provider-reported market capitalization.
- ETFs: provider-reported fund assets.
- Proxies: explicitly identified when used.
- Unavailable valuations: excluded from weighted
  geometry but disclosed separately.
- Missing returns: neutral gray, labeled N/A.

## LIVE mode

Optional Yahoo Finance intraday snapshot.
Uses shared valuations but may differ from the
JARVIS Alpaca IEX snapshot feed.

## Synchronization

sync_universe.py and sync_caps.py maintain synchronized
universe and valuation data on Rosencrantz.

The renderer does not overwrite the capitalization cache.

## Configuration

SWINGMAP_API_URL overrides the default Tailscale
historical API endpoint.

## Limitations

- Historical HTML is a point-in-time snapshot.
- Rerun the application to refresh data.
- No offline API fallback.
- Legacy --days supports 1, 5, 21 and 63 sessions.
- Legacy --refresh-caps and --include-regime are retired.

## Validation

    python -m unittest test_shared_market -v

The integration tests require connectivity to
the BarelySwingTrade API.

## Generated artifacts

Generated HTML, local universe files, capitalization
caches and synchronization state remain outside Git.
