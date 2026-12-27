"""Temporary MS-0.32 H1 history-window diagnostic; no strategy changes."""
import json
from datetime import datetime, timezone
from pathlib import Path

from trading_system.backtest.local import HistoricalCSVAdapter
from trading_system.domain import Timeframe
from trading_system.strategy.market_structure import H1MarketStructureEngine

DATA = Path(__file__).resolve().parents[1] / "data" / "replay" / "eurusd"


def test_report_h1_history_window_diagnostics():
    end = datetime(2026, 10, 9, 21, 0, tzinfo=timezone.utc)
    candles = HistoricalCSVAdapter.load(
        path=DATA / "EURUSD60.csv",
        symbol="EURUSD",
        timeframe=Timeframe.H1,
        start=None,
        end=end,
        timestamp_timezone=timezone.utc,
    )
    sizes = (21, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, len(candles))
    engine = H1MarketStructureEngine()
    reports = []
    for size in sizes:
        window = candles[-size:]
        breakout_calls = []
        original_breakout = engine._range_breakout
        original_episode_state = engine._episode_state
        episode_states = []
        def capture_breakout(candles_arg, meaningful, upper, lower):
            result = original_breakout(candles_arg, meaningful, upper, lower)
            breakout_calls.append(result)
            return result
        def capture_episode_state(meaningful, candles_arg, events):
            result = original_episode_state(meaningful, candles_arg, events)
            episode_states.append(result[0].value)
            return result
        engine._range_breakout = capture_breakout
        engine._episode_state = capture_episode_state
        state = engine.evaluate(candles=window, evaluation_cutoff=end)
        engine._range_breakout = original_breakout
        engine._episode_state = original_episode_state
        labels = {}
        for record in state.classification_records:
            label = record.classification.value if record.classification is not None else "BOOTSTRAP_OR_UNCLASSIFIED"
            labels[label] = labels.get(label, 0) + 1
        reports.append({
            "input_candles": len(window),
            "first_open": window[0].timestamp_open.isoformat(),
            "last_close": window[-1].timestamp_close.isoformat(),
            "regime": state.regime.value,
            "final_episode_state_before_transition_override": episode_states[-1] if episode_states else None,
            "range_breakout_results": [x for x in breakout_calls if x is not None],
            "range_breakout_checks": len(breakout_calls),
            "meaningful_highs": len(state.meaningful_highs),
            "meaningful_lows": len(state.meaningful_lows),
            "confirmed_swings": len(state.confirmed_swings),
            "excluded_swings": len(state.excluded_swings),
            "classification_counts": labels,
            "uptrend_invalidations": sum(x == "UPTREND_INVALIDATED" for x in state.structural_events),
            "downtrend_invalidations": sum(x == "DOWNTREND_INVALIDATED" for x in state.structural_events),
            "episode_transition_events": sum("EPISODE" in x for x in state.structural_events),
            "latest_events": list(state.structural_events[-12:]),
            "meaningful_high_timestamps": [x.timestamp.isoformat() for x in state.meaningful_highs[-6:]],
            "meaningful_low_timestamps": [x.timestamp.isoformat() for x in state.meaningful_lows[-6:]],
        })
    print("ASTER_MS032_H1_WINDOW_DIAGNOSTICS=" + json.dumps(reports, sort_keys=True))
