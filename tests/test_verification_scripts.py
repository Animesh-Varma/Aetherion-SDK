import base64
import gzip
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_script(name):
    path = ROOT / ".github" / "scripts" / name
    spec = importlib.util.spec_from_file_location(name.replace(".py", ""), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


report = load_script("verification_report.py")
alert = load_script("send_alert.py")
ig_version = load_script("instagram_version.py")


def raw_all_passed(checked_at="2026-12-28T06:30:00Z"):
    return {
        "schema": 1,
        "checked_at": checked_at,
        "login_status": "ok",
        "login_detail": None,
        "instagram_reference_version": "460.0.0.45.74",
        "instagram_reference_version_code": "386614055",
        "items": [
            {"index": idx, "name": name, "status": "passed", "detail": "verified and cleaned up"}
            for idx, name in report.LIVE_ITEMS
        ],
    }


def version_info(
    version="460.0.0.45.74",
    checked_at="2026-12-31T10:00:00Z",
    status="ok",
    source="uptodown",
):
    return {
        "instagram_latest_version": version,
        "instagram_latest_checked_at": checked_at,
        "instagram_latest_status": status,
        "instagram_latest_source": source,
    }


def error_result(detail="device check failed: checker instrumentation timed out"):
    return {
        "schema": 1,
        "checked_at": "2026-12-28T19:00:00Z",
        "login_status": "unknown",
        "check_status": "error",
        "check_detail": detail,
        "items": [],
    }


def login_failure_result(detail="login failed: invalid credentials"):
    return {
        "schema": 1,
        "checked_at": "2026-12-28T19:00:00Z",
        "login_status": "failed",
        "login_detail": detail,
        "items": [],
    }


def test_realme_workflow_dispatches_and_gates_reports_on_success():
    workflow = (ROOT / ".github" / "workflows" / "daily-verify.yml").read_text(encoding="utf-8")
    assert "python3 .github/scripts/realme_dispatch.py --output verification-result.json" in workflow
    assert "python3 .github/scripts/instagram_version.py --reports reports --output instagram-version.json" in workflow
    assert "--version-result instagram-version.json" in workflow
    assert "AETHERION_REALME_REQ_TOPIC" in workflow
    assert "AETHERION_REALME_RESP_TOPIC" in workflow
    assert "steps.dispatch.outcome == 'success'" in workflow
    assert "steps.report.outcome == 'success'" in workflow
    assert "reactivecircus" not in workflow
    assert "android-emulator" not in workflow
    assert "continue-on-error" not in workflow
    assert "if: always()" not in workflow
    assert "GMAIL_REFRESH_TOKEN" in workflow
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
    assert latest["instagram_reference_version"] == "460.0.0.45.74"
    assert latest["instagram_reference_version_code"] == "386614055"
    assert latest["instagram_latest_version"] is None
    assert latest["instagram_latest_checked_at"] is None
    assert latest["instagram_latest_status"] == "unavailable"
    assert latest["instagram_latest_source"] is None
    assert len(latest["items"]) == 6
    assert all(item["status"] == "passed" for item in latest["items"])


def test_build_latest_preserves_valid_instagram_version_info():
    latest = report.build_latest(raw_all_passed(), version_info=version_info())
    assert latest["instagram_reference_version"] == "460.0.0.45.74"
    assert latest["instagram_reference_version_code"] == "386614055"
    assert latest["instagram_latest_version"] == "460.0.0.45.74"
    assert latest["instagram_latest_checked_at"] == "2026-12-31T10:00:00Z"
    assert latest["instagram_latest_status"] == "ok"
    assert latest["instagram_latest_source"] == "uptodown"
    md = report.render_markdown(latest)
    assert "Instagram reference: 460.0.0.45.74 (code 386614055)" in md
    assert "Latest stable verified: 460.0.0.45.74 (checked 2026-12-31, source uptodown)" in md


def test_version_metadata_is_validated_and_never_invented():
    raw = raw_all_passed()
    raw["instagram_reference_version"] = "460.0.0.45.74 malicious"
    raw["instagram_reference_version_code"] = "386614055; script"
    bad_latest = version_info(
        version="461.0.0.0.115",
        checked_at="not-a-time",
        status="ok",
        source="bad source!",
    )
    latest = report.build_latest(raw, version_info=bad_latest)
    assert latest["instagram_reference_version"] is None
    assert latest["instagram_reference_version_code"] is None
    assert latest["instagram_latest_version"] is None
    assert latest["instagram_latest_checked_at"] is None
    assert latest["instagram_latest_status"] == "unavailable"
    assert latest["instagram_latest_source"] is None
    md = report.render_markdown(latest)
    assert "Latest stable verified: unknown (source unavailable)" in md


def test_markdown_marks_reference_update_planned_and_fallback_status():
    latest = report.build_latest(
        raw_all_passed(),
        version_info=version_info(
            version="461.0.0.45.74",
            checked_at="2026-12-30T09:00:00Z",
            status="unavailable",
            source="apkmirror",
        ),
    )
    md = report.render_markdown(latest)
    assert "Instagram reference: 460.0.0.45.74" in md
    assert "Latest stable verified: 461.0.0.45.74" in md
    assert "checked 2026-12-30" in md
    assert "latest check unavailable" in md
    assert "reference update planned" in md


def test_instagram_version_extracts_stable_only_and_avoids_alpha():
    page = "Instagram 461.0.0.0.115 alpha; Instagram 460.0.0.45.74; older 460.0.0.39.74; 461.0.0.0.82 beta"
    assert ig_version.extract_latest_stable(page) == "460.0.0.45.74"
    assert ig_version.extract_latest_stable("only alpha 461.0.0.0.115 here") is None
    assert ig_version.is_stable_version("460.0.0.45.74")
    assert not ig_version.is_stable_version("461.0.0.0.115")
    assert ig_version.normalize_version("460.0.0.45.74") == "460.0.0.45.74"
    assert ig_version.normalize_version("461.0.0.0.115") is None
    assert ig_version.normalize_version("460.0.0.45.74;x") is None


def test_instagram_version_retries_and_falls_back_in_order():
    calls = []
    sleeps = []

    def fetch(url, timeout):
        calls.append((url, timeout))
        if "primary.example" in url:
            raise TimeoutError("down")
        if "alpha.example" in url:
            return "461.0.0.0.115 alpha"
        return "Version 460.0.0.45.74 stable"

    version, source = ig_version.fetch_latest(
        timeout=5,
        retries=2,
        fetch_fn=fetch,
        sleep_fn=sleeps.append,
        sources=(
            ("primary", "https://primary.example/page"),
            ("alpha", "https://alpha.example/page"),
            ("fallback", "https://fallback.example/page"),
        ),
    )
    assert (version, source) == ("460.0.0.45.74", "fallback")
    assert [url for url, _ in calls] == [
        "https://primary.example/page",
        "https://primary.example/page",
        "https://alpha.example/page",
        "https://alpha.example/page",
        "https://fallback.example/page",
    ]
    assert sleeps == [0.75, 0.75]


def test_instagram_version_decodes_gzip_and_logs_source_failures():
    compressed = gzip.compress(b"<html>460.0.0.45.74</html>")
    assert "460.0.0.45.74" in ig_version.decode_body(compressed, "gzip")
    assert ig_version.decode_body(b"plain", "") == "plain"
    logs = []

    def failing_fetch(url, timeout):
        raise OSError("blocked")

    version, source = ig_version.fetch_latest(
        timeout=1,
        retries=1,
        fetch_fn=failing_fetch,
        sleep_fn=lambda _: None,
        sources=(("first", "https://first.example"),),
        log_fn=logs.append,
    )
    assert (version, source) == (None, None)
    assert logs == ["first: OSError: blocked"]


def test_instagram_version_failure_preserves_last_known_without_inventing():
    def failing_fetch(url, timeout):
        raise OSError("network down")

    now = __import__("datetime").datetime(2026, 12, 31, 12, 0, tzinfo=__import__("datetime").timezone.utc)
    result = ig_version.resolve_version(
        {
            "instagram_latest_version": "460.0.0.45.74",
            "instagram_latest_checked_at": "2026-12-30T10:00:00Z",
            "instagram_latest_source": "uptodown",
        },
        now=now,
        timeout=1,
        retries=1,
        fetch_fn=failing_fetch,
        sleep_fn=lambda _: None,
        sources=(("one", "https://one.example"), ("two", "https://two.example")),
    )
    assert result == {
        "instagram_latest_version": "460.0.0.45.74",
        "instagram_latest_checked_at": "2026-12-30T10:00:00Z",
        "instagram_latest_status": "unavailable",
        "instagram_latest_source": "uptodown",
    }
    empty = ig_version.resolve_version(
        {"instagram_latest_version": None, "instagram_latest_checked_at": None, "instagram_latest_source": None},
        now=now,
        timeout=1,
        retries=1,
        fetch_fn=failing_fetch,
        sleep_fn=lambda _: None,
        sources=(("one", "https://one.example"),),
    )
    assert empty == {
        "instagram_latest_version": None,
        "instagram_latest_checked_at": None,
        "instagram_latest_status": "unavailable",
        "instagram_latest_source": None,
    }
    ok = ig_version.resolve_version(
        {},
        now=now,
        timeout=1,
        retries=1,
        fetch_fn=lambda url, timeout: "460.0.0.45.74",
        sleep_fn=lambda _: None,
        sources=(("one", "https://one.example"),),
    )
    assert ok == {
        "instagram_latest_version": "460.0.0.45.74",
        "instagram_latest_checked_at": "2026-12-31T12:00:00Z",
        "instagram_latest_status": "ok",
        "instagram_latest_source": "one",
    }


def test_report_cli_writes_versions_to_latest_history_and_markdown(tmp_path):
    result = tmp_path / "verification-result.json"
    result.write_text(json.dumps(raw_all_passed("2026-12-31T10:20:00Z")), encoding="utf-8")
    version_result = tmp_path / "instagram-version.json"
    version_result.write_text(json.dumps(version_info()), encoding="utf-8")
    reports_dir = tmp_path / "reports"
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / ".github" / "scripts" / "verification_report.py"),
            "--result",
            str(result),
            "--version-result",
            str(version_result),
            "--reports",
            str(reports_dir),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    latest = json.loads((reports_dir / "latest.json").read_text(encoding="utf-8"))
    history = json.loads((reports_dir / "history.json").read_text(encoding="utf-8"))
    assert history["schema"] == 3
    assert history["days"][-1]["instagram_reference_version"] == "460.0.0.45.74"
    assert history["days"][-1]["instagram_latest_version"] == "460.0.0.45.74"
    assert history["days"][-1]["instagram_latest_checked_at"] == "2026-12-31T10:00:00Z"
    assert history["days"][-1]["instagram_latest_status"] == "ok"
    assert history["days"][-1]["instagram_latest_source"] == "uptodown"
    assert latest["instagram_reference_version"] == "460.0.0.45.74"
    assert latest["instagram_reference_version_code"] == "386614055"
    assert latest["instagram_latest_version"] == "460.0.0.45.74"
    assert latest["instagram_latest_checked_at"] == "2026-12-31T10:00:00Z"
    assert latest["instagram_latest_status"] == "ok"
    assert latest["instagram_latest_source"] == "uptodown"
    markdown = (reports_dir / "2026-12-31.md").read_text(encoding="utf-8")
    assert "Instagram reference: 460.0.0.45.74 (code 386614055)" in markdown
    assert "Latest stable verified: 460.0.0.45.74 (checked 2026-12-31, source uptodown)" in markdown


