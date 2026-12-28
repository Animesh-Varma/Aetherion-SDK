import base64
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_script(name):
    path = ROOT / ".github" / "scripts" / name
    spec = importlib.util.spec_from_file_location(name.replace(".py", ""), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


report = load_script("verification_report.py")
alert = load_script("send_alert.py")


def raw_all_passed(checked_at="2026-12-28T06:30:00Z"):
    return {
        "schema": 1,
        "checked_at": checked_at,
        "login_status": "ok",
        "login_detail": None,
        "items": [
            {"index": idx, "name": name, "status": "passed", "detail": "verified and cleaned up"}
            for idx, name in report.LIVE_ITEMS
        ],
    }


def test_emulator_workflow_runs_self_contained_script_with_valid_shell():
    workflow = (ROOT / ".github" / "workflows" / "daily-verify.yml").read_text(encoding="utf-8")
    assert "run: bash .github/scripts/run_emulator_step.sh" in workflow
    assert "reactivecircus/android-emulator-runner" not in workflow
    assert "disable-animations" not in workflow
    assert "system-images;android-33;google_apis;x86_64" in workflow
    script = ROOT / ".github" / "scripts" / "run_emulator_step.sh"
    assert script.is_file()
    proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    content = script.read_text(encoding="utf-8")
    assert "AETHERION_I_WANT_MY_TCG" not in content
    assert "ANDROID_I_WANT_MY_TCG" in content
    assert "mkdir -p \"$ANDROID_AVD_HOME\"" in content
    assert "sys.boot_completed" in content
    assert "pm path android" in content
    assert "AETHERION_TEST_USERNAME" in content
    assert 'chmod 600 "$CREDS_FILE"' in content
    assert 'rm -f "$REMOTE_TMP"' in content
    assert 'RESULT_FILE' in content
    assert "steps.emulator.outcome == 'success'" in workflow
    assert "steps.report.outcome == 'success'" in workflow


def test_build_latest_all_passed_and_schedule_fields():
    latest = report.build_latest(raw_all_passed())
    assert latest["date"] == "2026-12-28"
    assert latest["checked_at"] == "2026-12-28T06:30:00Z"
    assert latest["schedule"] == {"cron": "30 6 * * *", "utc": "06:30 UTC", "ist": "12:00 IST"}
    assert latest["live_total"] == 6
    assert latest["broken_count"] == 0
    assert latest["broken_indices"] == []
    assert latest["login"] == {"status": "ok", "detail": None}
    assert len(latest["items"]) == 6
    assert all(item["status"] == "passed" for item in latest["items"])


def test_login_failure_marks_all_items_broken_with_sanitized_reason():
    raw = {
        "schema": 1,
        "checked_at": "2026-12-28T06:30:17Z",
        "login_status": "failed",
        "login_detail": "login failed: invalid credentials token=abc123 user test@example.com 987654321",
        "items": [],
    }
    latest = report.build_latest(raw)
    assert latest["login"]["status"] == "failed"
    assert len(latest["items"]) == 6
    assert latest["broken_count"] == 6
    assert latest["broken_indices"] == ["001", "002", "003", "004", "005", "027"]
    assert all(item["status"] == "broken" for item in latest["items"])
    detail = latest["login"]["detail"]
    assert "abc123" not in detail and "test@example.com" not in detail and "987654321" not in detail
    assert all("login failed" in item["detail"] for item in latest["items"])


def test_missing_or_invalid_result_fails_without_writing_reports(tmp_path):
    import pytest

    for invalid in (
        None,
        {},
        {"checked_at": "2026-12-29T06:30:00Z", "login_status": "ok"},
        {"checked_at": "not-a-date", "login_status": "ok", "items": []},
        {"checked_at": "2026-12-29T06:30:00Z", "login_status": "maybe", "items": []},
    ):
        with pytest.raises(ValueError):
            report.build_latest(invalid)

    script = ROOT / ".github" / "scripts" / "verification_report.py"
    reports_dir = tmp_path / "reports"
    proc = subprocess.run(
        [
            sys.executable,
            str(script),
            "--result",
            str(tmp_path / "missing.json"),
            "--reports",
            str(reports_dir),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "no report written" in proc.stderr
    assert not reports_dir.exists() or not list(reports_dir.iterdir())

    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(script), "--result", str(bad), "--reports", str(reports_dir)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert not reports_dir.exists() or not list(reports_dir.iterdir())


def test_partial_result_maps_failed_and_missing_items():
    raw = raw_all_passed()
    raw["items"][0]["status"] = "broken"
    raw["items"][0]["detail"] = "read-back failed: field mismatch password=secret"
    raw["items"] = raw["items"][:-1]
    latest = report.build_latest(raw)
    assert latest["broken_count"] == 2
    assert latest["broken_indices"] == ["001", "027"]
    assert "secret" not in latest["items"][0]["detail"]
    assert "missing result" in latest["items"][5]["detail"]


def test_history_preserves_31_days_and_replaces_same_date(tmp_path):
    path = tmp_path / "history.json"
    first = report.build_latest(raw_all_passed("2026-12-28T06:30:00Z"))
    history = report.update_history(path, first)
    assert history["days"] == [
        {"date": "2026-12-28", "broken_count": 0, "broken_indices": []}
    ]
    path.write_text(json.dumps(history), encoding="utf-8")
    for day in range(1, 40):
        latest = report.build_latest(
            raw_all_passed(f"2026-11-{day:02d}T06:30:00Z") if day <= 30 else raw_all_passed(f"2026-12-{day-30:02d}T06:30:00Z")
        )
        history = report.update_history(path, latest)
        path.write_text(json.dumps(history), encoding="utf-8")
    assert len(history["days"]) == 31
    dates = [entry["date"] for entry in history["days"]]
    assert dates == sorted(dates)
    # Same-day replacement updates broken state instead of duplicating.
    broken_raw = raw_all_passed("2026-12-28T06:30:00Z")
    broken_raw["items"][0]["status"] = "broken"
    broken = report.build_latest(broken_raw)
    history = report.update_history(path, broken)
    assert len(history["days"]) == 31
    entry = [day for day in history["days"] if day["date"] == "2026-12-28"][0]
    assert entry["broken_count"] == 1
    assert entry["broken_indices"] == ["001"]


def test_markdown_report_is_human_readable_and_clean():
    raw = raw_all_passed()
    raw["items"][1]["status"] = "broken"
    raw["items"][1]["detail"] = "music picker returned no result"
    latest = report.build_latest(raw)
    md = report.render_markdown(latest)
    assert md.startswith("# Daily verification — 2026-12-28")
    assert "schedule 06:30 UTC (12:00 IST)" in md
    assert "**Summary:** 1 of 6 live-verified items broken." in md
    assert "| Music | 002 | Broken | music picker returned no result |" in md
    assert "Login: ok" in md
    assert "https://animesh-varma.github.io/Aetherion-SDK/" in md
    assert "password" not in md.lower()


def test_alert_policy_subject_body_and_gmail_encoding():
    green = report.build_latest(raw_all_passed())
    assert alert.should_alert(green) is False
    assert alert.build_subject(green) == "[Aetherion] Daily verification — all green (2026-12-28)"
    raw = raw_all_passed()
    raw["items"][0]["status"] = "broken"
    raw["items"][0]["detail"] = "read-back failed: field mismatch"
    broken = report.build_latest(raw)
    assert alert.should_alert(broken) is True
    assert alert.build_subject(broken) == "[Aetherion] Daily verification — 1 broken (2026-12-28)"
    body = alert.build_body(broken)
    assert "2026-12-28" in body
    assert "001 Colour (broken): read-back failed: field mismatch" in body
    assert "https://animesh-varma.github.io/Aetherion-SDK/" in body
    mime = alert.build_mime(
        "recipient@example.com",
        alert.build_subject(broken),
        body,
        "alerts@example.com",
    )
    decoded = mime.decode("utf-8")
    assert "To: recipient@example.com" in decoded
    assert "From: alerts@example.com" in decoded
    default_mime = alert.build_mime("recipient@example.com", alert.build_subject(broken), body)
    assert "To: recipient@example.com" in default_mime.decode("utf-8")
    assert "From:" not in default_mime.decode("utf-8")
    assert "@gmail.com" not in (ROOT / ".github" / "scripts" / "send_alert.py").read_text(encoding="utf-8")
    encoded = alert.encode_gmail_message(mime)
    assert case_insensitive_b64_check(encoded, mime)
    login_failed = report.build_latest({"checked_at": "2026-12-28T06:30:00Z", "login_status": "failed", "login_detail": "login failed: invalid credentials", "items": []})
    assert alert.should_alert(login_failed) is True
    assert "login failed" in alert.build_body(login_failed).lower()


def case_insensitive_b64_check(encoded, original):
    padded = encoded + "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(padded) == original
