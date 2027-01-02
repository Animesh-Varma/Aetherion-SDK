import json
import sys
from pathlib import Path

import pytest

from aetherion.plugin_tools import (
    _validate_permissions,
    check_plugin_file,
    check_plugins,
    compile_plugins,
    literal_permissions_from_source,
    main,
    normalize_action_scopes,
    normalize_network_domains,
)

PLUGINS_DIR = Path(__file__).resolve().parents[1] / "examples" / "plugins"


def test_compile_plugins_writes_manifest_and_pyc(tmp_path):
    out = tmp_path / "compiled"
    manifest = compile_plugins(PLUGINS_DIR, out)
    entries = {entry["id"]: entry for entry in manifest["plugins"]}
    assert "profile_viewer" in entries
    assert "set_note" in entries
    assert entries["profile_viewer"]["version"] == "0.0.1"
    assert entries["set_note"]["version"] == "0.0.1"
    assert entries["set_note"]["author"] == "Animesh Varma"
    assert entries["set_note"]["confirm_run"] is True
    assert "euterpe" in entries
    assert entries["euterpe"]["title"] == "Euterpe"
    assert entries["euterpe"]["author"] == "Animesh Varma"
    assert (out / "profile_viewer.pyc").is_file()
    assert (out / "set_note.pyc").is_file()
    written = json.loads((out / "manifest.json").read_text())
    assert written["format"] == 1
    assert len(written["plugins"]) == len(manifest["plugins"])


def test_plugin_tool_cli_compile(tmp_path):
    out = tmp_path / "cli_out"
    assert main(["compile", str(PLUGINS_DIR), str(out)]) == 0
    assert (out / "manifest.json").is_file()


def test_check_plugins_validates_all_examples():
    entries = check_plugins(PLUGINS_DIR)
    by_id = {entry["id"]: entry for entry in entries}
    assert set(by_id) == {"profile_viewer", "set_note", "euterpe", "notes_test"}
    assert by_id["euterpe"]["version"] == "0.0.1"
    assert by_id["euterpe"]["permissions"]["background_work"] is True
    assert by_id["euterpe"]["permissions"]["actions"] == [
        "media.read", "notes.create", "notes.read",
    ]
    assert "idle_gif" in by_id["euterpe"]["settings"]
    assert "gif" in by_id["set_note"]["settings"]
    for entry in entries:
        assert entry["settings"]
        assert set(entry["permissions"]) == {
            "actions", "network_domains", "storage", "secrets", "background_work",
        }


def test_plugin_tool_cli_check(capsys):
    assert main(["check", str(PLUGINS_DIR)]) == 0
    captured = capsys.readouterr()
    assert "checked 4 plugins" in captured.out


def test_network_domains_are_validated_normalized_and_deduplicated():
    assert normalize_network_domains(
        ["lfm.xiffy.nl", "WS.Audioscrobbler.com", "api.last.fm", "api.last.fm"]
    ) == ["lfm.xiffy.nl", "ws.audioscrobbler.com", "api.last.fm"]

    invalid = [
        "",
        " ",
        " example.com",
        "example.com ",
        "exa mple.com",
        "https://example.com",
        "https://example.com/path",
        "example.com/path",
        "example.com:443",
        "user@example.com",
        "user:pass@example.com",
        "*.example.com",
        "*",
        ".example.com",
        "example.com.",
        "example..com",
        "-example.com",
        "example-.com",
        "exa_mple.com",
        "localhost",
        "127.0.0.1",
    ]
    for domain in invalid:
        with pytest.raises(ValueError) as excinfo:
            normalize_network_domains([domain], field="PLUGIN_PERMISSIONS.network_domains")
        message = str(excinfo.value)
        assert "PLUGIN_PERMISSIONS.network_domains" in message
        assert "hostname" in message or "IP" in message or "empty" in message


def test_action_scopes_are_validated_normalized_and_deduplicated():
    assert normalize_action_scopes(
        ["PROFILE.READ", "profile.read", "notes.create", "media.read"]
    ) == ["profile.read", "notes.create", "media.read"]
    for bad in ("", " notes.read", "notes.read ", "notes.unknown", "notes.create delete"):
        with pytest.raises(ValueError) as excinfo:
            normalize_action_scopes([bad], field="PLUGIN_PERMISSIONS.actions")
        assert "PLUGIN_PERMISSIONS.actions" in str(excinfo.value)


