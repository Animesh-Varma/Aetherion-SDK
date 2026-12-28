#!/usr/bin/env python3
"""Send a concise Gmail API alert when daily verification finds breakage or login failure."""
from __future__ import annotations

import argparse
import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict

REPORT_LINK = "https://animesh-varma.github.io/Aetherion-SDK/"
TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


def is_check_error(latest: Dict[str, Any]) -> bool:
    return latest.get("check_status") == "error" or latest.get("login", {}).get("status") != "ok"


def should_alert(latest: Dict[str, Any]) -> bool:
    return bool(latest.get("broken_count", 0)) or is_check_error(latest)


def build_subject(latest: Dict[str, Any]) -> str:
    date = latest.get("date", "unknown-date")
    broken = int(latest.get("broken_count") or 0)
    if is_check_error(latest):
        return f"[Aetherion] Daily check failed — sign-in failed ({date})"
    if broken:
        return f"[Aetherion] Daily verification — {broken} broken ({date})"
    return f"[Aetherion] Daily verification — all green ({date})"


def build_body(latest: Dict[str, Any]) -> str:
    date = latest.get("date", "unknown-date")
    checked_at = latest.get("checked_at", "")
    lines = [
        f"Daily Aetherion verification for {date} (checked at {checked_at}).",
        "",
    ]
    if is_check_error(latest):
        detail = latest.get("check_detail") or latest.get("login", {}).get("detail") or "unknown reason"
        lines.append(f"Sign-in/check failed: {detail}")
        lines.append(
            "The six live-verified items were not checked; no item breakage is implied."
        )
        lines.append("")
        lines.append(f"Report: {REPORT_LINK}")
        return "\n".join(lines)
    lines.append("Login: ok")
    lines.append("")
    items = latest.get("items") or []
    broken = [item for item in items if item.get("status") == "broken"]
    if broken:
        lines.append("Broken items:")
        for item in broken:
            lines.append(
                f"- {item.get('index')} {item.get('name')} ({item.get('status', 'broken')}): "
                f"{item.get('detail')}"
            )
        lines.append("")
    else:
        lines.append("All 6 live-verified items passed.")
        lines.append("")
    lines.append(f"Report: {REPORT_LINK}")
    return "\n".join(lines)


def build_mime(to_email: str, subject: str, body: str, sender: str = "") -> bytes:
    message = EmailMessage()
    message["To"] = to_email
    message["Subject"] = subject
    clean_sender = sender.strip()
    if clean_sender:
        message["From"] = clean_sender
    message.set_content(body)
    return message.as_bytes()


def encode_gmail_message(mime: bytes) -> str:
    return base64.urlsafe_b64encode(mime).decode("ascii")


def refresh_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    data = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        TOKEN_URL,
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"gmail token HTTP {error.code}") from None
    except Exception:
        raise RuntimeError("gmail token request failed") from None
    token = payload.get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("gmail token response missing access_token")
    return token


def send_gmail_message(access_token: str, raw_message: str) -> None:
    data = json.dumps({"raw": raw_message}).encode("utf-8")
    request = urllib.request.Request(
        GMAIL_SEND_URL,
        data=data,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError(f"gmail send HTTP {response.status}")
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"gmail send HTTP {error.code}") from None
    except RuntimeError:
        raise
    except Exception:
        raise RuntimeError("gmail send request failed") from None


def build_unreachable_subject(date: str) -> str:
    return f"[Aetherion] Daily check failed — Realme 7 unreachable ({date})"


def build_unreachable_body(date: str, attempts: int, timeout_minutes: int) -> str:
    return "\n".join(
        [
            f"Daily Aetherion check for {date} could not reach the Realme 7 checker.",
            f"Attempts: {attempts} (waited {timeout_minutes} minutes for each response).",
            "The SDK availability reports and page were not updated.",
            f"Report: {REPORT_LINK}",
        ]
    )