@pytest.mark.parametrize(
    "raw,needle",
    [
        (login_failure_result("login failed: invalid credentials token=abc123 user test@example.com 987654321"), "sign-in"),
        (login_failure_result("login failed (HTTP 200)"), "sign-in"),
        (error_result("device network unavailable during verification"), "check error"),
        ({**raw_all_passed(), "check_status": "error", "check_detail": "helper timeout"}, "check error"),
        ({**raw_all_passed(), "items": raw_all_passed()["items"][:-1]}, "missing item"),
        ({**raw_all_passed(), "items": raw_all_passed()["items"] + [raw_all_passed()["items"][0]]}, "duplicate"),
        ({**raw_all_passed(), "items": [{**raw_all_passed()["items"][0], "status": "not_checked"}] + raw_all_passed()["items"][1:]}, "invalid status"),
    ],
)
def test_non_publishable_results_are_rejected_by_report(raw, needle):
    with pytest.raises(ValueError) as exc:
        report.build_latest(raw)
    assert needle in str(exc.value)
    if "token=abc123" in json.dumps(raw):
        assert "abc123" not in str(exc.value)
        assert "test@example.com" not in str(exc.value)


def test_missing_or_invalid_result_cli_writes_nothing(tmp_path):
    script = ROOT / ".github" / "scripts" / "verification_report.py"
    reports_dir = tmp_path / "reports"
    proc = subprocess.run(
        [sys.executable, str(script), "--result", str(tmp_path / "missing.json"), "--reports", str(reports_dir)],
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


def test_failed_check_cli_preserves_last_good_reports(tmp_path):
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir()
    existing = {
        "latest.json": json.dumps(report.build_latest(raw_all_passed()), indent=2),
        "history.json": json.dumps(
            report.update_history(tmp_path / "history.json", report.build_latest(raw_all_passed())),
            indent=2,
        ),
        "2026-12-28.md": "# Good report\n",
    }
    for name, content in existing.items():
        (reports_dir / name).write_text(content, encoding="utf-8")
    before = {p.name: p.read_bytes() for p in reports_dir.iterdir()}
    for failing in (login_failure_result("login failed (HTTP 200)"), error_result("credit staging failed")):
        result = tmp_path / "verification-result.json"
        result.write_text(json.dumps(failing), encoding="utf-8")
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / ".github" / "scripts" / "verification_report.py"),
                "--result",
                str(result),
                "--reports",
                str(reports_dir),
            ],
            capture_output=True,
            text=True,
        )
        assert proc.returncode != 0
        assert "no report written" in proc.stderr
        assert {p.name: p.read_bytes() for p in reports_dir.iterdir()} == before


