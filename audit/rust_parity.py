"""Interim parity check of the Rust engine against the recorded cases.

Runs the ``vora-scrape`` binary directly through the subprocess bridge while
the Python implementation still exists. After the migration is accepted,
``audit/parity_check.py`` covers the same cases through the Python facades.

Run from the repository root (fixture server running for scrape cases):
    py audit/rust_parity.py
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

from backend.web_scrapping import _rust  # noqa: E402

STORAGE_FILE = str(ROOT / "backend" / "web_scrapping" / "scraped_data.json")

OPS = {
    "validate_url": "validate_url",
    "scrape_from_web": "scrape",
    "normalize_url": "normalize_url",
    "is_url_scraped": "is_url_scraped",
    "check_internet_connection": "check_internet",
}


class _Omitted:
    pass


_OMITTED = _Omitted()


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


def call(op: str, args: list):
    cooked = [decode(arg) for arg in args]
    payload = [arg for arg in cooked if arg is not _OMITTED]
    if op in {"is_url_scraped"}:
        return _rust.call(op, url=payload[0], storage_path=STORAGE_FILE, _timeout=30)
    if op in {"check_internet"}:
        return _rust.call(op, timeout=payload[0] if payload else 3, _timeout=30)
    return _rust.call(op, url=payload[0], _timeout=30)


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
            op = OPS.get(name)
            if op is None:
                continue
            expected_error = case.get("error")
            if expected_error and not expected_error.startswith(("ValueError:", "TypeError:", "OverflowError:")):
                totals.setdefault(name, [0, 0, 0])[2] += 1
                continue
            try:
                actual = call(op, case.get("args", []))
                actual_error = None
            except Exception as exc:  # noqa: BLE001 - parity compares real exceptions
                actual = None
                actual_error = f"{type(exc).__name__}: {exc}"

            stat = totals.setdefault(name, [0, 0, 0])
            if expected_error:
                if actual_error == expected_error:
                    stat[0] += 1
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
