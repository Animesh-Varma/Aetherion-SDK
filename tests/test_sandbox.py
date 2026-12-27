import ast
import json
from pathlib import Path

import pytest

from aetherion import sandbox
from aetherion import plugin_tools

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "plugins"


def valid_plugin(extra_imports="", body="return {'ok': True}"):
    return f'''
{extra_imports}
PLUGIN_ID = "sandbox_test"
PLUGIN_TITLE = "Sandbox Test"
PLUGIN_DESCRIPTION = "Sandbox validation fixture"
PLUGIN_VERSION = "0.0.1"
PLUGIN_AUTHOR = "Animesh Varma"
PLUGIN_PERMISSIONS = {{
    "actions": ["notes.create"],
    "network_domains": [],
    "storage": False,
    "secrets": [],
    "background_work": False,
}}
def build_ui():
    return {{"plugin_title": "Sandbox Test", "plugin_description": "", "settings": {{}}}}
def run(sdk, options, log=None):
    {body}
'''


@pytest.mark.parametrize(
    "snippet",
    [
        "import os",
        "import sys",
        "import subprocess",
        "import socket",
        "import ssl",
        "import http",
        "import urllib.request",
        "import pathlib",
        "import io",
        "import shutil",
        "import tempfile",
        "import ctypes",
        "import importlib",
        "import builtins",
        "import pickle",
        "import marshal",
        "from os import path",
        "from subprocess import run",
    ],
)
def test_malicious_imports_and_attributes_rejected(snippet):
    source = valid_plugin(snippet)
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.validate_source(source, "bad.py")


@pytest.mark.parametrize(
    "statement",
    [
        "open('/etc/passwd')",
        "eval('1+1')",
        "exec('x=1')",
        "compile('1', 'x', 'eval')",
        "input('x')",
        "__import__('os')",
        "globals()",
        "locals()",
        "vars()",
        "getattr(object(), '__class__')",
        "setattr(object(), 'x', 1)",
        "delattr(object(), 'x')",
        "breakpoint()",
        "memoryview(b'x')",
        "x = (1).__class__",
        "x = \"x\".__class__",
        "x = sdk._sdk",
        "x = sdk.transport._bridge",
        "x = '{0.__class__}'.format(1)",
        "x = '{0.__class__}'.format_map({})",
    ],
)
def test_malicious_calls_private_attributes_and_dunders_rejected(statement):
    source = valid_plugin(body=statement + "\n    return {'ok': True}")
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.validate_source(source, "bad.py")


def test_class_definition_and_relative_import_rejected():
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.validate_source(valid_plugin(body="class X:\n        pass\n    return {}"), "bad.py")
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.validate_source("from . import sibling\n", "bad.py")


def test_all_examples_pass_sandbox_validation_and_tools_check():
    for path in sorted(EXAMPLES.glob("*.py")):
        sandbox.validate_file(str(path))
    entries = plugin_tools.check_plugins(EXAMPLES)
    assert {entry["id"] for entry in entries} == {
        "profile_viewer", "set_note", "euterpe", "notes_test"
    }


def test_sandbox_loads_and_executes_safe_plugin_with_allowed_imports():
    source = valid_plugin(
        extra_imports=(
            "import json\n"
            "import re\n"
            "from datetime import datetime, timezone\n"
            "from email.utils import parsedate_to_datetime\n"
            "from typing import Any, Dict, Optional\n"
            "from aetherion.ui import StringField, UIBuilder\n"
        ),
        body=(
            "text = json.dumps({'ok': True})\n"
            "    match = re.match(r'ok', 'ok')\n"
            "    field = StringField('Note', multiline=True).to_dict()\n"
            "    return {'ok': bool(text and match and field['multiline'])}"
        ),
    )
    tree = sandbox.validate_source(source, "safe.py")
    assert isinstance(tree, ast.Module)
    namespace = {
        "__name__": "sandbox_safe",
        "__builtins__": sandbox.build_restricted_builtins(),
    }
    exec(compile(tree, "safe.py", "exec"), namespace)
    assert namespace["run"](None, {}) == {"ok": True}
    assert namespace["build_ui"]()["plugin_title"] == "Sandbox Test"


def test_runtime_import_hook_and_builtins_are_restricted(tmp_path):
    proxy = sandbox.restricted_import("json")
    assert proxy.loads(proxy.dumps({"a": 1})) == {"a": 1}
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.restricted_import("os")
    with pytest.raises(sandbox.SandboxViolation):
        getattr(proxy, "__builtins__")
    with pytest.raises(sandbox.SandboxViolation):
        getattr(sandbox.restricted_import("xml.etree.ElementTree"), "parse")
    with pytest.raises(sandbox.SandboxViolation):
        getattr(sandbox.restricted_import("string"), "Formatter")
    with pytest.raises(sandbox.SandboxViolation):
        getattr(sandbox.restricted_import("urllib.parse"), "os")
    email_utils = sandbox.restricted_import(
        "email.utils", fromlist=["parsedate_to_datetime"]
    )
    assert callable(email_utils.parsedate_to_datetime)
    with pytest.raises(sandbox.SandboxViolation):
        getattr(email_utils, "make_msgid")

    safe_builtins = sandbox.build_restricted_builtins()
    for forbidden in ("open", "eval", "exec", "compile", "input", "getattr", "globals", "locals", "vars"):
        assert forbidden not in safe_builtins
    assert callable(safe_builtins["__import__"])

    path = tmp_path / "safe_plugin.py"
    path.write_text(valid_plugin(extra_imports="import json\n", body="return {'ok': json.loads('1') == 1}"), encoding="utf-8")
    module = sandbox.load_plugin_module("custom.safe_plugin", str(path))
    assert module.run(None, {}) == {"ok": True}

    bad = tmp_path / "bad_plugin.py"
    bad.write_text(valid_plugin(extra_imports="import os\n"), encoding="utf-8")
    with pytest.raises(sandbox.SandboxViolation):
        sandbox.load_plugin_module("custom.bad_plugin", str(bad))
    with pytest.raises(ValueError, match="sandbox"):
        plugin_tools.check_plugin_file(bad)


def test_sandbox_errors_never_expose_directory_paths(tmp_path):
    secret_dir = tmp_path / "private_checkout_dir"
    secret_dir.mkdir()
    bad = secret_dir / "bad_plugin.py"
    bad.write_text(valid_plugin(extra_imports="import os\n"), encoding="utf-8")
    with pytest.raises(sandbox.SandboxViolation) as excinfo:
        sandbox.validate_file(str(bad))
    message = str(excinfo.value)
    assert "private_checkout_dir" not in message
    assert str(tmp_path) not in message
    assert "import not allowed in plugin sandbox: os" in message
    with pytest.raises(ValueError) as tool_exc:
        plugin_tools.check_plugin_file(bad)
    tool_message = str(tool_exc.value)
    assert "private_checkout_dir" not in tool_message
    assert str(tmp_path) not in tool_message
