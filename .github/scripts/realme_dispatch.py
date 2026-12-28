#!/usr/bin/env python3
"""Dispatch a daily verification request to the private Realme 7 ntfy checker.

Only a successfully signed-in per-item result is returned to the workflow for
publication. Transient device/network/helper failures are retried with bounded
attempts; a transient sign-in failure gets at most one extra attempt. If a check
or sign-in still fails, the last known good reports/page are left untouched, a
failure alert email is sent, and the workflow fails without publishing an error report.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import json
import os
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from send_alert import send_check_failure_alert, send_unreachable_alert
from verification_report import build_latest

DEFAULT_BASE_URL = "https://ntfy.sh"
DEFAULT_ATTEMPTS = 3
DEFAULT_ATTEMPT_TIMEOUT = 600
DEFAULT_POLL_INTERVAL = 5
DEFAULT_LOGIN_RETRIES = 1
DEVICE = "realme7"

PUBLISHABLE = "publishable"
DEVICE_TRANSIENT = "device_transient"
LOGIN_TRANSIENT = "login_transient"
LOGIN_PERMANENT = "login_permanent"
MALFORMED = "malformed"

TRANSIENT_LOGIN_MARKERS = (
    "network unavailable",
    "network_error",
    "network request failed",
    "timed out",
    "timeout",
    "request failed",
    "verification error",
    "device check failed",
    "login failed (http 5",
)
PERMANENT_LOGIN_MARKERS = (
    "invalid credentials",
    "2fa is not supported",
    "login challenge required",
    "login consent required",
    "rate limited",
    "app upgrade required",
    "device attestation unavailable",
    "device encryption key unavailable",
    "request blocked",
    "account id unavailable",
)


def _next_since(message_id: str) -> str:
    try:
        return format(int(str(message_id), 36) + 1, "x")
    except ValueError:
        return str(message_id)


def publish_request(base_url: str, topic: str, payload: Dict[str, Any]) -> None:
    url = f"{base_url.rstrip('/')}/{urllib.parse.quote(topic, safe='')}"
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        if not 200 <= response.status < 300:
            raise RuntimeError(f"ntfy publish HTTP {response.status}")


def poll_events(base_url: str, topic: str, since: str) -> List[Dict[str, Any]]:
    url = (
        f"{base_url.rstrip('/')}/{urllib.parse.quote(topic, safe='')}/json"
        f"?poll=1&since={urllib.parse.quote(since, safe='')}"
    )
    request = urllib.request.Request(url, method="GET")
    events: List[Dict[str, Any]] = []
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            if response.status != 200:
                return events
            for raw_line in response.read().decode("utf-8", errors="replace").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    events.append(event)
    except Exception:
        return []
    return events


def _sanitize_detail(raw: Any) -> str:
    import re

    text = str(raw if isinstance(raw, str) else "check failed")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(
        r"(?i)\b(password|passwd|secret|token|username|user|email|session|cookie|api_key|apikey)\s*[=:]\s*\S+",
        r"\1=<redacted>",
        text,
    )
    text = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "<email>", text)
    text = re.sub(r"\b\d{6,}\b", "<id>", text)
    text = re.sub(r"\b[A-Za-z0-9_-]{24,}\b", "<redacted>", text)
    return text[:200] or "check failed"


def _decode_result(container: Dict[str, Any], completed_at: str) -> Optional[Dict[str, Any]]:
    now_iso = completed_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(container.get("result_gzip_b64"), str):
        try:
            raw = gzip.decompress(base64.b64decode(container["result_gzip_b64"]))
            result = json.loads(raw.decode("utf-8"))
        except Exception:
            return None
    else:
        result = container.get("result")
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except ValueError:
                return None
    if not isinstance(result, dict):
        return None
    if result.get("check_status") == "error":
        if (
            isinstance(result.get("checked_at"), str)
            and result.get("login_status") in ("ok", "failed")
            and isinstance(result.get("items"), list)
        ):
            return result
        detail = _sanitize_detail(result.get("detail") or result.get("check_detail"))
        message = f"device check failed: {detail}"
        return {
            "schema": 1,
            "checked_at": now_iso,
            "login_status": "unknown",
            "login_detail": message,
            "check_status": "error",
            "check_detail": message,
            "items": [],
        }
    if (
        isinstance(result.get("checked_at"), str)
        and result.get("login_status") in ("ok", "failed")
        and isinstance(result.get("items"), list)
    ):
        return result
    return None


def parse_response(
    event: Dict[str, Any],
    expected_request_id: str,
    expected_attempt: int,
) -> Optional[Dict[str, Any]]:
    if event.get("event") != "message":
        return None
    body = event.get("message")
    if not isinstance(body, str):
        return None
    try:
        container = json.loads(body)
    except ValueError:
        return None
    if not isinstance(container, dict):
        return None
    if container.get("request_id") != expected_request_id:
        return None
    try:
        attempt = int(container.get("attempt"))
    except (TypeError, ValueError):
        return None
    if attempt != expected_attempt:
        return None
    if container.get("device") != DEVICE:
        return None
    completed_at = container.get("completed_at")
    if not isinstance(completed_at, str) or not completed_at:
        completed_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    result = _decode_result(container, completed_at)
    if result is None:
        return None
    return {
        "request_id": expected_request_id,
        "attempt": expected_attempt,
        "device": DEVICE,
        "completed_at": completed_at,
        "result": result,
    }


def classify_result(result: Any) -> str:
    """Classify a response result for publication/retry policy."""
    if not isinstance(result, dict):
        return MALFORMED
    if result.get("check_status") == "error":
        return DEVICE_TRANSIENT
    if result.get("login_status") != "ok":
        detail = " ".join(
            str(result.get("login_detail") or result.get("check_detail") or "").lower().split()
        )
        if any(marker in detail for marker in PERMANENT_LOGIN_MARKERS):
            return LOGIN_PERMANENT
        if any(marker in detail for marker in TRANSIENT_LOGIN_MARKERS):
            return LOGIN_TRANSIENT
        # Unknown/generic sign-in failure may be transient, but is limited to one retry.
        return LOGIN_TRANSIENT
    try:
        build_latest(result)
    except ValueError:
        return MALFORMED
    except Exception:
        return MALFORMED
    return PUBLISHABLE


def failure_detail(result: Any) -> str:
    if isinstance(result, dict):
        for key in ("check_detail", "login_detail", "detail"):
            value = result.get(key)
            if isinstance(value, str) and value.strip():
                return _sanitize_detail(value)
        try:
            build_latest(result)
        except ValueError as error:
            return _sanitize_detail(str(error))
        except Exception:
            pass
    return "check failed"


def dispatch(
    req_topic: str,
    resp_topic: str,
    base_url: str = DEFAULT_BASE_URL,
    attempts: int = DEFAULT_ATTEMPTS,
    attempt_timeout: int = DEFAULT_ATTEMPT_TIMEOUT,
    poll_interval: float = DEFAULT_POLL_INTERVAL,
    login_retries: int = DEFAULT_LOGIN_RETRIES,
    publish_fn: Callable[[str, str, Dict[str, Any]], None] = publish_request,
    poll_fn: Callable[[str, str, str], List[Dict[str, Any]]] = poll_events,
    now_fn: Callable[[], float] = time.time,
    sleep_fn: Callable[[float], None] = time.sleep,
    on_unreachable: Optional[Callable[[int, int], None]] = None,
) -> Optional[Dict[str, Any]]:
    last_failure: Optional[Dict[str, Any]] = None
    login_failures = 0
    for attempt in range(1, attempts + 1):
        request_id = str(uuid.uuid4())
        payload = {"request_id": request_id, "attempt": attempt, "ts": int(now_fn())}
        published = False
        for publish_try in range(2):
            try:
                publish_fn(base_url, req_topic, payload)
                published = True
                break
            except Exception:
                if publish_try == 0:
                    sleep_fn(1.0)
        if not published:
            continue
        deadline = now_fn() + attempt_timeout
        since = str(max(0, int(now_fn()) - 5))
        response_received = False
        while now_fn() < deadline:
            events = poll_fn(base_url, resp_topic, since)
            for event in events:
                message_id = event.get("id")
                if isinstance(message_id, str) and message_id:
                    since = _next_since(message_id)
                match = parse_response(event, request_id, attempt)
                if match is None:
                    continue
                kind = classify_result(match["result"])
                if kind == PUBLISHABLE:
                    return match
                last_failure = match
                response_received = True
                if kind == LOGIN_PERMANENT:
                    return last_failure
                if kind == LOGIN_TRANSIENT:
                    login_failures += 1
                    if login_failures > login_retries or attempt >= attempts:
                        return last_failure
                # device transient / malformed / retryable login: next bounded attempt
                break
            if response_received:
                break
            remaining = deadline - now_fn()
            if remaining <= 0:
                break
            sleep_fn(min(poll_interval, remaining))
    if last_failure is not None:
        return last_failure
    if on_unreachable is not None:
        on_unreachable(attempts, attempt_timeout)
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("verification-result.json"))
    parser.add_argument("--req-topic", default=os.environ.get("AETHERION_REALME_REQ_TOPIC", ""))
    parser.add_argument("--resp-topic", default=os.environ.get("AETHERION_REALME_RESP_TOPIC", ""))
    parser.add_argument("--base-url", default=os.environ.get("AETHERION_NTFY_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--attempts", type=int, default=int(os.environ.get("AETHERION_REALME_ATTEMPTS", DEFAULT_ATTEMPTS)))
    parser.add_argument(
        "--attempt-timeout",
        type=int,
        default=int(os.environ.get("AETHERION_REALME_ATTEMPT_TIMEOUT", DEFAULT_ATTEMPT_TIMEOUT)),
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=float(os.environ.get("AETHERION_REALME_POLL_INTERVAL", DEFAULT_POLL_INTERVAL)),
    )
    parser.add_argument(
        "--login-retries",
        type=int,
        default=int(os.environ.get("AETHERION_REALME_LOGIN_RETRIES", DEFAULT_LOGIN_RETRIES)),
    )
    args = parser.parse_args()
    req_topic = args.req_topic.strip()
    resp_topic = args.resp_topic.strip()
    if not req_topic or not resp_topic:
        print("Realme dispatch not configured: missing req/resp topic secrets", file=sys.stderr)
        return 2

    def unreachable(attempts: int, timeout: int) -> None:
        try:
            send_unreachable_alert(attempts, timeout)
        except Exception:
            print("unreachable alert email failed", file=sys.stderr)

    response = dispatch(
        req_topic=req_topic,
        resp_topic=resp_topic,
        base_url=args.base_url,
        attempts=args.attempts,
        attempt_timeout=args.attempt_timeout,
        poll_interval=args.poll_interval,
        login_retries=args.login_retries,
        on_unreachable=unreachable,
    )
    if response is None:
        print(f"Realme 7 unreachable after {args.attempts} attempts; reports not updated", file=sys.stderr)
        return 2
    result = response["result"]
    kind = classify_result(result)
    if kind != PUBLISHABLE:
        detail = failure_detail(result)
        checked_at = result.get("checked_at") if isinstance(result.get("checked_at"), str) else ""
        day = checked_at[:10] if len(checked_at) >= 10 else ""
        try:
            send_check_failure_alert(
                detail,
                attempts=response.get("attempt", 1),
                date=day,
                checked_at=checked_at,
            )
        except Exception:
            print("check failure alert email failed", file=sys.stderr)
        print(
            f"Realme 7 check failed on attempt {response.get('attempt', 1)} ({kind}): {detail}; "
            "reports/page left unchanged",
            file=sys.stderr,
        )
        return 3
    args.output.write_text(json.dumps(result, separators=(",", ":")) + "\n", encoding="utf-8")
    status = result.get("login_status", "unknown")
    print(f"Realme 7 response received on attempt {response['attempt']}; login_status={status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