def test_real_broken_items_are_published_and_sanitized():
    raw = raw_all_passed()
    raw["items"][0]["status"] = "broken"
    raw["items"][0]["detail"] = "read-back failed: field mismatch password=secret"
    latest = report.build_latest(raw)
    assert latest["check_status"] == "ok"
    assert latest["login"]["status"] == "ok"
    assert latest["broken_count"] == 1
    assert latest["broken_indices"] == ["001"]
    assert "secret" not in latest["items"][0]["detail"]
    md = report.render_markdown(latest)
    assert "1 of 6 live-verified items broken" in md
    assert "| Colour | 001 | Broken |" in md
    assert "password=secret" not in md.lower()
    assert "secret" not in md.lower()


def test_history_preserves_31_days_and_replaces_same_date_without_duplicates(tmp_path):
    path = tmp_path / "history.json"
    first = report.build_latest(raw_all_passed("2026-12-28T06:30:00Z"))
    history = report.update_history(path, first)
    assert history["schema"] == 3
    assert history["days"] == [
        {
            "date": "2026-12-28",
            "check_status": "ok",
            "broken_count": 0,
            "broken_indices": [],
            "detail": None,
            "instagram_reference_version": "460.0.0.45.74",
            "instagram_latest_version": None,
            "instagram_latest_checked_at": None,
            "instagram_latest_status": "unavailable",
            "instagram_latest_source": None,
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
    # Same-day re-run replaces the entry instead of duplicating.
    broken_raw = raw_all_passed("2026-12-28T18:00:00Z")
    broken_raw["items"][0]["status"] = "broken"
    broken = report.build_latest(broken_raw)
    history = report.update_history(path, broken)
    assert len(history["days"]) == 31
    matching = [day for day in history["days"] if day["date"] == "2026-12-28"]
    assert len(matching) == 1
    assert matching[0]["broken_count"] == 1
    assert matching[0]["broken_indices"] == ["001"]
    # A later same-day green re-run cleanly replaces the earlier broken entry.
    green = report.build_latest(raw_all_passed("2026-12-28T19:00:00Z"))
    history = report.update_history(path, green)
    matching = [day for day in history["days"] if day["date"] == "2026-12-28"]
    assert len(matching) == 1 and matching[0]["broken_count"] == 0


def test_history_persists_version_fields_and_handles_legacy_entries(tmp_path):
    path = tmp_path / "history.json"
    legacy = {
        "schema": 2,
        "schedule": {"cron": "30 6 * * *", "utc": "06:30 UTC", "ist": "12:00 IST"},
        "days": [
            {
                "date": "2026-12-30",
                "check_status": "error",
                "broken_count": 0,
                "broken_indices": [],
                "detail": "helper timeout",
            },
            {
                "date": "2026-12-29",
                "check_status": "ok",
                "broken_count": 0,
                "broken_indices": [],
                "detail": None,
                "instagram_reference_version": "bad version",
                "instagram_latest_version": "461.0.0.0.115",
                "instagram_latest_checked_at": "not-a-time",
                "instagram_latest_status": "ok",
                "instagram_latest_source": "bad source!",
            },
        ],
    }
    path.write_text(json.dumps(legacy), encoding="utf-8")
    latest = report.build_latest(
        raw_all_passed("2027-01-01T15:14:44Z"),
        version_info=version_info(
            version="461.0.0.2.166",
            checked_at="2027-01-01T15:14:29Z",
            status="ok",
            source="uptodown",
        ),
    )
    history = report.update_history(path, latest)
    assert history["schema"] == 3
    by_date = {day["date"]: day for day in history["days"]}
    assert by_date["2026-12-30"]["check_status"] == "error"
    assert by_date["2026-12-30"]["detail"] == "helper timeout"
    for field in (
        "instagram_reference_version",
        "instagram_latest_version",
        "instagram_latest_checked_at",
        "instagram_latest_status",
        "instagram_latest_source",
    ):
        assert by_date["2026-12-30"][field] is None
        assert by_date["2026-12-29"][field] is None
    assert by_date["2027-01-01"] == {
        "date": "2027-01-01",
        "check_status": "ok",
        "broken_count": 0,
        "broken_indices": [],
        "detail": None,
        "instagram_reference_version": "460.0.0.45.74",
        "instagram_latest_version": "461.0.0.2.166",
        "instagram_latest_checked_at": "2027-01-01T15:14:29Z",
        "instagram_latest_status": "ok",
        "instagram_latest_source": "uptodown",
    }
    path.write_text(json.dumps(history), encoding="utf-8")
    unavailable = report.build_latest(
        raw_all_passed("2027-01-01T16:00:00Z"),
        version_info=version_info(
            version="461.0.0.2.166",
            checked_at="2027-01-01T15:14:29Z",
            status="unavailable",
            source="uptodown",
        ),
    )
    updated = report.update_history(path, unavailable)
    day = next(entry for entry in updated["days"] if entry["date"] == "2027-01-01")
    assert day["instagram_latest_version"] == "461.0.0.2.166"
    assert day["instagram_latest_status"] == "unavailable"
    assert len([entry for entry in updated["days"] if entry["date"] == "2027-01-01"]) == 1


def test_repo_history_backfill_contains_authoritative_versions():
    history = json.loads((ROOT / "reports" / "history.json").read_text(encoding="utf-8"))
    assert history["schema"] == 3
    by_date = {day["date"]: day for day in history["days"]}
    jan1 = by_date["2027-01-01"]
    assert jan1["instagram_reference_version"] == "460.0.0.45.74"
    assert jan1["instagram_latest_version"] == "461.0.0.2.166"
    assert jan1["instagram_latest_checked_at"] == "2027-01-01T15:14:29Z"
    assert jan1["instagram_latest_status"] == "ok"
    assert jan1["instagram_latest_source"] == "uptodown"
    dec31 = by_date["2026-12-31"]
    assert dec31["instagram_reference_version"] == "460.0.0.45.74"
    assert dec31["instagram_latest_version"] == "460.0.0.45.74"
    assert dec31["instagram_latest_checked_at"] == "2026-12-31T14:48:25Z"
    assert dec31["instagram_latest_status"] == "ok"
    for date in ("2026-12-28", "2026-12-30"):
        older = by_date[date]
        assert older["instagram_reference_version"] is None
        assert older["instagram_latest_version"] is None
        assert older["instagram_latest_checked_at"] is None
        assert older["instagram_latest_status"] is None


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

    subject = alert.build_check_failure_subject("2026-12-28")
    assert subject == "[Aetherion] Daily check failed — reports preserved (2026-12-28)"
    failure_body = alert.build_check_failure_body(
        "2026-12-28", "device check failed: checker instrumentation timed out", 3, "2026-12-28T19:00:00Z"
    )
    assert "did not publish a new report" in failure_body
    assert "checker instrumentation timed out" in failure_body
    assert "Dispatch attempts: 3" in failure_body
    assert "left unchanged" in failure_body
    assert "No item breakage is implied" in failure_body
    assert "https://animesh-varma.github.io/Aetherion-SDK/" in failure_body


def case_insensitive_b64_check(encoded, original):
    padded = encoded + "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(padded) == original


def load_dispatch():
    return load_script("realme_dispatch.py")


def test_realme_dispatch_success_and_gzip_result():
    dispatch = load_dispatch()
    published = []
    response_result = raw_all_passed("2026-12-28T06:30:00Z")

    def publish(base, topic, payload):
        published.append((topic, payload))

    def poll(base, topic, since):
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

    payload = published[-1][1]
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


def test_realme_dispatch_retries_device_error_then_succeeds():
    dispatch = load_dispatch()
    published = []

    def publish(base, topic, payload):
        published.append(payload)

    def poll(base, topic, since):
        payload = published[-1]
        if payload["attempt"] == 1:
            result = error_result("device check failed: credential staging failed")
        else:
            result = raw_all_passed("2026-12-28T19:05:00Z")
        return [
            {
                "event": "message",
                "id": "m" + str(payload["attempt"]),
                "message": json.dumps(
                    {
                        "request_id": payload["request_id"],
                        "attempt": payload["attempt"],
                        "device": "realme7",
                        "completed_at": "2026-12-28T19:05:00Z",
                        "result": result,
                    }
                ),
            }
        ]

    out = dispatch.dispatch(
        "req-topic", "resp-topic", publish_fn=publish, poll_fn=poll,
        now_fn=lambda: 1000.0, sleep_fn=lambda _: None, attempt_timeout=10, poll_interval=0
    )
    assert out is not None and out["attempt"] == 2
    assert [p["attempt"] for p in published] == [1, 2]
    assert len({p["request_id"] for p in published}) == 2
    assert dispatch.classify_result(out["result"]) == dispatch.PUBLISHABLE


def test_realme_dispatch_device_errors_exhaust_and_stay_unpublishable():
    dispatch = load_dispatch()
    published = []
    result = dispatch.dispatch(
        "req-topic",
        "resp-topic",
        publish_fn=lambda base, topic, payload: published.append(payload),
        poll_fn=lambda base, topic, since: [
            {
                "event": "message",
                "id": "err" + str(len(published)),
                "message": json.dumps(
                    {
                        "request_id": published[-1]["request_id"],
                        "attempt": published[-1]["attempt"],
                        "device": "realme7",
                        "completed_at": "2026-12-28T19:00:00Z",
                        "result": error_result("device check failed: checker instrumentation timed out"),
                    }
                ),
            }
        ],
        now_fn=lambda: 1000.0,
        sleep_fn=lambda _: None,
        attempt_timeout=5,
    )
    assert [p["attempt"] for p in published] == [1, 2, 3]
    assert len({p["request_id"] for p in published}) == 3
    assert result is not None
    assert dispatch.classify_result(result["result"]) == dispatch.DEVICE_TRANSIENT
    assert "instrumentation timed out" in dispatch.failure_detail(result["result"])
    with pytest.raises(ValueError):
        report.build_latest(result["result"])
    body = alert.build_check_failure_body(
        "2026-12-28", dispatch.failure_detail(result["result"]), 3, result["result"].get("checked_at", "")
    )
    assert "left unchanged" in body and "instrumentation timed out" in body


def test_helper_device_network_error_is_retried_not_published():
    dispatch = load_dispatch()
    published = []
    helper_result = {
        "schema": 1,
        "checked_at": "2026-12-28T19:00:00Z",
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
                "id": "e" + str(len(published)),
                "message": json.dumps(
                    {
                        "request_id": published[-1]["request_id"],
                        "attempt": published[-1]["attempt"],
                        "device": "realme7",
                        "completed_at": "2026-12-28T19:00:00Z",
                        "result": helper_result,
                    }
                ),
            }
        ],
        now_fn=lambda: 1000.0,
        sleep_fn=lambda _: None,
        attempt_timeout=5,
    )
    assert len(published) == 3
    assert dispatch.classify_result(result["result"]) == dispatch.DEVICE_TRANSIENT
    with pytest.raises(ValueError):
        report.build_latest(result["result"])


