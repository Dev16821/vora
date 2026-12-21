"""Internet connectivity check, implemented by the Rust engine."""

from __future__ import annotations

from . import _rust

CHECK_URLS = [
    "https://www.google.com/generate_204",
    "https://www.cloudflare.com/cdn-cgi/trace",
]


def check_internet_connection(timeout: float = 3) -> bool:
    """Return True when at least one probe endpoint answers with a 2xx/3xx."""
    return bool(
        _rust.call("check_internet", timeout=timeout, _timeout=float(timeout) + 15)
    )
