#!/usr/bin/env python3
"""Standalone GBP/USD H1/M15 historical acquisition utility.

Requires TWELVE_DATA_API_KEY. Does not import or modify ASTER's Twelve Data
adapter or H1 engine. Writes headerless six-column TSV and provenance README.
"""
from __future__ import annotations
import argparse, hashlib, json, os, sys, time
from dataclasses import dataclass
from datetime import date, datetime, time as clock_time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

UTC = timezone.utc
API = "https://api.twelvedata.com/time_series"
PACE = 7.5
START = date(2020, 1, 30)
CONFIG = {"H1": ("1h", 60, 210, "GBPUSD60.csv"),
          "M15": ("15min", 15, 52, "GBPUSD15.csv")}


class RetrievalError(RuntimeError): pass


@dataclass(frozen=True)
class Candle:
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    def row(self):
        return "\t".join([self.timestamp.strftime("%Y-%m-%d %H:%M")] +
                         [format(x, "f") for x in
                          (self.open, self.high, self.low, self.close, self.volume)])


def parse_candle(item):
    try:
        stamp = datetime.fromisoformat(str(item["datetime"]).replace("Z", "+00:00"))
        stamp = stamp.replace(tzinfo=UTC) if stamp.tzinfo is None else stamp.astimezone(UTC)
        o, h, l, c = (Decimal(str(item[k])) for k in ("open", "high", "low", "close"))
        raw_v = item.get("volume")
        v = Decimal("0") if raw_v in (None, "") else Decimal(str(raw_v))
    except (KeyError, ValueError, TypeError, InvalidOperation) as exc:
        raise RetrievalError(f"Malformed candle record: {item!r}") from exc
    stamp = stamp.replace(second=0, microsecond=0)
    if any(not x.is_finite() for x in (o, h, l, c, v)):
        raise RetrievalError(f"Non-finite candle value: {item!r}")
    if min(o, h, l, c) <= 0 or v < 0 or h < max(o, c, l) or l > min(o, c, h):
        raise RetrievalError(f"Invalid OHLC/volume values: {item!r}")
    return Candle(stamp, o, h, l, c, v)


def chunks(start, end, days):
    cursor = datetime.combine(start, datetime.min.time(), UTC)
    stop = datetime.combine(end + timedelta(days=1), datetime.min.time(), UTC)
    step = timedelta(days=days)
    while cursor < stop:
        nxt = min(cursor + step, stop)
        yield cursor, nxt
        cursor = nxt


class Client:
    def __init__(self, key, pace=PACE, sleep=time.sleep, opener=urlopen):
        if not key.strip(): raise ValueError("API key must not be empty")
        self.key, self.pace, self.sleep, self.opener = key.strip(), pace, sleep, opener
        self.last = None

    def fetch(self, interval, start, end):
        params = {"symbol":"GBP/USD", "interval":interval,
            "start_date":start.strftime("%Y-%m-%d %H:%M:%S"),
            "end_date":(end-timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S"),
            "timezone":"UTC", "apikey":self.key}
        url = API + "?" + urlencode(params)
        for attempt in range(9):
            if self.last is not None:
                wait = self.pace - (time.monotonic()-self.last)
                if wait > 0: self.sleep(wait)
            self.last = time.monotonic()
            try:
                req = Request(url, headers={"User-Agent":"ASTER-history-retriever/1.0"})
                with self.opener(req, timeout=45) as response:
                    payload = json.loads(response.read().decode("utf-8"))
            except HTTPError as exc:
                if exc.code == 429 and attempt < 8:
                    retry = float(exc.headers.get("Retry-After", 0)) if exc.headers else 0
                    self.sleep(max(self.pace, retry)); continue
                raise RetrievalError(f"Twelve Data HTTP {exc.code}") from exc
            except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
                raise RetrievalError(f"Twelve Data request failed: {exc}") from exc
            if payload.get("status") == "error":
                msg = str(payload.get("message", "provider error"))
                if (str(payload.get("code", "")) == "429" or "rate limit" in msg.lower() or "quota" in msg.lower()) and attempt < 8:
                    self.sleep(self.pace*(attempt+1)); continue
                raise RetrievalError(f"Twelve Data error ({interval}, {start.date()}): {msg}")
            values = payload.get("values")
            if not isinstance(values, list):
                raise RetrievalError(f"Unexpected Twelve Data response ({interval}, {start.date()})")
            return [parse_candle(x) for x in reversed(values)]
        raise RetrievalError("Twelve Data rate-limit retry limit exceeded")


def weekend_closed(ts):
    wd, t = ts.weekday(), ts.time()
    return wd == 5 or (wd == 6 and t < clock_time(21)) or (wd == 4 and t >= clock_time(21))


def gaps_for(candles, minutes):
    step, gaps = timedelta(minutes=minutes), []
    for left, right in zip(candles, candles[1:]):
        missing, ts = [], left.timestamp + step
        while ts < right.timestamp:
            missing.append(ts); ts += step
        if not missing: continue
        wknd = sum(weekend_closed(x) for x in missing)
        trading = len(missing)-wknd
        elapsed = right.timestamp-left.timestamp
        reason = ("weekend" if not trading else
                  "candidate_holiday_or_outage" if elapsed > timedelta(hours=48) else
                  "missing_weekday")
        gaps.append({"from":left.timestamp.strftime("%Y-%m-%d %H:%M"),
            "to":right.timestamp.strftime("%Y-%m-%d %H:%M"),
            "elapsed_hours":round(elapsed.total_seconds()/3600,2),
            "missing_intervals":len(missing), "expected_weekend_intervals":wknd,
            "candidate_missing_trading_intervals":trading, "reason":reason})
    labels = ("weekend","candidate_holiday_or_outage","missing_weekday")
    return {"gap_count":len(gaps),
            "counts_by_reason":{x:sum(g["reason"]==x for g in gaps) for x in labels},
            "gaps":gaps}


def validate(rows, minutes):
    if not rows: raise RetrievalError("No candles returned; refusing to write empty dataset")
    rows = sorted(rows, key=lambda x:x.timestamp)
    seen = set()
    for x in rows:
        if x.timestamp in seen: raise RetrievalError(f"Duplicate candle timestamp: {x.timestamp}")
        seen.add(x.timestamp)
    return rows, gaps_for(rows, minutes)


def write_tsv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(x.row()+"\n" for x in rows), encoding="utf-8", newline="\n")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024), b""): h.update(block)
    return h.hexdigest()


