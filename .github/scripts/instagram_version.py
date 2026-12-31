#!/usr/bin/env python3
"""Resolve the latest stable Instagram Android version from public listings.

The daily workflow runs this alongside the Realme verification check. Several public
listings are tried with bounded retries and timeouts; only stable 5-part versions are
accepted (alpha/beta builds such as 461.0.0.0.115 have a zero 4th component and are
ignored). If every source is unavailable, the last known values from reports/latest.json
are preserved with status "unavailable" — no version is invented.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

VERSION_RE = re.compile(r"(?<!\d)(\d{1,4}(?:\.\d{1,4}){4})(?!\d)")
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

# First working source wins. Uptodown is the primary source; the others are fallbacks.
SOURCES: Sequence[Tuple[str, str]] = (
    ("uptodown", "https://instagram.en.uptodown.com/android/versions"),
    ("apkpure", "https://apkpure.net/instagram-app/com.instagram.android/download"),
    ("apkmirror", "https://www.apkmirror.com/apk/instagram/instagram-instagram/"),
    ("appbrain", "https://www.appbrain.com/app/instagram/com.instagram.android"),
)


def is_stable_version(version: str) -> bool:
    parts = version.split(".")
    if len(parts) != 5 or not all(part.isdigit() for part in parts):
        return False
    # Alpha/beta builds use a zero 4th component (for example 461.0.0.0.115);
    # stable builds have a non-zero 4th component (for example 460.0.0.45.74).
    return int(parts[3]) > 0


def normalize_version(raw: Any) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not VERSION_RE.fullmatch(text):
        return None
    return text if is_stable_version(text) else None


def extract_latest_stable(html: str) -> Optional[str]:
    """Return the highest stable 5-part Instagram version found in page HTML."""
    if not isinstance(html, str) or not html:
        return None
    best: Optional[Tuple[Tuple[int, ...], str]] = None
    for match in VERSION_RE.finditer(html):
        candidate = match.group(1)
        if not is_stable_version(candidate):
            continue
        key = tuple(int(part) for part in candidate.split("."))
        if best is None or key > best[0]:
            best = (key, ".".join(str(part) for part in key))
    return best[1] if best else None


def fetch_url(url: str, timeout: float) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "identity",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if not 200 <= response.status < 300:
            raise RuntimeError(f"HTTP {response.status}")
        return response.read(3_000_000).decode("utf-8", errors="replace")


def fetch_source(
    url: str,
    *,
    timeout: float,
    retries: int,
    fetch_fn: Callable[[str, float], str] = fetch_url,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Optional[str]:
    attempts = max(1, retries)
    for attempt in range(attempts):
        try:
            html = fetch_fn(url, timeout)
            version = extract_latest_stable(html)
            if version:
                return version
        except Exception:
            pass
        if attempt + 1 < attempts:
            sleep_fn(0.75 * (attempt + 1))
    return None


def fetch_latest(
    *,
    timeout: float = 10.0,
    retries: int = 2,
    fetch_fn: Callable[[str, float], str] = fetch_url,
    sleep_fn: Callable[[float], None] = time.sleep,
    sources: Sequence[Tuple[str, str]] = SOURCES,
) -> Tuple[Optional[str], Optional[str]]:
    for name, url in sources:
        version = fetch_source(
            url,
            timeout=timeout,
            retries=retries,
            fetch_fn=fetch_fn,
            sleep_fn=sleep_fn,
        )
        if version:
            return version, name
    return None, None


def load_previous(path: Path) -> Dict[str, Optional[str]]:
    empty: Dict[str, Optional[str]] = {
        "instagram_latest_version": None,
        "instagram_latest_checked_at": None,
        "instagram_latest_source": None,
    }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return empty
    if not isinstance(data, dict):
        return empty
    version = normalize_version(data.get("instagram_latest_version"))
    checked_at = data.get("instagram_latest_checked_at")
    if not isinstance(checked_at, str) or not checked_at.strip():
        checked_at = None
    source = data.get("instagram_latest_source")
    if not isinstance(source, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", source.strip()):
        source = None
    return {
        "instagram_latest_version": version,
        "instagram_latest_checked_at": checked_at.strip() if checked_at else None,
        "instagram_latest_source": source.strip() if source else None,
    }


def resolve_version(
    previous: Dict[str, Optional[str]],
    *,
    now: dt.datetime,
    timeout: float = 10.0,
    retries: int = 2,
    fetch_fn: Callable[[str, float], str] = fetch_url,
    sleep_fn: Callable[[float], None] = time.sleep,
    sources: Sequence[Tuple[str, str]] = SOURCES,
) -> Dict[str, Any]:
    version, source = fetch_latest(
        timeout=timeout,
        retries=retries,
        fetch_fn=fetch_fn,
        sleep_fn=sleep_fn,
        sources=sources,
    )
    if version:
        return {
            "instagram_latest_version": version,
            "instagram_latest_checked_at": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "instagram_latest_status": "ok",
            "instagram_latest_source": source,
        }
    return {
        "instagram_latest_version": previous.get("instagram_latest_version"),
        "instagram_latest_checked_at": previous.get("instagram_latest_checked_at"),
        "instagram_latest_status": "unavailable",
        "instagram_latest_source": previous.get("instagram_latest_source"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reports", type=Path, default=Path("reports"))
    parser.add_argument("--output", type=Path, default=Path("instagram-version.json"))
    parser.add_argument("--now", default="")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--retries", type=int, default=2)
    args = parser.parse_args()

    now = dt.datetime.now(dt.timezone.utc)
    if args.now:
        try:
            parsed = dt.datetime.fromisoformat(args.now.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            now = parsed
        except ValueError:
            pass

    previous = load_previous(args.reports / "latest.json")
    result = resolve_version(
        previous,
        now=now,
        timeout=max(1.0, args.timeout),
        retries=max(1, args.retries),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    version = result.get("instagram_latest_version") or "unknown"
    status = result.get("instagram_latest_status")
    source = result.get("instagram_latest_source") or "none"
    print(f"Instagram latest stable: {version} (status={status}, source={source})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
