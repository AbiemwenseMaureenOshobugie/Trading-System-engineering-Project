from datetime import date, datetime, timezone
from decimal import Decimal
import importlib.util, sys
from pathlib import Path
import pytest

FILE=Path(__file__).resolve().parents[2]/"scripts"/"retrieve_gbpusd_history.py"
spec=importlib.util.spec_from_file_location("gbpusd_history",FILE)
m=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=m
spec.loader.exec_module(m)

def candle(s):
    return m.Candle(datetime.fromisoformat(s).replace(tzinfo=timezone.utc),
        Decimal("1.3000"),Decimal("1.3010"),Decimal("1.2990"),Decimal("1.3005"),Decimal("5"))

def test_volume_absent_becomes_zero():
    x=m.parse_candle({"datetime":"2026-01-05 10:00","open":"1.3","high":"1.31","low":"1.29","close":"1.30"})
    assert x.volume==Decimal("0")

def test_ohlc_validation():
    with pytest.raises(m.RetrievalError,match="Invalid OHLC"):
        m.parse_candle({"datetime":"2026-01-05 10:00","open":"1.3","high":"1.2","low":"1.1","close":"1.31"})

def test_weekend_is_expected():
    r=m.gaps_for([candle("2026-01-02 20:00"),candle("2026-01-04 22:00")],60)
    assert r["counts_by_reason"]["weekend"]==1

def test_weekday_gap_is_flagged():
    r=m.gaps_for([candle("2026-01-05 10:00"),candle("2026-01-05 13:00")],60)
    assert r["counts_by_reason"]["missing_weekday"]==1
    assert r["gaps"][0]["missing_intervals"]==2

def test_long_gap_is_candidate_holiday_or_outage():
    r=m.gaps_for([candle("2026-01-02 20:00"),candle("2026-01-05 23:00")],60)
    assert r["counts_by_reason"]["candidate_holiday_or_outage"]==1

def test_order_and_duplicate_validation():
    xs,_=m.validate([candle("2026-01-05 11:00"),candle("2026-01-05 10:00")],60)
    assert [x.timestamp.hour for x in xs]==[10,11]
    with pytest.raises(m.RetrievalError,match="Duplicate candle"):
        m.validate([candle("2026-01-05 10:00"),candle("2026-01-05 10:00")],60)

def test_tsv_six_columns(tmp_path):
    p=tmp_path/"GBPUSD60.csv"; m.write_tsv(p,[candle("2026-01-05 10:00")])
    assert len(p.read_text().strip().split("\t"))==6
    assert p.read_text().startswith("2026-01-05 10:00\t")

def test_date_chunks_are_adjacent():
    xs=list(m.chunks(date(2026,1,1),date(2026,1,31),10))
    assert len(xs)==4 and all(a[1]==b[0] for a,b in zip(xs,xs[1:]))

def test_request_boundaries_no_outputsize_and_reverse():
    from urllib.parse import parse_qs,urlparse
    seen={}
    class Response:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def read(self):
            return (b'{"values":['
              b'{"datetime":"2026-01-05 11:00","open":"1.3","high":"1.31","low":"1.29","close":"1.3"},'
              b'{"datetime":"2026-01-05 10:00","open":"1.3","high":"1.31","low":"1.29","close":"1.3"}]}')
    def opener(req,timeout):
        seen.update(parse_qs(urlparse(req.full_url).query)); return Response()
    c=m.Client("test-key",pace=0,sleep=lambda _:None,opener=opener)
    xs=c.fetch("1h",datetime(2026,1,5,tzinfo=timezone.utc),datetime(2026,1,6,tzinfo=timezone.utc))
    assert "outputsize" not in seen
    assert seen["start_date"]==["2026-01-05 00:00:00"]
    assert seen["end_date"]==["2026-01-05 23:59:00"]
    assert [x.timestamp.hour for x in xs]==[10,11]
