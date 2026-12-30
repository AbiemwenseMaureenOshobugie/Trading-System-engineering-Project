from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "retrieve_gbpusd_history.py"
SPEC = importlib.util.spec_from_file_location("retrieve_gbpusd_history", SCRIPT)
retrieval = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(retrieval)

UTC = timezone.utc


def row(timestamp: str, o="1.1000", h="1.1020", l="1.0990", c="1.1010", v="100"):
    return {"datetime": timestamp, "open": o, "high": h, "low": l, "close": c, "volume": v}


def test_request_chunk_uses_authorization_header_and_date_range(monkeypatch):
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"status":"ok","values":[]}'

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = request.headers
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr(retrieval.urllib.request, "urlopen", fake_urlopen)
    start = datetime(2020, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=3)

    result = retrieval._request_chunk("test-secret", "1h", start, end)

    assert result["status"] == "ok"
    assert captured["timeout"] == 60
    assert captured["headers"]["Authorization"] == "apikey test-secret"
    assert "test-secret" not in captured["url"]
    params = parse_qs(urlparse(captured["url"]).query)
    assert params["start_date"] == ["2020-01-01 00:00:00"]
    assert params["end_date"] == ["2020-01-04 00:00:00"]
    assert "outputsize" not in params


def test_parse_retry_after_is_defensive():
    assert retrieval._parse_retry_after(None) == 60
    assert retrieval._parse_retry_after("not-a-number") == 60
    assert retrieval._parse_retry_after("Wed, 21 Oct 2015 07:28:00 GMT") == 60
    assert retrieval._parse_retry_after("12") == 12
    assert retrieval._parse_retry_after("0") == 1


def test_normalise_sorts_deduplicates_and_preserves_ohlcv():
    rows = [
        row("2020-01-01 01:00:00", c="1.1015"),
        row("2020-01-01 00:00:00"),
        row("2020-01-01 01:00:00", c="1.1015"),
    ]

    result = retrieval._normalise(rows, "H1")

    assert [item[0] for item in result] == [
        "2020-01-01 00:00",
        "2020-01-01 01:00",
    ]
    assert result[0] == (
        "2020-01-01 00:00", "1.1000", "1.1020", "1.0990", "1.1010", "100"
    )


def test_normalise_rejects_invalid_ohlc():
    rows = [row("2020-01-01 00:00:00", o="1.1000", h="1.1010", l="1.0990", c="1.1020")]
    try:
        retrieval._normalise(rows, "H1")
    except ValueError as exc:
        assert "invalid OHLC" in str(exc)
    else:
        raise AssertionError("invalid OHLC must be rejected")


def test_validate_classifies_winter_weekend_weekday_and_long_gaps():
    winter_rows = [
        ("2020-01-03 21:00", "1", "1", "1", "1", "0"),
        ("2020-01-05 21:00", "1", "1", "1", "1", "0"),
    ]
    weekday_rows = [
        ("2020-01-06 10:00", "1", "1", "1", "1", "0"),
        ("2020-01-06 12:00", "1", "1", "1", "1", "0"),
    ]
    long_rows = [
        ("2020-01-03 21:00", "1", "1", "1", "1", "0"),
        ("2020-01-07 21:00", "1", "1", "1", "1", "0"),
    ]

    winter = retrieval._validate(winter_rows, "H1")
    weekday = retrieval._validate(weekday_rows, "H1")
    long_gap = retrieval._validate(long_rows, "H1")

    assert winter["weekend_closure_gaps"] == 1
    assert winter["unclassified_long_gaps"] == 0
    assert weekday["missing_weekday_gaps"] == 1
    assert long_gap["unclassified_long_gaps"] == 1
    assert long_gap["gaps"][0]["reason"] == "unclassified_long_gap"


def test_validate_classifies_summer_weekend_friday_13_to_sunday_18():
    summer_rows = [
        ("2021-07-09 13:00", "1", "1", "1", "1", "0"),
        ("2021-07-11 18:00", "1", "1", "1", "1", "0"),
    ]

    result = retrieval._validate(summer_rows, "H1")

    assert result["weekend_closure_gaps"] == 1
    assert result["unclassified_long_gaps"] == 0


def test_weekend_predicate_accepts_both_seasonal_hour_windows():
    cases = [
        (datetime(2021, 7, 9, 13, tzinfo=UTC), datetime(2021, 7, 11, 18, tzinfo=UTC)),
        (datetime(2020, 1, 3, 21, tzinfo=UTC), datetime(2020, 1, 5, 21, tzinfo=UTC)),
        (datetime(2020, 1, 3, 22, tzinfo=UTC), datetime(2020, 1, 5, 22, tzinfo=UTC)),
    ]
    assert all(retrieval._is_weekend_closure(a, b) for a, b in cases)


def test_fetch_interval_uses_small_chunks_and_returns_chronological_rows(monkeypatch):
    start = datetime(2020, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=2)
    calls = []

    monkeypatch.setattr(retrieval, "START_DATE", start)
    monkeypatch.setattr(retrieval, "INTERVALS", {
        "H1": ("1h", timedelta(hours=1), 1),
    })
    monkeypatch.setattr(retrieval, "_latest_completed_boundary", lambda step: end)
    monkeypatch.setattr(retrieval.time, "sleep", lambda seconds: None)

    def fake_request(api_key, interval, chunk_start, chunk_end):
        calls.append((chunk_start, chunk_end, interval))
        if chunk_start == start:
            return {"status": "ok", "values": [
                row("2020-01-01 23:00:00"),
                row("2020-01-01 00:00:00"),
            ]}
        return {"status": "ok", "values": [
            row("2020-01-02 23:00:00"),
            row("2020-01-02 00:00:00"),
        ]}

    monkeypatch.setattr(retrieval, "_request_chunk", fake_request)
    result = retrieval._fetch_interval("dummy", "H1")

    assert len(calls) == 2
    assert all(call[2] == "1h" for call in calls)
    assert calls[0][1] == calls[1][0]
    assert [item["datetime"] for item in result] == [
        "2020-01-01 00:00:00",
        "2020-01-01 23:00:00",
        "2020-01-02 00:00:00",
        "2020-01-02 23:00:00",
    ]


def test_write_csv_matches_headerless_tab_separated_format(tmp_path):
    output = tmp_path / "GBPUSD60.csv"
    rows = [("2020-01-01 00:00", "1.1", "1.2", "1.0", "1.15", "10")]

    digest = retrieval._write_csv(rows, output)

    assert output.read_text(encoding="utf-8") == (
        "2020-01-01 00:00" + chr(9) + "1.1" + chr(9) + "1.2" + chr(9) + "1.0" + chr(9) + "1.15" + chr(9) + "10" + chr(10)
    )
    assert len(digest) == 64


def test_empty_validation_report_is_explicit():
    result = retrieval._validate([], "M15")
    assert result["rows"] == 0
    assert result["error"] == "empty dataset"