def test_realme_dispatch_retries_malformed_items_and_never_publishes():
    dispatch = load_dispatch()
    published = []
    malformed = {
        "schema": 1,
        "checked_at": "2026-12-28T19:15:00Z",
        "login_status": "ok",
        "login_detail": None,
        "items": [],
    }
    result = dispatch.dispatch(
        "req-topic",
        "resp-topic",
        publish_fn=lambda base, topic, payload: published.append(payload),
        poll_fn=lambda base, topic, since: [
            {
                "event": "message",
                "id": "bad" + str(len(published)),
                "message": json.dumps(
                    {
                        "request_id": published[-1]["request_id"],
                        "attempt": published[-1]["attempt"],
                        "device": "realme7",
                        "completed_at": "2026-12-28T19:15:00Z",
                        "result": malformed,
                    }
                ),
            }
        ],
        now_fn=lambda: 1000.0,
        sleep_fn=lambda _: None,
        attempt_timeout=5,
    )
    assert [p["attempt"] for p in published] == [1, 2, 3]
    assert dispatch.classify_result(result["result"]) == dispatch.MALFORMED
    assert "missing item 001" in dispatch.failure_detail(result["result"])
    with pytest.raises(ValueError):
        report.build_latest(result["result"])


def test_realme_dispatch_login_transient_retries_once_then_succeeds():
    dispatch = load_dispatch()
    published = []

    def publish(base, topic, payload):
        published.append(payload)

    def poll(base, topic, since):
        payload = published[-1]
        if payload["attempt"] == 1:
            result = login_failure_result("login failed: network unavailable")
        else:
            result = raw_all_passed("2026-12-28T19:10:00Z")
        return [
            {
                "event": "message",
                "id": "l" + str(payload["attempt"]),
                "message": json.dumps(
                    {
                        "request_id": payload["request_id"],
                        "attempt": payload["attempt"],
                        "device": "realme7",
                        "completed_at": "2026-12-28T19:10:00Z",
                        "result": result,
                    }
                ),
            }
        ]

    out = dispatch.dispatch(
        "req-topic", "resp-topic", publish_fn=publish, poll_fn=poll,
        now_fn=lambda: 1000.0, sleep_fn=lambda _: None, attempt_timeout=10, poll_interval=0
    )
    assert out is not None and out["attempt"] == 2
    assert [p["attempt"] for p in published] == [1, 2]