def retrieve(client, tf, start, end, out):
    interval, minutes, chunk_days, filename = CONFIG[tf]
    spans, all_rows = list(chunks(start,end,chunk_days)), []
    for i,(a,b) in enumerate(spans,1):
        print(f"[{tf}] chunk {i}/{len(spans)} {a:%Y-%m-%d} to {(b-timedelta(minutes=1)):%Y-%m-%d}", flush=True)
        all_rows.extend(client.fetch(interval,a,b))
    rows, gap = validate(all_rows,minutes)
    path = out/filename
    write_tsv(path,rows)
    return {"timeframe":tf,"provider_interval":interval,"path":str(path),"rows":len(rows),
        "coverage_start":rows[0].timestamp.strftime("%Y-%m-%d %H:%M"),
        "coverage_end":rows[-1].timestamp.strftime("%Y-%m-%d %H:%M"),
        "sha256":digest(path),"gap_report":gap}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start-date",type=date.fromisoformat,default=START)
    p.add_argument("--end-date",type=date.fromisoformat,default=datetime.now(UTC).date())
    p.add_argument("--output-dir",type=Path,default=Path(__file__).resolve().parents[1]/"data"/"replay"/"gbpusd")
    p.add_argument("--request-interval",type=float,default=PACE)
    a=p.parse_args(argv)
    if a.end_date<a.start_date: p.error("--end-date must be on or after --start-date")
    key=os.environ.get("TWELVE_DATA_API_KEY")
    if not key: raise SystemExit("Set TWELVE_DATA_API_KEY; the key is never written to disk.")
    a.output_dir.mkdir(parents=True,exist_ok=True)
    client=Client(key,pace=a.request_interval)
    reports=[retrieve(client,tf,a.start_date,a.end_date,a.output_dir) for tf in ("H1","M15")]
    lines=["# GBP/USD Historical Data Provenance","",
        "- Provider: Twelve Data time_series endpoint",
        f"- Retrieved at UTC: {datetime.now(UTC).isoformat()}",
        "- Symbol: GBP/USD",f"- Requested UTC date range: {a.start_date} through {a.end_date}",
        "- Timestamps: UTC candle opening times","- Format: headerless six-column TSV",
        "- Missing provider volume is written as 0",
        "- Both start_date and end_date are sent; outputsize is omitted",
        f"- Pacing: at least {a.request_interval:g} seconds between requests; HTTP 429 is retried",
        "- Expected weekly closure: Friday 21:00 UTC through Sunday 21:00 UTC (approximate)",
        "- Gaps are reported, not treated as retrieval-fatal errors",""]
    for r in reports:
        lines += [f"## {r['timeframe']}",f"- File: {Path(r['path']).name}",f"- Rows: {r['rows']}",
            f"- Coverage: {r['coverage_start']} to {r['coverage_end']}",f"- SHA-256: {r['sha256']}",
            f"- Gap spans: {r['gap_report']['gap_count']}",
            f"- Gap counts: {json.dumps(r['gap_report']['counts_by_reason'],sort_keys=True)}",""]
        for g in r["gap_report"]["gaps"]:
            lines.append(f"- {g['from']} -> {g['to']}: {g['reason']} "
                f"({g['missing_intervals']} missing intervals; {g['candidate_missing_trading_intervals']} trading intervals)")
        lines.append("")
    readme=a.output_dir/"README.md"
    readme.write_text("\n".join(lines).rstrip()+"\n",encoding="utf-8")
    print(f"PROVENANCE_README={readme}")
    for r in reports: print("RETRIEVAL_RESULT="+json.dumps(r,sort_keys=True))
    return 0


if __name__=="__main__":
    try: raise SystemExit(main())
    except RetrievalError as exc:
        print(f"ERROR: {exc}",file=sys.stderr); raise SystemExit(2)