def test_validate_permissions_rejects_malformed_domains_and_scopes(tmp_path):
    valid = {
        "actions": ["PROFILE.READ", "profile.read"],
        "network_domains": ["lfm.xiffy.nl", "WS.Audioscrobbler.com"],
        "storage": False,
        "secrets": [],
        "background_work": False,
    }
    normalized = _validate_permissions(tmp_path / "ok.py", valid)
    assert normalized["actions"] == ["profile.read"]
    assert normalized["network_domains"] == ["lfm.xiffy.nl", "ws.audioscrobbler.com"]

    for bad in (
        {"network_domains": ["*.example.com"]},
        {"network_domains": ["https://example.com"]},
        {"network_domains": ["example.com:443"]},
        {"network_domains": ["example.com/path"]},
        {"network_domains": ["user@example.com"]},
        {"network_domains": ["example.com."]},
        {"network_domains": [".example.com"]},
        {"network_domains": [""]},
        {"network_domains": ["exa mple.com"]},
        {"actions": ["notes.unknown"]},
    ):
        raw = dict(valid)
        raw.update(bad)
        with pytest.raises(ValueError) as excinfo:
            _validate_permissions(tmp_path / "bad.py", raw)
        assert "PLUGIN_PERMISSIONS" in str(excinfo.value)


def test_check_plugin_file_rejects_invalid_network_domain_with_clear_error(tmp_path):
    plugin = tmp_path / "wildcard.py"
    plugin.write_text(
        'PLUGIN_ID = "wildcard"\n'
        'PLUGIN_TITLE = "Wildcard"\n'
        'PLUGIN_DESCRIPTION = "Bad domain"\n'
        'PLUGIN_VERSION = "1.0.0"\n'
        'PLUGIN_AUTHOR = "Test"\n'
        'PLUGIN_PERMISSIONS = {"actions": [], "network_domains": ["*.example.com"], '
        '"storage": False, "secrets": [], "background_work": False}\n'
        'def build_ui():\n    return {"settings": {}}\n'
        'def run(sdk, options, log=None):\n    return {"ok": True}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError) as excinfo:
        check_plugin_file(plugin)
    message = str(excinfo.value)
    assert "PLUGIN_PERMISSIONS.network_domains" in message
    assert "wildcard" in message


def test_check_rejects_non_literal_or_missing_permissions(tmp_path):
    missing = tmp_path / "missing.py"
    missing.write_text(
        'PLUGIN_ID = "missing"\n'
        'PLUGIN_TITLE = "Missing"\n'
        'PLUGIN_DESCRIPTION = "No permissions"\n'
        'PLUGIN_VERSION = "1.0.0"\n'
        'PLUGIN_AUTHOR = "Test"\n'
        'def build_ui():\n    return {"settings": {}}\n'
        'def run(sdk, options, log=None):\n    return {"ok": True}\n',
        encoding="utf-8",
    )
    try:
        literal_permissions_from_source(missing)
        raise AssertionError("expected ValueError for missing PLUGIN_PERMISSIONS")
    except ValueError as exc:
        assert "PLUGIN_PERMISSIONS" in str(exc)

    dynamic = tmp_path / "dynamic.py"
    dynamic.write_text(
        'PLUGIN_ID = "dynamic"\n'
        'PLUGIN_TITLE = "Dynamic"\n'
        'PLUGIN_DESCRIPTION = "Dynamic permissions"\n'
        'PLUGIN_VERSION = "1.0.0"\n'
        'PLUGIN_AUTHOR = "Test"\n'
        'PLUGIN_PERMISSIONS = dict(actions=[], storage=False)\n'
        'def build_ui():\n    return {"settings": {}}\n'
        'def run(sdk, options, log=None):\n    return {"ok": True}\n',
        encoding="utf-8",
    )
    try:
        literal_permissions_from_source(dynamic)
        raise AssertionError("expected ValueError for non-literal PLUGIN_PERMISSIONS")
    except ValueError as exc:
        assert "static literal" in str(exc)

    bad_ui = tmp_path / "bad_ui.py"
    bad_ui.write_text(
        'PLUGIN_ID = "bad_ui"\n'
        'PLUGIN_TITLE = "Bad UI"\n'
        'PLUGIN_DESCRIPTION = "Bad UI schema"\n'
        'PLUGIN_VERSION = "1.0.0"\n'
        'PLUGIN_AUTHOR = "Test"\n'
        'PLUGIN_PERMISSIONS = {"actions": [], "network_domains": [], "storage": False, '
        '"secrets": [], "background_work": False}\n'
        'def build_ui():\n    return {"settings": {"x": "not-a-dict"}}\n'
        'def run(sdk, options, log=None):\n    return {"ok": True}\n',
        encoding="utf-8",
    )
    try:
        check_plugin_file(bad_ui)
        raise AssertionError("expected ValueError for invalid build_ui schema")
    except ValueError as exc:
        assert "field dicts" in str(exc)
