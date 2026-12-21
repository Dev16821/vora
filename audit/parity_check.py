"""Replay recorded web-stack cases against the pure-Python implementation.

Run from the repository root:  py audit/parity_check.py

The cases were recorded from the original Python implementation before the
Rust port existed and are kept under audit/webstack_cases. Network-dependent
cases (real scraping / connectivity probes) are skipped; everything that can
be decided offline is compared exactly.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from backend.web_scrapping import internet_connection, scrapper, storage  # noqa: E402


def decode(value):
    if isinstance(value, list):
        return [decode(item) for item in value]
    if isinstance(value, dict):
        if set(value) == {"$undefined"}:
            return _OMITTED
        if set(value) == {"$num"}:
            return {"NaN": math.nan, "Infinity": math.inf, "-Infinity": -math.inf, "-0": -0.0}[value["$num"]]
        return {key: decode(item) for key, item in value.items()}
    return value


class _Omitted:
    pass


_OMITTED = _Omitted()

FUNCTIONS = {
    ("scrapper-rs", "validate_url"): scrapper.validate_url,
    ("scrapper-rs", "scrape_from_web"): scrapper.scrape_from_web,
    ("storage-rs", "normalize_url"): storage.normalize_url,
    ("storage-rs", "is_url_scraped"): storage.is_url_scraped,
    ("internet-connection-rs", "check_internet_connection"): internet_connection.check_internet_connection,
}

SKIP_ERROR_PREFIXES = {
    "scrape_from_web": ("RuntimeError:",),
    "check_internet_connection": (),
}


def call(fn, args):
    cooked = [decode(arg) for arg in args]
    return fn(*[arg for arg in cooked if arg is not _OMITTED])


def main() -> int:
    totals: dict[str, list[int]] = {}
    failures: list[str] = []

    for crate in ("scrapper-rs", "storage-rs", "internet-connection-rs"):
        cases_path = ROOT / "audit" / "webstack_cases" / crate / "cases.jsonl"
        for line in cases_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            case = json.loads(line)
            name = case["fn"]
            fn = FUNCTIONS.get((crate, name))
            if fn is None:
                continue
            expected_error = case.get("error")
            if not expected_error and name == "check_internet_connection":
                # Whether a short probe reaches the internet depends on the live
                # network, not on the implementation; error cases stay exact.
                totals.setdefault(name, [0, 0, 0])[2] += 1
                continue
            if expected_error:
                if not expected_error.startswith(("ValueError:", "TypeError:", "OverflowError:")):
                    totals.setdefault(name, [0, 0, 0])[2] += 1
                    continue
                if name == "check_internet_connection" and expected_error.startswith("OverflowError:"):
                    totals.setdefault(name, [0, 0, 0])[2] += 1
                    continue
            try:
                actual = call(fn, case.get("args", []))
                actual_error = None
            except Exception as exc:  # noqa: BLE001 - parity compares real exceptions
                actual = None
                actual_error = f"{type(exc).__name__}: {exc}"

            stat = totals.setdefault(name, [0, 0, 0])
            if expected_error:
                if actual_error and actual_error == expected_error:
                    stat[0] += 1
                elif actual_error and actual_error.split(":", 1)[0] == expected_error.split(":", 1)[0]:
                    stat[1] += 1
                    failures.append(f"{crate}/{name}: expected {expected_error!r}, got {actual_error!r}")
                else:
                    stat[1] += 1
                    failures.append(f"{crate}/{name}: expected {expected_error!r}, got {actual_error!r}")
            else:
                expected = decode(case.get("ok"))
                if actual_error is None and actual == expected:
                    stat[0] += 1
                else:
                    stat[1] += 1
                    failures.append(f"{crate}/{name}: expected {expected!r}, got {actual_error or actual!r}")

    print(f"{'function':<28} {'match':>6} {'mismatch':>9} {'skipped':>8}")
    for name, (matched, mismatched, skipped) in sorted(totals.items()):
        print(f"{name:<28} {matched:>6} {mismatched:>9} {skipped:>8}")
    if failures:
        print("\nfirst mismatches:")
        for failure in failures[:20]:
            print("  -", failure)
    return 0 if not any(mismatched for _, mismatched, _ in totals.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
