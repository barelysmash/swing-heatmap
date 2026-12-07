"""Maintain and publish the shared SwingMap capitalization cache."""

import hashlib
import json
import math
import os
import subprocess
import time
import uuid

from pathlib import Path
from sync_universe import atomic_write

ROOT = Path(__file__).resolve().parent
CAPS = ROOT / "market_caps.json"
STATE = ROOT / "caps_sync_state.json"

HOST = "ocelia@100.113.110.44"
REMOTE = "jarvis-data/heatmap/market_caps.json"

GIT_BIN = Path(r"C:\Program Files\Git\usr\bin")
SSH = GIT_BIN / "ssh.exe"
SCP = GIT_BIN / "scp.exe"

REFRESH_SECONDS = 7 * 86400
RETRY_SECONDS = 3600

OPTIONS = [
    "-o", "BatchMode=yes",
    "-o", "ConnectTimeout=10",
    "-o", "StrictHostKeyChecking=yes",
]


def ssh_environment():
    env = os.environ.copy()

    home = Path(os.environ["USERPROFILE"])
    agent_file = home / ".ssh" / "agent.env"

    if not agent_file.exists():
        raise RuntimeError("SSH agent configuration missing")

    for line in agent_file.read_text(
        encoding="utf-8-sig"
    ).splitlines():
        line = line.strip()

        if line.startswith("SSH_AUTH_SOCK="):
            socket = line.split("=", 1)[1]
            socket = socket.split(";", 1)[0].strip()
            socket = socket.strip("'").strip('"')

            if not socket:
                raise RuntimeError("Empty SSH agent socket")

            env["SSH_AUTH_SOCK"] = socket
            env["HOME"] = str(home)

            return env

    raise RuntimeError("SSH agent socket not configured")


def run(args):
    result = subprocess.run(
        [str(a) for a in args],
        stdin=subprocess.DEVNULL,
        env=ssh_environment(),
        capture_output=True,
        text=True,
        timeout=90,
        creationflags=getattr(
            subprocess, "CREATE_NO_WINDOW", 0
        ),
        check=True,
    )
    return result.stdout.strip()


def load(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def valid_cap(value):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and value > 0
    )


PROVIDER_ALIASES = {
    "BRK.B": "BRK-B",
}

ETF_SOURCES = {
    "totalAssets",
    "netAssets",
    "aum",
}


def compatible_cap(row, entry):
    if not valid_cap(entry.get("cap")):
        return False

    if row.get("is_etf"):
        return entry.get("source") in ETF_SOURCES

    return entry.get("source") == "marketCap"


def fetch_cap(row):
    import yfinance as yf

    symbol = row["ticker"]
    provider_symbol = PROVIDER_ALIASES.get(symbol, symbol)

    info = yf.Ticker(provider_symbol).info

    fields = (
        ("totalAssets", "netAssets", "aum")
        if row.get("is_etf")
        else ("marketCap",)
    )

    for field in fields:
        cap = info.get(field)

        if valid_cap(cap):
            return {
                "cap": cap,
                "source": field,
                "provider": "yfinance",
                "provider_symbol": provider_symbol,
                "fetched_at": time.time(),
            }

    raise ValueError(
        f"No compatible valuation for {symbol}"
        f" via {provider_symbol}"
    )


def publish(digest):
    incoming = REMOTE + ".incoming-" + uuid.uuid4().hex

    run([
        SCP, *OPTIONS,
        CAPS,
        f"{HOST}:{incoming}",
    ])

    command = (
        f"set -e; "
        f'cd "$HOME"; '
        f"python3 -m json.tool {incoming} >/dev/null; "
        f'test "$(sha256sum {incoming} | cut -d" " -f1)" '
        f'= "{digest}"; '
        f"cp {REMOTE} {REMOTE}.previous; "
        f"mv {incoming} {REMOTE}"
    )

    try:
        run([SSH, *OPTIONS, HOST, command])
    finally:
        try:
            run([
                SSH, *OPTIONS, HOST,
                f'rm -f "$HOME/{incoming}"',
            ])
        except Exception:
            pass

    remote_hash = run([
        SSH, *OPTIONS, HOST,
        f'sha256sum "$HOME/{REMOTE}"',
    ]).split()[0]

    if remote_hash != digest:
        raise RuntimeError("Remote checksum mismatch")


def maintain():
    if (ROOT / ".pause-cap-sync").exists():
        print("CAP_SYNC=PAUSED")
        return

    now = time.time()

    rows = load(ROOT / "universe.json", [])
    rows = [
        r for r in rows
        if r["sector"] != "regime_only"
    ]

    if not rows:
        raise ValueError("Universe is empty")

    cache = load(CAPS, {
        "_fetched_at": 0,
        "caps": {},
    })

    state = load(STATE, {})
    entries = cache["caps"]

    attempts = state.setdefault("attempts", {})
    refreshed = state.setdefault("refreshed", {})

    baseline = cache.get("_fetched_at", 0)

    errors = state.setdefault("errors", {})
    changed = False

    for row in rows:
        symbol = row["ticker"]

        last_refresh = refreshed.setdefault(
            symbol, baseline
        )
        last_attempt = attempts.get(symbol, 0)

        existing = entries.get(symbol, {})

        due = (
            not compatible_cap(row, existing)
            or now - last_refresh >= REFRESH_SECONDS
        )

        if not due:
            continue

        if now - last_attempt < RETRY_SECONDS:
            continue

        attempts[symbol] = time.time()

        try:
            entries[symbol] = fetch_cap(row)
            refreshed[symbol] = time.time()
            errors.pop(symbol, None)
            changed = True
        except Exception as exc:
            errors[symbol] = str(exc)

        time.sleep(0.35)

    if changed:
        cache["_fetched_at"] = time.time()
        atomic_write(CAPS, cache)

    digest = hashlib.sha256(CAPS.read_bytes()).hexdigest()

    state["errors"] = errors
    state["last_check"] = time.time()

    atomic_write(STATE, state)

    if digest != state.get("published_sha256"):
        publish(digest)

        state["published_sha256"] = digest
        state["last_publish"] = time.time()

        atomic_write(STATE, state)

        print("CAP_SYNC=PASS", digest)
    else:
        print("CAP_SYNC=UNCHANGED")


if __name__ == "__main__":
    maintain()
