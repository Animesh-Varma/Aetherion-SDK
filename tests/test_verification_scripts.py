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


def test_realme_workflow_dispatches_and_gates_reports_on_success():
    workflow = (ROOT / ".github" / "workflows" / "daily-verify.yml").read_text(encoding="utf-8")
    assert "python3 .github/scripts/realme_dispatch.py --output verification-result.json" in workflow
    assert "AETHERION_REALME_REQ_TOPIC" in workflow
    assert "AETHERION_REALME_RESP_TOPIC" in workflow
    assert "steps.dispatch.outcome == 'success'" in workflow
    assert "steps.report.outcome == 'success'" in workflow
    assert "reactivecircus" not in workflow
    assert "android-emulator" not in workflow
    assert "continue-on-error" not in workflow
    assert "if: always()" not in workflow
    assert not (ROOT / ".github" / "scripts" / "run_emulator_step.sh").exists()
    script = ROOT / ".github" / "scripts" / "realme_dispatch.py"
    assert script.is_file()
    proc = subprocess.run([sys.executable, "-m", "py_compile", str(script)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_build_latest_all_passed_and_schedule_fields():
    latest = report.build_latest(raw_all_passed())
    assert latest["date"] == "2026-12-28"
    assert latest["checked_at"] == "2026-12-28T06:30:00Z"
    assert latest["schedule"] == {"cron": "30 6 * * *", "utc": "06:30 UTC", "ist": "12:00 IST"}
    assert latest["schema"] == 2
    assert latest["check_status"] == "ok"
    assert latest["check_detail"] is None
    assert latest["live_total"] == 6
    assert latest["broken_count"] == 0
    assert latest["broken_indices"] == []
    assert latest["login"] == {"status": "ok", "detail": None}
    assert len(latest["items"]) == 6
    assert all(item["status"] == "passed" for item in latest["items"])


def test_login_failure_marks_check_error_and_never_breaks_items():
    raw = {
        "schema": 1,
        "checked_at": "2026-12-28T06:30:17Z",
        "login_status": "failed",
        "login_detail": "login failed: invalid credentials token=abc123 user test@example.com 987654321",
        "items": [],
    }
    latest = report.build_latest(raw)
    assert latest["check_status"] == "error"
    assert latest["login"]["status"] == "failed"
    assert len(latest["items"]) == 6
    assert latest["broken_count"] == 0
    assert latest["broken_indices"] == []
    assert all(item["status"] == "not_checked" for item in latest["items"])
    assert not any(item["status"] == "broken" for item in latest["items"])
    detail = latest["login"]["detail"]
    assert latest["check_detail"] == detail
    assert "abc123" not in detail and "test@example.com" not in detail and "987654321" not in detail
    assert all(item["detail"] == detail for item in latest["items"])


def test_challenge_html_login_failure_is_check_error_not_item_breakage():
    raw = {
        "checked_at": "2026-12-28T06:30:17Z",
        "login_status": "failed",
        "login_detail": "login failed (HTTP 200)",
        "items": [{"index": "001", "status": "broken", "detail": "login failed"}],
    }
    latest = report.build_latest(raw)
    assert latest["check_status"] == "error"
    assert latest["check_detail"] == "login failed (HTTP 200)"
    assert latest["broken_count"] == 0
    assert latest["broken_indices"] == []
    assert all(item["status"] == "not_checked" for item in latest["items"])
    md = report.render_markdown(latest)
    assert "Check failed" in md and "Not checked" in md
    assert "6 of 6 live-verified items broken" not in md


def test_device_network_check_error_keeps_login_ok_and_not_checked():
    raw = {
        "schema": 1,
        "checked_at": "2026-12-28T10:50:00Z",
        "login_status": "ok",
        "login_detail": None,
        "check_status": "error",
        "check_detail": "device network unavailable during verification",
        "items": [{"index": "001", "name": "Colour", "status": "broken", "detail": "create failed: network_error"}],
    }
    latest = report.build_latest(raw)
    assert latest["check_status"] == "error"
    assert latest["check_detail"] == "device network unavailable during verification"
    assert latest["login"]["status"] == "ok"
    assert latest["broken_count"] == 0
    assert latest["broken_indices"] == []
    assert all(item["status"] == "not_checked" for item in latest["items"])
    assert alert.should_alert(latest) is True
    assert "login ok" not in alert.build_body(latest).lower()
    body = alert.build_body(latest)
    assert "Sign-in/check failed: device network unavailable during verification" in body
    assert "no item breakage is implied" in body
    assert "Broken items:" not in body


def test_missing_or_invalid_result_fails_without_writing_reports(tmp_path):
    import pytest

    for invalid in (
        None,
        {},
        {"checked_at": "2026-12-29T06:30:00Z", "login_status": "ok"},
        {"checked_at": "not-a-date", "login_status": "ok", "items": []},
        {"checked_at": "2026-12-29T06:30:00Z", "login_status": "maybe", "items": []},
        {"checked_at": "2026-12-29T06:30:00Z", "login_status": "ok", "check_status": "weird", "items": []},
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
    assert latest["check_status"] == "ok"
    assert latest["check_detail"] is None
    assert latest["broken_count"] == 2
    assert latest["broken_indices"] == ["001", "027"]
    assert "secret" not in latest["items"][0]["detail"]
    assert "missing result" in latest["items"][5]["detail"]


def test_history_preserves_31_days_and_replaces_same_date(tmp_path):
    path = tmp_path / "history.json"
    first = report.build_latest(raw_all_passed("2026-12-28T06:30:00Z"))
    history = report.update_history(path, first)
    assert history["days"] == [
        {
            "date": "2026-12-28",
            "check_status": "ok",
            "broken_count": 0,
            "broken_indices": [],
            "detail": None,
        }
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


def test_check_error_history_entry_has_no_false_red_count(tmp_path):
    path = tmp_path / "history.json"
    good = report.build_latest(raw_all_passed("2026-12-27T06:30:00Z"))
    path.write_text(json.dumps(report.update_history(path, good)), encoding="utf-8")
    failed = report.build_latest(
        {
            "checked_at": "2026-12-28T06:30:00Z",
            "login_status": "failed",
            "login_detail": "login failed (HTTP 200)",
            "items": [],
        }
    )
    history = report.update_history(path, failed)
    assert len(history["days"]) == 2
    error_day = [day for day in history["days"] if day["date"] == "2026-12-28"][0]
    assert error_day["check_status"] == "error"
    assert error_day["broken_count"] == 0
    assert error_day["broken_indices"] == []
    assert "login failed" in error_day["detail"]
    ok_day = [day for day in history["days"] if day["date"] == "2026-12-27"][0]
    assert ok_day["check_status"] == "ok"
    assert ok_day["broken_count"] == 0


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
    login_failed = report.build_latest(
        {
            "checked_at": "2026-12-28T06:30:00Z",
            "login_status": "failed",
            "login_detail": "login failed (HTTP 200)",
            "items": [],
        }
    )
    assert alert.should_alert(login_failed) is True
    assert alert.build_subject(login_failed) == (
        "[Aetherion] Daily check failed — sign-in failed (2026-12-28)"
    )
    login_body = alert.build_body(login_failed)
    assert "Sign-in/check failed: login failed (HTTP 200)" in login_body
    assert "were not checked; no item breakage is implied" in login_body
    assert "6 items broken" not in login_body
    assert "Broken items:" not in login_body
    assert "https://animesh-varma.github.io/Aetherion-SDK/" in login_body


def case_insensitive_b64_check(encoded, original):
    padded = encoded + "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(padded) == original


def load_dispatch():
    return load_script("realme_dispatch.py")


def test_realme_dispatch_success_and_gzip_result():
    dispatch = load_dispatch()
    published = []
    response_result = raw_all_passed("2026-12-28T06:30:00Z")
    calls = {"polls": 0}

    def publish(base, topic, payload):
        published.append((topic, payload))

    def poll(base, topic, since):
        calls["polls"] += 1
        payload = published[-1][1]
        message = {
            "request_id": payload["request_id"],
            "attempt": payload["attempt"],
            "device": "realme7",
            "completed_at": "2026-12-28T06:30:05Z",
            "result": response_result,
        }
        return [{"event": "message", "id": "abc123", "message": json.dumps(message)}]

    out = dispatch.dispatch(
        "req-topic",
        "resp-topic",
        publish_fn=publish,
        poll_fn=poll,
        now_fn=lambda: 1000.0,
        sleep_fn=lambda _: None,
        attempt_timeout=10,
        poll_interval=0,
    )
    assert out is not None and out["attempt"] == 1 and out["device"] == "realme7"
    assert out["result"]["login_status"] == "ok"
    assert len(published) == 1 and published[0][1]["attempt"] == 1

    # gzip-encoded results are decoded
    payload = published[-1][1]
    import base64, gzip
    gz = base64.b64encode(gzip.compress(json.dumps(response_result).encode())).decode()
    compressed_event = {
        "event": "message",
        "id": "def456",
        "message": json.dumps(
            {
                "request_id": payload["request_id"],
                "attempt": 1,
                "device": "realme7",
                "completed_at": "2026-12-28T06:30:05Z",
                "result_gzip_b64": gz,
            }
        ),
    }
    parsed = dispatch.parse_response(compressed_event, payload["request_id"], 1)
    assert parsed is not None and parsed["result"]["items"][0]["status"] == "passed"


def test_realme_dispatch_retries_three_times_and_alerts_when_unreachable():
    dispatch = load_dispatch()
    published = []
    unreachable = []

    def publish(base, topic, payload):
        published.append(payload)

    def poll(base, topic, since):
        return []

    clock = [1000.0]

    def now():
        return clock[0]

    def sleep(seconds):
        clock[0] += seconds

    out = dispatch.dispatch(
        "req-topic",
        "resp-topic",
        publish_fn=publish,
        poll_fn=poll,
        now_fn=now,
        sleep_fn=sleep,
        attempt_timeout=0.5,
        poll_interval=0.25,
        on_unreachable=lambda attempts, timeout: unreachable.append((attempts, timeout)),
    )
    assert out is None
    assert [p["attempt"] for p in published] == [1, 2, 3]
    assert len({p["request_id"] for p in published}) == 3
    assert unreachable == [(3, 0.5)]
    assert alert.build_unreachable_subject("2026-12-28") == (
        "[Aetherion] Daily check failed — Realme 7 unreachable (2026-12-28)"
    )
    body = alert.build_unreachable_body("2026-12-28", 3, 10)
    assert "Attempts: 3" in body and "not updated" in body
    assert "https://animesh-varma.github.io/Aetherion-SDK/" in body


def test_realme_dispatch_error_response_becomes_check_error_result():
    dispatch = load_dispatch()
    published = []
    result = dispatch.dispatch(
        "req-topic",
        "resp-topic",
        publish_fn=lambda base, topic, payload: published.append(payload),
        poll_fn=lambda base, topic, since: [
            {
                "event": "message",
                "id": "err1",
                "message": json.dumps(
                    {
                        "request_id": published[-1]["request_id"],
                        "attempt": 1,
                        "device": "realme7",
                        "completed_at": "2026-12-28T06:31:00Z",
                        "result": {"check_status": "error", "detail": "checker timed out"},
                    }
                ),
            }
        ],
        now_fn=lambda: 1000.0,
        sleep_fn=lambda _: None,
        attempt_timeout=5,
    )
    assert result is not None
    raw = result["result"]
    assert raw["login_status"] == "failed"
    assert "device check failed: checker timed out" in raw["login_detail"]
    latest = report.build_latest(raw)
    assert latest["check_status"] == "error"
    assert latest["check_detail"] == "device check failed: checker timed out"
    assert latest["broken_count"] == 0
    assert all(item["status"] == "not_checked" for item in latest["items"])


def test_helper_check_error_result_preserved_through_dispatch_and_report():
    dispatch = load_dispatch()
    published = []
    helper_result = {
        "schema": 1,
        "checked_at": "2026-12-28T10:50:00Z",
        "login_status": "ok",
        "check_status": "error",
        "check_detail": "device network unavailable during verification",
        "items": [
            {
                "index": idx,
                "name": name,
                "status": "not_checked",
                "detail": "device network unavailable during verification",
            }
            for idx, name in report.LIVE_ITEMS
        ],
    }
    result = dispatch.dispatch(
        "req-topic",
        "resp-topic",
        publish_fn=lambda base, topic, payload: published.append(payload),
        poll_fn=lambda base, topic, since: [
            {
                "event": "message",
                "id": "err2",
                "message": json.dumps(
                    {
                        "request_id": published[-1]["request_id"],
                        "attempt": 1,
                        "device": "realme7",
                        "completed_at": "2026-12-28T10:50:00Z",
                        "result": helper_result,
                    }
                ),
            }
        ],
        now_fn=lambda: 1000.0,
        sleep_fn=lambda _: None,
        attempt_timeout=5,
    )
    assert result is not None
    assert result["result"]["check_status"] == "error"
    latest = report.build_latest(result["result"])
    assert latest["check_status"] == "error"
    assert latest["check_detail"] == "device network unavailable during verification"
    assert latest["broken_count"] == 0
    assert latest["broken_indices"] == []
    assert all(item["status"] == "not_checked" for item in latest["items"])
    assert alert.should_alert(latest) is True
    assert "no item breakage is implied" in alert.build_body(latest)


def test_realme_dispatch_ignores_mismatched_or_invalid_responses():
    dispatch = load_dispatch()
    assert dispatch.parse_response({"event": "open"}, "id", 1) is None
    assert dispatch.parse_response({"event": "message", "message": "not-json"}, "id", 1) is None
    base = {
        "request_id": "other",
        "attempt": 1,
        "device": "realme7",
        "completed_at": "2026-12-28T06:30:00Z",
        "result": {"checked_at": "x", "login_status": "ok", "items": []},
    }
    assert dispatch.parse_response({"event": "message", "message": json.dumps(base)}, "id", 1) is None
    base["request_id"] = "id"
    base["device"] = "emulator"
    assert dispatch.parse_response({"event": "message", "message": json.dumps(base)}, "id", 1) is None
    base["device"] = "realme7"
    base["result"] = {"unexpected": True}
    assert dispatch.parse_response({"event": "message", "message": json.dumps(base)}, "id", 1) is None
