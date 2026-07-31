import pytest
from aetherion.ui.builder import UIBuilder
from aetherion.ui.fields import BoolField, IntField, DropdownField, OAuthField
from aetherion import AetherionSDK as ATSDK


def test_ui_schema_generation():
    """Test that the UI builder outputs the correct JSON schema for Kotlin."""

    ui = UIBuilder(
        title="Auto DM",
        description="Replies to messages.",
        settings={
            "is_enabled": BoolField(label="Enable Bot", default=True),
            "delay": IntField(label="Delay (ms)", default=1000, min_val=0, max_val=5000),
            "theme": DropdownField(label="Theme", options=["Dark", "Light"]),
            "auth": OAuthField(label="Login", provider="spotify", icon="ic_spotify_logo")
        }
    )

    schema = ui.to_schema()

    assert schema["plugin_title"] == "Auto DM"

    # Check Bool
    assert schema["settings"]["is_enabled"]["type"] == "bool"
    assert schema["settings"]["is_enabled"]["default"] is True

    # Check Int
    assert schema["settings"]["delay"]["max"] == 5000

    # Check Dropdown
    assert schema["settings"]["theme"]["options"] == ["Dark", "Light"]
    assert schema["settings"]["theme"]["default"] == "Dark"  # default fell back to index 0

    # Check OAuth
    assert schema["settings"]["auth"]["type"] == "oauth"
    assert schema["settings"]["auth"]["icon"] == "ic_spotify_logo"
    assert "default" not in schema["settings"]["auth"]


def test_register_ui(capsys):
    """Validates that the SDK properly registers and processes the UI Schema."""
    sdk = ATSDK(mock_mode=True)

    ui = UIBuilder(
        title="Test UI",
        description="Test Desc",
        settings={
            "enable": BoolField(label="Enable", default=True)
        }
    )

    sdk.register_ui(ui)

    # Capture terminal output
    captured = capsys.readouterr().out
    assert "[Aetherion Mock UI]" in captured
    assert "Test UI" in captured
    assert "enable [BOOL]" in captured