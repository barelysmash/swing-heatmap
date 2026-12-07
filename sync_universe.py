"""Synchronize the BarelySwingTrade universe from Guildenstern."""

import json
import os
import re
import tempfile
import urllib.request

from pathlib import Path
from datetime import datetime, timezone

URL = (
    "https://guildenstern-1.tailce93bf.ts.net:8443"
    "/universe/manage"
)

ROOT = Path(__file__).resolve().parent

TARGETS = [
    ROOT / "universe.json",
]

STATE = ROOT / "universe_sync_state.json"

PROTECTED = {"SPY", "SGOV", "BIL", "VIXY"}


def atomic_write(path, payload):
    fd, name = tempfile.mkstemp(
        prefix=".universe-",
        dir=path.parent,
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(name, path)

    finally:
        if os.path.exists(name):
            os.unlink(name)


def synchronize():
    with urllib.request.urlopen(URL, timeout=15) as response:
        data = json.load(response)

    assert data["schema_version"] == 1

    revision = data["revision"]
    symbols = data["symbols"]

    assert type(revision) is int
    assert revision >= 1
    assert len(symbols) >= 4

    tickers = set()
    rows = []

    for s in symbols:
        ticker = s["ticker"]

        assert re.fullmatch(
            r"[A-Z]{1,10}(?:\.[A-Z]{1,3})?",
            ticker,
        )

        assert ticker not in tickers
        tickers.add(ticker)

        assert s["tier"] in {"CORE", "THEME", "SPEC"}
        assert isinstance(s["sector"], str)

        for key in ("is_etf", "is_tradeable", "enabled"):
            assert type(s[key]) is bool

        rows.append({
            "ticker": ticker,
            "tier": s["tier"],
            "sector": s["sector"],
            "is_etf": s["is_etf"],
            "is_tradeable": (
                s["is_tradeable"] and s["enabled"]
            ),
        })

    assert PROTECTED <= tickers

    if STATE.exists():
        previous = json.loads(
            STATE.read_text(encoding="utf-8")
        )

        if revision < previous["revision"]:
            raise ValueError("Remote revision rollback detected")

    changed = 0

    for target in TARGETS:
        old = None

        if target.exists():
            try:
                old = json.loads(
                    target.read_text(encoding="utf-8")
                )
            except (ValueError, OSError):
                pass

        if old != rows:
            atomic_write(target, rows)
            changed += 1
            print("UPDATED:", target)

    atomic_write(STATE, {
        "revision": revision,
        "symbols": len(rows),
        "source": URL,
        "last_success": datetime.now(
            timezone.utc
        ).isoformat(),
    })

    print(
        f"SYNC=PASS revision={revision} "
        f"symbols={len(rows)} updated={changed}"
    )


if __name__ == "__main__":
    import logging

    logging.basicConfig(
        filename=ROOT / "sync_errors.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )

    try:
        synchronize()

        from sync_caps import maintain

        maintain()

        logging.info("SYNC_COMPLETE")

    except Exception as exc:
        logging.exception("SYNC_FAILED")

        if hasattr(exc, "stderr"):
            logging.error("STDERR: %s", exc.stderr)

        raise
