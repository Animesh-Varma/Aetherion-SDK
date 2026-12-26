import json
import sys
from pathlib import Path

from aetherion.plugin_tools import compile_plugins, main

PLUGINS_DIR = Path(__file__).resolve().parents[1] / "examples" / "plugins"


def test_compile_plugins_writes_manifest_and_pyc(tmp_path):
    out = tmp_path / "compiled"
    manifest = compile_plugins(PLUGINS_DIR, out)
    entries = {entry["id"]: entry for entry in manifest["plugins"]}
    assert "profile_viewer" in entries
    assert "set_note" in entries
    assert entries["profile_viewer"]["version"] == "1.0.0"
    assert entries["set_note"]["version"] == "1.0.0"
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
