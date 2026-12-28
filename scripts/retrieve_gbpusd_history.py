"""Retrieve GBP/USD H1 and M15 historical candles from Twelve Data.

Writes headerless tab-separated CSVs in the committed EUR/USD format:
    datetime<TAB>open<TAB>high<TAB>low<TAB>close<TAB>volume
with UTC timestamps as YYYY-MM-DD HH:MM.

Chunked retrieval: start_date + end_date per request, outputsize omitted,
maximum 5,000 data points per request. Paces requests below the Basic plan's
8 credits/minute. Uses Twelve Data's recommended API-key header.

Does not modify the Twelve Data adapter or the H1 engine.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API_BASE = "https://api.twelvedata.com/time_series"
SYMBOL = "GBP/USD"
INTERVALS = {
    # label: (interval, step, chunk_days)
    "H1": ("1h", timedelta(hours=1), 208),
    "M15": ("15min", timedelta(minutes=15), 52),
}
OUT_DIR = Path("data/replay/gbpusd")
START_DATE = datetime(2020, 1, 30, tzinfo=timezone.utc)
# Conservative pacing: below 8/minute so minute-boundary bursts do not 429.
REQUEST_PACE_SECONDS = 9.0


def _latest_completed_boundary(step: timedelta) -> datetime:
    """Return the latest boundary that is already completed (excludes the in-progress candle)."""
    now = datetime.now(timezone.utc)
    # Floor to the step boundary, then subtract one step: the previous boundary is complete.
    seconds = int(step.total_seconds())
    epoch = int(now.timestamp())
    floored = epoch - (epoch % seconds)
    return datetime.fromtimestamp(floored, tz=timezone.utc) - step


def _request_chunk(api_key: str, interval: str, start: datetime, end: datetime) -> dict:
    """Fetch one chunk. The API key is sent as a header, not in the URL."""
    params = {
        "symbol": SYMBOL,
        "interval": interval,
        "timezone": "UTC",
        "start_date": start.strftime("%Y-%m-%d %H:%M:%S"),
        "end_date": end.strftime("%Y-%m-%d %H:%M:%S"),
        # outputsize omitted: start_date + end_date govern the range
    }
    url = API_BASE + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"Authorization": f"apikey {api_key}"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                wait = _parse_retry_after(exc.headers.get("Retry-After"))
                print(f"  429 — waiting {wait}s", file=sys.stderr)
                time.sleep(wait)
                continue
            if 500 <= exc.code < 600:
                print(f"  HTTP {exc.code} — transient server error, retrying", file=sys.stderr)
                time.sleep(10)
                continue
            raise
        except urllib.error.URLError as exc:
            print(f"  URLError {exc} — retrying", file=sys.stderr)
            time.sleep(10)
    raise RuntimeError(f"Chunk failed after retries: {start} -> {end}")


def _parse_retry_after(value: str | None) -> int:
    """Parse Retry-After defensively (may be missing, non-numeric, or an HTTP date)."""
    if not value:
        return 60
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return 60


def _fetch_interval(api_key: str, label: str) -> list[dict]:
    interval, step, chunk_days = INTERVALS[label]
    end_date = _latest_completed_boundary(step)
    rows: list[dict] = []
    cursor = START_DATE
    chunk = timedelta(days=chunk_days)
    while cursor < end_date:
        chunk_end = min(cursor + chunk, end_date)
        print(f"{label}: {cursor:%Y-%m-%d %H:%M} -> {chunk_end:%Y-%m-%d %H:%M}", file=sys.stderr)
        payload = _request_chunk(api_key, interval, cursor, chunk_end)
        if payload.get("status") != "ok":
            raise RuntimeError(f"Twelve Data error at {cursor}: {payload}")
        values = payload.get("values", [])
        for row in reversed(values):  # newest-first -> chronological
            rows.append(row)
        time.sleep(REQUEST_PACE_SECONDS)
        cursor = chunk_end
    return rows


def _normalise(rows: list[dict], label: str) -> list[tuple]:
    out = []
    seen = set()
    for row in rows:
        dt_raw = row["datetime"]
        dt = dt_raw[:16] if len(dt_raw) >= 16 else dt_raw  # YYYY-MM-DD HH:MM
        if dt in seen:
            continue
        seen.add(dt)
        o, h, l, c = row["open"], row["high"], row["low"], row["close"]
        v = row.get("volume", "0")
        try:
            of, hf, lf, cf = float(o), float(h), float(l), float(c)
        except (TypeError, ValueError):
            raise ValueError(f"{label}: non-numeric OHLC at {dt}: {row}")
        if lf > of or lf > cf or hf < of or hf < cf:
            raise ValueError(f"{label}: invalid OHLC at {dt}: O={o} H={h} L={l} C={c}")
        out.append((dt, o, h, l, c, v))
    out.sort(key=lambda r: r[0])
    return out


def _validate(rows: list[tuple], label: str) -> dict:
    """Check ordering, duplicates, and gap structure. Reports, does not abort."""
    report = {"label": label, "rows": len(rows), "gaps": [],
              "weekend_closure_gaps": 0, "unclassified_long_gaps": 0, "missing_weekday_gaps": 0}
    if not rows:
        report["error"] = "empty dataset"
        return report
    fmt = "%Y-%m-%d %H:%M"
    prev = datetime.strptime(rows[0][0], fmt).replace(tzinfo=timezone.utc)
    step = timedelta(hours=1) if label == "H1" else timedelta(minutes=15)
    for (dt_str, *_) in rows[1:]:
        cur = datetime.strptime(dt_str, fmt).replace(tzinfo=timezone.utc)
        gap = cur - prev
        if gap > step:
            # The expected FX weekend closure: Friday ~21:00 UTC to Sunday ~21:00 UTC.
            # DST shifts the exact hours; allow the closure to start Friday 20:00-22:00
            # and end Sunday 20:00-22:00 UTC.
            if _is_weekend_closure(prev, cur):
                report["weekend_closure_gaps"] += 1
            elif gap > timedelta(days=2):
                # Longer than a weekend: a holiday, outage, or missing data.
                # Duration alone cannot classify it. Report honestly.
                report["unclassified_long_gaps"] += 1
                report["gaps"].append({"from": prev.isoformat(), "to": cur.isoformat(),
                                       "reason": "unclassified_long_gap"})
            else:
                report["missing_weekday_gaps"] += 1
                report["gaps"].append({"from": prev.isoformat(), "to": cur.isoformat(),
                                       "reason": "missing_weekday"})
        prev = cur
    return report


def _is_weekend_closure(prev: datetime, cur: datetime) -> bool:
    """True if the gap matches the FX weekend closure with DST tolerance."""
    # Friday (weekday 4), 20:00-22:00 UTC, to Sunday (weekday 6), 20:00-22:00 UTC.
    prev_ok = prev.weekday() == 4 and 20 <= prev.hour <= 22
    cur_ok = cur.weekday() == 6 and 20 <= cur.hour <= 22
    return prev_ok and cur_ok


def _write_csv(rows: list[tuple], path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, delimiter=chr(9), lineterminator=chr(10))
        writer.writerows(rows)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    api_key = os.environ.get("TWELVEDATA_API_KEY", "")
    if not api_key:
        print("TWELVEDATA_API_KEY not set", file=sys.stderr)
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    meta = {"symbol": SYMBOL, "retrieved_utc": datetime.now(timezone.utc).isoformat(), "files": {}}
    for label, filename in (("H1", "GBPUSD60.csv"), ("M15", "GBPUSD15.csv")):
        rows = _fetch_interval(api_key, label)
        if not rows:
            print(f"{label}: Twelve Data returned no candles — aborting", file=sys.stderr)
            return 1
        normalised = _normalise(rows, label)
        validation = _validate(normalised, label)
        sha = _write_csv(normalised, OUT_DIR / filename)
        meta["files"][label] = {
            "filename": filename,
            "rows": len(normalised),
            "first": normalised[0][0],
            "last": normalised[-1][0],
            "sha256": sha,
            "validation": validation,
        }
        print(f"{label}: {len(normalised)} rows, {normalised[0][0]} -> {normalised[-1][0]}", file=sys.stderr)
        print(f"  sha256={sha}", file=sys.stderr)
        print(f"  weekend_closure_gaps={validation['weekend_closure_gaps']} "
              f"unclassified_long_gaps={validation['unclassified_long_gaps']} "
              f"missing_weekday_gaps={validation['missing_weekday_gaps']}", file=sys.stderr)
    (OUT_DIR / "retrieval_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
