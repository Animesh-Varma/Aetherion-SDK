#!/usr/bin/env python3
"""Build public daily-verification reports from a publishable Android harness result.

Only a result from a real sign-in with per-item results is publishable. Transient
device/network/login failures are retried by the dispatcher and, if they persist,
are alerted by email while the last known good reports/page stay unchanged.
"""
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
VERSION_RE = re.compile(r"^\d{1,4}(?:\.\d{1,4}){4}$")
VERSION_CODE_RE = re.compile(r"^\d{1,20}$")
SOURCE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")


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


def clean_version(raw: Any, *, stable_only: bool = False) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not VERSION_RE.fullmatch(text):
        return None
    if stable_only and int(text.split(".")[3]) == 0:
        return None
    return text


def clean_version_code(raw: Any) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    return text if VERSION_CODE_RE.fullmatch(text) else None


def clean_source(raw: Any) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    return text if SOURCE_RE.fullmatch(text) else None


def clean_timestamp(raw: Any) -> Optional[str]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def normalize_version_info(raw: Any) -> Dict[str, Any]:
    """Validate/normalize public Instagram version metadata; never invent values."""
    source = raw if isinstance(raw, dict) else {}
    latest_version = clean_version(source.get("instagram_latest_version"), stable_only=True)
    latest_status = source.get("instagram_latest_status")
    if latest_version is None:
        latest_status = "unavailable"
    elif latest_status not in ("ok", "unavailable"):
        latest_status = "unavailable"
    return {
        "instagram_latest_version": latest_version,
        "instagram_latest_checked_at": clean_timestamp(source.get("instagram_latest_checked_at")),
        "instagram_latest_status": latest_status,
        "instagram_latest_source": clean_source(source.get("instagram_latest_source")),
    }


def normalize_history_versions(raw: Any) -> Dict[str, Any]:
    """Preserve only sanitized public version metadata for a history day."""
    source = raw if isinstance(raw, dict) else {}
    latest_version = clean_version(source.get("instagram_latest_version"), stable_only=True)
    status = source.get("instagram_latest_status")
    if status not in ("ok", "unavailable"):
        status = None
    if latest_version is None and status == "ok":
        status = None
    return {
        "instagram_reference_version": clean_version(source.get("instagram_reference_version")),
        "instagram_latest_version": latest_version,
        "instagram_latest_checked_at": clean_timestamp(
            source.get("instagram_latest_checked_at")
        ),
        "instagram_latest_status": status,
        "instagram_latest_source": clean_source(source.get("instagram_latest_source")),
    }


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