def build_check_failure_subject(date: str) -> str:
    return f"[Aetherion] Daily check failed — reports preserved ({date})"


def build_check_failure_body(
    date: str,
    detail: str,
    attempts: int = 1,
    checked_at: str = "",
) -> str:
    lines = [
        f"Daily Aetherion verification for {date} did not publish a new report.",
        f"Reason: {detail}",
        f"Dispatch attempts: {attempts}",
    ]
    if checked_at:
        lines.append(f"Last attempt at: {checked_at}")
    lines += [
        "",
        "The SDK availability reports and page were left unchanged; the last known good report remains live.",
        "No item breakage is implied by this check failure.",
        "",
        f"Report: {REPORT_LINK}",
    ]
    return "\n".join(lines)


def _mail_config():
    recipient = os.environ.get("AETHERION_NOTIFY_EMAIL", "").strip()
    client_id = os.environ.get("GMAIL_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GMAIL_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("GMAIL_REFRESH_TOKEN", "").strip()
    if not all([recipient, client_id, client_secret, refresh_token]):
        return None
    return recipient, client_id, client_secret, refresh_token


def send_check_failure_alert(
    detail: str,
    attempts: int = 1,
    date: str = "",
    checked_at: str = "",
) -> bool:
    import datetime as dt

    day = date or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    config = _mail_config()
    if config is None:
        print("check failure alert not sent: missing mail secrets")
        return False
    recipient, client_id, client_secret, refresh_token = config
    sender = os.environ.get("AETHERION_ALERT_SENDER", "").strip()
    token = refresh_access_token(client_id, client_secret, refresh_token)
    mime = build_mime(
        recipient,
        build_check_failure_subject(day),
        build_check_failure_body(day, detail, attempts, checked_at),
        sender,
    )
    send_gmail_message(token, encode_gmail_message(mime))
    print(f"check failure alert sent for {day} after {attempts} attempt(s)")
    return True


def send_unreachable_alert(attempts: int, attempt_timeout: int, date: str = "") -> bool:
    import datetime as dt

    day = date or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    recipient = os.environ.get("AETHERION_NOTIFY_EMAIL", "").strip()
    client_id = os.environ.get("GMAIL_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GMAIL_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("GMAIL_REFRESH_TOKEN", "").strip()
    if not all([recipient, client_id, client_secret, refresh_token]):
        print("unreachable alert not sent: missing mail secrets")
        return False
    sender = os.environ.get("AETHERION_ALERT_SENDER", "").strip()
    token = refresh_access_token(client_id, client_secret, refresh_token)
    mime = build_mime(
        recipient,
        build_unreachable_subject(day),
        build_unreachable_body(day, attempts, max(1, attempt_timeout // 60)),
        sender,
    )
    send_gmail_message(token, encode_gmail_message(mime))
    print(f"unreachable alert sent for {day} after {attempts} attempts")
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=Path("reports/latest.json"))
    args = parser.parse_args()
    if not args.report.is_file():
        print("no report to alert on")
        return 0
    latest = json.loads(args.report.read_text(encoding="utf-8"))
    if not should_alert(latest):
        print("verification all green; no alert sent")
        return 0
    recipient = os.environ.get("AETHERION_NOTIFY_EMAIL", "").strip()
    client_id = os.environ.get("GMAIL_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GMAIL_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("GMAIL_REFRESH_TOKEN", "").strip()
    if not all([recipient, client_id, client_secret, refresh_token]):
        print("alert not sent: missing mail secrets")
        return 2
    sender = os.environ.get("AETHERION_ALERT_SENDER", "").strip()
    token = refresh_access_token(client_id, client_secret, refresh_token)
    mime = build_mime(recipient, build_subject(latest), build_body(latest), sender)
    send_gmail_message(token, encode_gmail_message(mime))
    print(f"alert sent for {latest.get('date')} ({latest.get('broken_count', 0)} broken)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