def test_realme_dispatch_login_transient_budget_and_permanent_login_no_retry():
    dispatch = load_dispatch()

    def run(result):
        published = []

        def poll(base, topic, since):
            return [
                {
                    "event": "message",
                    "id": "l" + str(len(published)),
                    "message": json.dumps(
                        {
                            "request_id": published[-1]["request_id"],
                            "attempt": published[-1]["attempt"],
                            "device": "realme7",
                            "completed_at": "2026-12-28T19:10:00Z",
                            "result": result,
                        }
                    ),
                }
            ]

        out = dispatch.dispatch(
            "req-topic",
            "resp-topic",
            publish_fn=lambda base, topic, payload: published.append(payload),
            poll_fn=poll,
            now_fn=lambda: 1000.0,
            sleep_fn=lambda _: None,
            attempt_timeout=10,
            poll_interval=0,
        )
        return out, published

    transient_out, transient_pubs = run(login_failure_result("login failed (HTTP 503)"))
    assert [p["attempt"] for p in transient_pubs] == [1, 2]
    assert dispatch.classify_result(transient_out["result"]) == dispatch.LOGIN_TRANSIENT

    for permanent in (
        "login failed: invalid credentials",
        "login failed: login challenge required",
        "login failed: login consent required",
        "login failed: rate limited",
        "login failed: 2FA is not supported",
    ):
        out, pubs = run(login_failure_result(permanent))
        assert [p["attempt"] for p in pubs] == [1], permanent
        assert dispatch.classify_result(out["result"]) == dispatch.LOGIN_PERMANENT


