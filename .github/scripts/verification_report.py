#!/usr/bin/env python3
"""Build public daily-verification reports from the Android harness JSON result."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

LIVE_ITEMS = [
    ("001", "Colour"),
    ("002", "Music"),
    ("003", "Visibility"),
    ("004", "GIF"),
    ("005", "Location"),
    ("027", "Post Count"),
]
SCHEDULE = {"cron": "30 6 * * *", "utc": "06:30 UTC", "ist": "12:00 IST"}
REPORT_LINK = "https://animesh-varma.github.io/Aetherion-SDK/"
HISTORY_DAYS = 31


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def sanitize_detail(raw: Any) -> str:
    if not isinstance(raw, str):
        return "verification failed"
    text = re.sub(r"\s+", " ", raw).strip()
    text = re.sub(
        r"(?i)\b(password|passwd|secret|token|username|user|email|session|cookie|api_key|apikey)\s*[=:]\s*\S+",
        r"\1=<redacted>",
        text,
    )
    text = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "<email>", text)
    text = re.sub(r"\b\d{6,}\b", "<id>", text)
    text = re.sub(r"\b[A-Za-z0-9_-]{24,}\b", "<redacted>", text)
    return text[:200] or "verification failed"


def normalize_checked_at(raw: Any, now: dt.datetime) -> str:
    if isinstance(raw, str) and raw.strip():
        candidate = raw.strip()
        try:
            parsed = dt.datetime.fromisoformat(candidate.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return parsed.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
    return now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_latest(raw: Any, now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("verification result is missing or not a JSON object")
    raw_checked = raw.get("checked_at")
    if not isinstance(raw_checked, str) or not raw_checked.strip():
        raise ValueError("verification result has no checked_at timestamp")
    try:
        dt.datetime.fromisoformat(raw_checked.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("verification result has an invalid checked_at timestamp") from None
    now = now or utc_now()
    checked_at = normalize_checked_at(raw_checked, now)
    raw_login = raw.get("login_status")
    if raw_login not in ("ok", "failed"):
        raise ValueError("verification result has an invalid login_status")
    raw_check = raw.get("check_status", "ok")
    if raw_check not in ("ok", "error"):
        raise ValueError("verification result has an invalid check_status")
    login_status = str(raw_login)
    login_detail: Optional[str] = None
    if isinstance(raw.get("login_detail"), str) and raw["login_detail"].strip():
        login_detail = sanitize_detail(raw["login_detail"])
    raw_items: Dict[str, Dict[str, Any]] = {}
    items = raw.get("items")
    if not isinstance(items, list):
        raise ValueError("verification result has no items list")
    for entry in items:
        if not isinstance(entry, dict):
            continue
        idx = str(entry.get("index") or "")
        if idx in dict(LIVE_ITEMS):
            raw_items[idx] = entry

    items_out: List[Dict[str, Any]] = []
    check_status = "ok"
    check_detail: Optional[str] = None
    if login_status != "ok" or raw_check == "error":
        check_status = "error"
        if login_status != "ok":
            reason = login_detail or "login failed"
            if not reason.lower().startswith(("login failed", "device check failed", "check failed")):
                reason = f"login failed: {reason}"
            login_detail = sanitize_detail(reason)
            check_detail = login_detail
        else:
            raw_check_detail = raw.get("check_detail")
            check_detail = sanitize_detail(
                raw_check_detail if isinstance(raw_check_detail, str) and raw_check_detail.strip()
                else "device network unavailable"
            )
        for idx, name in LIVE_ITEMS:
            items_out.append(
                {
                    "index": idx,
                    "name": name,
                    "status": "not_checked",
                    "detail": check_detail,
                }
            )
    else:
        for idx, name in LIVE_ITEMS:
            entry = raw_items.get(idx)
            if not isinstance(entry, dict):
                status, detail = "broken", "missing result from verification harness"
            else:
                raw_status = str(entry.get("status") or "").lower()
                status = "passed" if raw_status == "passed" else "broken"
                raw_detail = entry.get("detail")
                detail = sanitize_detail(raw_detail) if raw_detail else (
                    "verified and cleaned up" if status == "passed" else "verification failed"
                )
            items_out.append(
                {"index": idx, "name": name, "status": status, "detail": detail}
            )

    broken = [item["index"] for item in items_out if item["status"] == "broken"]
    return {
        "schema": 2,
        "date": checked_at[:10],
        "checked_at": checked_at,
        "schedule": dict(SCHEDULE),
        "check_status": check_status,
        "check_detail": check_detail,
        "live_total": len(LIVE_ITEMS),
        "broken_count": len(broken),
        "broken_indices": broken,
        "login": {"status": login_status, "detail": login_detail},
        "items": items_out,
    }

def update_history(path: Path, latest: Dict[str, Any]) -> Dict[str, Any]:
    days: Dict[str, Dict[str, Any]] = {}
    if path.is_file():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(existing, dict) and isinstance(existing.get("days"), list):
                for day in existing["days"]:
                    if not isinstance(day, dict):
                        continue
                    date = str(day.get("date") or "")
                    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
                        continue
                    day_status = "error" if day.get("check_status") == "error" else "ok"
                    broken_count = 0 if day_status == "error" else max(
                        0, int(day.get("broken_count") or 0)
                    )
                    detail_raw = day.get("detail")
                    detail = sanitize_detail(detail_raw) if isinstance(detail_raw, str) and detail_raw.strip() else None
                    days[date] = {
                        "date": date,
                        "check_status": day_status,
                        "broken_count": broken_count,
                        "broken_indices": [] if day_status == "error" else [
                            str(x) for x in (day.get("broken_indices") or [])
                        ],
                        "detail": detail,
                    }
        except Exception:
            days = {}
    days[latest["date"]] = {
        "date": latest["date"],
        "check_status": latest.get("check_status", "ok"),
        "broken_count": latest["broken_count"],
        "broken_indices": list(latest["broken_indices"]),
        "detail": latest.get("check_detail"),
    }
    ordered = sorted(days.values(), key=lambda day: day["date"])[-HISTORY_DAYS:]
    return {"schema": 2, "schedule": dict(SCHEDULE), "days": ordered}


def render_markdown(latest: Dict[str, Any]) -> str:
    checked = latest["checked_at"]
    broken = latest["broken_count"]
    check_error = latest.get("check_status") == "error"
    if check_error:
        summary = (
            f"Check failed — {latest.get('check_detail') or 'sign-in failed'}. "
            "Live-verified items were not checked; no item breakage is implied."
        )
    elif broken == 0:
        summary = "All 6 live-verified items passed."
    else:
        summary = f"{broken} of 6 live-verified items broken."
    login = latest["login"]
    login_line = "Login: ok" if login["status"] == "ok" else f"Login: failed — {login['detail']}"
    lines = [
        f"# Daily verification — {latest['date']}",
        "",
        f"Checked at {checked} · schedule 06:30 UTC (12:00 IST)",
        "",
        f"**Summary:** {summary}",
        "",
        login_line,
        "",
        "| Item | Index | Status | Detail |",
        "|---|---|---|---|",
    ]
    for item in latest["items"]:
        status_label = {
            "passed": "Passed",
            "broken": "Broken",
            "not_checked": "Not checked",
        }.get(item["status"], "Not checked")
        detail = str(item["detail"]).replace("|", "\\|")
        lines.append(f"| {item['name']} | {item['index']} | {status_label} | {detail} |")
    lines += [
        "",
        f"Report: [SDK availability]({REPORT_LINK})",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--result", type=Path, default=Path("verification-result.json"))
    parser.add_argument("--reports", type=Path, default=Path("reports"))
    parser.add_argument("--now", default="")
    args = parser.parse_args()

    now = utc_now()
    if args.now:
        try:
            now = dt.datetime.fromisoformat(args.now.replace("Z", "+00:00"))
            if now.tzinfo is None:
                now = now.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            pass

    raw = None
    if args.result.is_file():
        try:
            raw = json.loads(args.result.read_text(encoding="utf-8"))
        except Exception:
            raw = None

    try:
        latest = build_latest(raw, now)
    except ValueError as error:
        print(f"no report written: {error}", file=sys.stderr)
        return 2
    history = update_history(args.reports / "history.json", latest)
    markdown = render_markdown(latest)
    args.reports.mkdir(parents=True, exist_ok=True)
    (args.reports / "latest.json").write_text(
        json.dumps(latest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (args.reports / "history.json").write_text(
        json.dumps(history, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (args.reports / f"{latest['date']}.md").write_text(markdown, encoding="utf-8")

    if latest.get("check_status") == "error":
        label = "check failed"
    elif latest["broken_count"] == 0:
        label = "all green"
    else:
        label = f"{latest['broken_count']} broken"
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write(f"date={latest['date']}\n")
            out.write(f"broken_count={latest['broken_count']}\n")
            out.write(f"check_status={latest.get('check_status', 'ok')}\n")
            out.write(f"login_status={latest['login']['status']}\n")
            out.write(f"commit_label={label}\n")
    print(f"wrote reports/latest.json, history.json, {latest['date']}.md ({label})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
