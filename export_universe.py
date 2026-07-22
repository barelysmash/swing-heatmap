#!/usr/bin/env python3
"""
export_universe.py — dump the BarelySwingTrade universe to universe.json

RUN ON:  guildenstern, as ocelia, from the backend/ directory, venv activated:

    cd ~/apps/barelyswingtrade/backend
    source .venv/bin/activate
    python export_universe.py

Output:  universe.json in the current directory (scp it to rosencrantz).

The script tries several likely import paths for the universe module.
If none match, edit CANDIDATE_IMPORTS below to point at the real one —
anchored to the module that defines Symbol / Tier / Sector.
"""
import importlib
import json
import sys

CANDIDATE_IMPORTS = [
    "app.universe",
    "universe",
    "app.data.universe",
    "src.universe",
    "barelyswingtrade.universe",
]

CANDIDATE_ATTRS = ["UNIVERSE", "SYMBOLS", "universe", "symbols", "ALL_SYMBOLS"]


def find_universe():
    for mod_name in CANDIDATE_IMPORTS:
        try:
            mod = importlib.import_module(mod_name)
        except ImportError:
            continue
        for attr in CANDIDATE_ATTRS:
            syms = getattr(mod, attr, None)
            if syms and hasattr(next(iter(syms), None), "ticker"):
                print(f"found universe: {mod_name}.{attr} ({len(syms)} symbols)")
                return list(syms)
    sys.exit(
        "ABORT: could not locate the universe list. "
        "Edit CANDIDATE_IMPORTS/CANDIDATE_ATTRS in this script to match "
        "the module that defines the Symbol dataclass."
    )


def main():
    symbols = find_universe()
    out = []
    for s in symbols:
        out.append(
            {
                "ticker": s.ticker,
                "tier": str(getattr(s, "tier", "")).split(".")[-1],
                "sector": str(getattr(s, "sector", "")).split(".")[-1].lower(),
                "is_etf": bool(getattr(s, "is_etf", False)),
                "is_tradeable": bool(getattr(s, "is_tradeable", True)),
            }
        )
    with open("universe.json", "w") as f:
        json.dump(out, f, indent=2)
    tiers = {}
    for row in out:
        tiers[row["tier"]] = tiers.get(row["tier"], 0) + 1
    print(f"wrote universe.json — {len(out)} symbols, tiers: {tiers}")


if __name__ == "__main__":
    main()