def test_realme_dispatch_ignores_mismatched_stale_malformed_and_replayed_responses():
    dispatch = load_dispatch()
    good_result = raw_all_passed("2026-12-28T19:20:00Z")
    published = []
    events = []

    def publish(base, topic, payload):
        published.append(payload)
        req = payload["request_id"]
        good = {
            "request_id": req,
            "attempt": payload["attempt"],
            "device": "realme7",
            "completed_at": "2026-12-28T19:20:00Z",
            "result": good_result,
        }
        bad = dict(good)
        bad["request_id"] = "wrong-id"
        stale = dict(good)
        stale["attempt"] = 9
        wrong_device = dict(good)
        wrong_device["device"] = "emulator"
        events[:] = [
            {"event": "open"},
            {"event": "message", "id": "z1", "message": "not-json"},
            {"event": "message", "id": "z2", "message": json.dumps(bad)},
            {"event": "message", "id": "z3", "message": json.dumps(stale)},
            {"event": "message", "id": "z4", "message": json.dumps(wrong_device)},
            {"event": "message", "id": "z5", "message": json.dumps({**good, "result_gzip_b64": "not-base64"})},
            {"event": "message", "id": "z6", "message": json.dumps(good)},
            # Duplicate/replayed event after good must not create another result.
            {"event": "message", "id": "z7", "message": json.dumps(good)},
        ]

    def poll(base, topic, since):
        return events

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
    assert out is not None and out["attempt"] == 1
    assert dispatch.classify_result(out["result"]) == dispatch.PUBLISHABLE
    assert len(published) == 1