def build_latest(
    raw: Any,
    now: Optional[dt.datetime] = None,
    version_info: Any = None,
) -> Dict[str, Any]:
    """Validate and normalize a publishable result; raise ValueError otherwise.

    A publishable result requires login_status == "ok", no check error, and exactly
    one real passed/broken result for every live index. Error/login-failure results
    must never overwrite the last good report or page.
    """
    if not isinstance(raw, dict):
        raise ValueError("verification result is missing or not a JSON object")
    raw_checked = raw.get("checked_at")
    if not isinstance(raw_checked, str) or not raw_checked.strip():
        raise ValueError("verification result has no checked_at timestamp")
    try:
        dt.datetime.fromisoformat(raw_checked.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("verification result has an invalid checked_at timestamp") from None
    raw_check = raw.get("check_status", "ok")
    if raw_check == "error":
        detail = raw.get("check_detail")
        reason = sanitize_detail(detail) if isinstance(detail, str) and detail.strip() else "device check failed"
        raise ValueError(f"check error (not a per-item result): {reason}")
    if raw_check not in (None, "ok"):
        raise ValueError("verification result has an invalid check_status")
    raw_login = raw.get("login_status")
    if raw_login == "failed":
        reason = raw.get("login_detail")
        detail = sanitize_detail(reason) if isinstance(reason, str) and reason.strip() else "login failed"
        raise ValueError(f"sign-in did not succeed: {detail}")
    if raw_login != "ok":
        raise ValueError("verification result did not confirm a successful sign-in")

    now = now or utc_now()
    checked_at = normalize_checked_at(raw_checked, now)
    items = raw.get("items")
    if not isinstance(items, list):
        raise ValueError("verification result has no items list")

    raw_items: Dict[str, Dict[str, Any]] = {}
    for entry in items:
        if not isinstance(entry, dict):
            continue
        idx = str(entry.get("index") or "")
        if idx not in dict(LIVE_ITEMS):
            continue
        if idx in raw_items:
            raise ValueError(f"verification result has duplicate item {idx}")
        raw_items[idx] = entry

    items_out: List[Dict[str, Any]] = []
    for idx, name in LIVE_ITEMS:
        entry = raw_items.get(idx)
        if not isinstance(entry, dict):
            raise ValueError(f"verification result is missing item {idx}")
        raw_status = str(entry.get("status") or "").lower()
        if raw_status == "passed":
            status = "passed"
        elif raw_status == "broken":
            status = "broken"
        else:
            raise ValueError(f"verification result has invalid status for item {idx}")
        raw_detail = entry.get("detail")
        detail = sanitize_detail(raw_detail) if raw_detail else (
            "verified and cleaned up" if status == "passed" else "verification failed"
        )
        items_out.append(
            {"index": idx, "name": name, "status": status, "detail": detail}
        )

    broken = [item["index"] for item in items_out if item["status"] == "broken"]
    versions = normalize_version_info(version_info)
    return {
        "schema": 2,
        "date": checked_at[:10],
        "checked_at": checked_at,
        "schedule": dict(SCHEDULE),
        "check_status": "ok",
        "check_detail": None,
        "live_total": len(LIVE_ITEMS),
        "broken_count": len(broken),
        "broken_indices": broken,
        "login": {"status": "ok", "detail": None},
        "instagram_reference_version": clean_version(raw.get("instagram_reference_version")),
        "instagram_reference_version_code": clean_version_code(
            raw.get("instagram_reference_version_code")
        ),
        "instagram_latest_version": versions["instagram_latest_version"],
        "instagram_latest_checked_at": versions["instagram_latest_checked_at"],
        "instagram_latest_status": versions["instagram_latest_status"],
        "instagram_latest_source": versions["instagram_latest_source"],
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
                    # Keep legacy error entries readable, but never create new ones.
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
                        **normalize_history_versions(day),
                    }
        except Exception:
            days = {}
    days[latest["date"]] = {
        "date": latest["date"],
        "check_status": latest.get("check_status", "ok"),
        "broken_count": latest["broken_count"],
        "broken_indices": list(latest["broken_indices"]),
        "detail": latest.get("check_detail"),
        **normalize_history_versions(latest),
    }
    ordered = sorted(days.values(), key=lambda day: day["date"])[-HISTORY_DAYS:]
    return {"schema": 3, "schedule": dict(SCHEDULE), "days": ordered}


def render_markdown(latest: Dict[str, Any]) -> str:
    checked = latest["checked_at"]
    broken = latest["broken_count"]
    if broken == 0:
        summary = "All 6 live-verified items passed."
    else:
        summary = f"{broken} of 6 live-verified items broken."
    login = latest["login"]
    login_line = "Login: ok" if login["status"] == "ok" else f"Login: not verified — {login['detail']}"
    ref_version = latest.get("instagram_reference_version")
    ref_code = latest.get("instagram_reference_version_code")
    ref_text = ref_version or "unknown"
    if ref_version and ref_code:
        ref_text += f" (code {ref_code})"
    latest_version = latest.get("instagram_latest_version")
    if latest_version:
        latest_text = latest_version
        details = []
        latest_checked = latest.get("instagram_latest_checked_at")
        if latest_checked:
            details.append(f"checked {latest_checked[:10]}")
        if latest.get("instagram_latest_status") != "ok":
            details.append("latest check unavailable")
        if latest.get("instagram_latest_source"):
            details.append(f"source {latest.get('instagram_latest_source')}")
        if details:
            latest_text += f" ({', '.join(details)})"
    else:
        latest_text = "unknown (source unavailable)"
    version_line = f"Instagram reference: {ref_text} · Latest stable verified: {latest_text}"
    if ref_version and latest_version and ref_version != latest_version:
        version_line += " · reference update planned"
    lines = [
        f"# Daily verification — {latest['date']}",
        "",
        f"Checked at {checked} · schedule 06:30 UTC (12:00 IST)",
        "",
        f"**Summary:** {summary}",
        "",
        login_line,
        "",
        version_line,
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
    parser.add_argument("--version-result", type=Path, default=Path("instagram-version.json"))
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
    version_info = None
    if args.version_result.is_file():
        try:
            version_info = json.loads(args.version_result.read_text(encoding="utf-8"))
        except Exception:
            version_info = None

    try:
        latest = build_latest(raw, now, version_info)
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

    if latest["broken_count"] == 0:
        label = "all green"
    else:
        label = f"{latest['broken_count']} broken"
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write(f"date={latest['date']}\n")
            out.write(f"broken_count={latest['broken_count']}\n")
            out.write("check_status=ok\n")
            out.write("login_status=ok\n")
            out.write(f"commit_label={label}\n")
    print(f"wrote reports/latest.json, history.json, {latest['date']}.md ({label})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
