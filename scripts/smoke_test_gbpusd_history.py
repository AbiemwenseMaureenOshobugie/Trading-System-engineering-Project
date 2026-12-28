"""Run bounded live H1 and M15 retrieval smoke tests against Twelve Data.

Each interval makes exactly one small historical request for the configured
four-day window. Output is written to a temporary directory and discarded.
This does not run the full historical retrieval or modify committed datasets.
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import retrieve_gbpusd_history as retrieval

UTC = timezone.utc
TEST_START = datetime(2020, 1, 30, 0, 0, tzinfo=UTC)
TEST_END = datetime(2020, 2, 3, 0, 0, tzinfo=UTC)


def main() -> int:
    api_key = os.environ.get("TWELVEDATA_API_KEY", "")
    if not api_key:
        print("TWELVEDATA_API_KEY not set", file=sys.stderr)
        return 1

    # Bound the imported retrieval functions to a short historical window.
    retrieval.START_DATE = TEST_START
    retrieval._latest_completed_boundary = lambda step: TEST_END

    with tempfile.TemporaryDirectory(prefix="gbpusd-retrieval-smoke-") as temp:
        output_dir = Path(temp)
        for label, filename in (("H1", "GBPUSD60.csv"), ("M15", "GBPUSD15.csv")):
            rows = retrieval._fetch_interval(api_key, label)
            if not rows:
                raise RuntimeError(f"{label}: Twelve Data returned no candles")
            normalised = retrieval._normalise(rows, label)
            if not normalised:
                raise RuntimeError(f"{label}: normalization returned no candles")
            validation = retrieval._validate(normalised, label)
            output = output_dir / filename
            digest = retrieval._write_csv(normalised, output)

            first_line = output.read_text(encoding="utf-8").splitlines()[0]
            if len(first_line.split("\t")) != 6:
                raise RuntimeError(f"{label}: output is not six-column TSV")
            if validation.get("error"):
                raise RuntimeError(f"{label}: validation failed: {validation['error']}")

            print(
                f"{label}: PASS | rows={len(normalised)} | "
                f"first={normalised[0][0]} | last={normalised[-1][0]} | "
                f"sha256={digest}"
            )
            print(
                f"  weekend_closure_gaps={validation['weekend_closure_gaps']} "
                f"unclassified_long_gaps={validation['unclassified_long_gaps']} "
                f"missing_weekday_gaps={validation['missing_weekday_gaps']}"
            )

    print("Both bounded live retrieval smoke tests passed. No replay files were changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