def test_main_failure_sends_alert_and_writes_no_result(tmp_path, monkeypatch):
    dispatch_mod = load_dispatch()
    alert_calls = []
    failure = {
        "request_id": "req-x",
        "attempt": 2,
        "device": "realme7",
        "completed_at": "2026-12-28T19:00:00Z",
        "result": error_result("device check failed: checker instrumentation timed out"),
    }
    monkeypatch.setattr(dispatch_mod, "dispatch", lambda **kwargs: failure)
    monkeypatch.setattr(
        dispatch_mod,
        "send_check_failure_alert",
        lambda detail, **kwargs: alert_calls.append((detail, kwargs)) or True,
    )
    out = tmp_path / "verification-result.json"
    monkeypatch.setattr(
        sys,
        "argv",
        ["realme_dispatch.py", "--req-topic", "req", "--resp-topic", "resp", "--output", str(out)],
    )
    rc = dispatch_mod.main()
    assert rc == 3
    assert not out.exists()
    assert len(alert_calls) == 1
    assert "instrumentation timed out" in alert_calls[0][0]
    assert alert_calls[0][1]["attempts"] == 2


def test_main_publishable_result_writes_output_without_failure_alert(tmp_path, monkeypatch):
    dispatch_mod = load_dispatch()
    alert_calls = []
    success = {
        "request_id": "req-ok",
        "attempt": 1,
        "device": "realme7",
        "completed_at": "2026-12-28T19:00:00Z",
        "result": raw_all_passed("2026-12-28T19:00:00Z"),
    }
    monkeypatch.setattr(dispatch_mod, "dispatch", lambda **kwargs: success)
    monkeypatch.setattr(
        dispatch_mod,
        "send_check_failure_alert",
        lambda *a, **k: alert_calls.append((a, k)) or True,
    )
    out = tmp_path / "verification-result.json"
    monkeypatch.setattr(
        sys,
        "argv",
        ["realme_dispatch.py", "--req-topic", "req", "--resp-topic", "resp", "--output", str(out)],
    )
    assert dispatch_mod.main() == 0
    assert json.loads(out.read_text(encoding="utf-8"))["login_status"] == "ok"
    assert alert_calls == []
