import json
import pytest
from aetherion.ui.builder import UIBuilder
from aetherion.ui.fields import (
    BoolField,
    IntField,
    StringField,
    DropdownField,
    OAuthField,
    MusicPickerField,
    LocationPickerField,
    GifPickerField,
    StylePickerField,
    AppPickerField,
)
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


def test_field_persistent_defaults_false_and_positional_compatibility():
    fields = [
        BoolField("Enable", True, "desc"),
        IntField("Delay", 1000, "desc", 0, 5000),
        StringField("Text", "abc", "desc"),
        DropdownField("Theme", ["Dark", "Light"], "Light", "desc"),
        OAuthField("Login", "provider", "ic_icon", "desc"),
    ]
    for field in fields:
        data = field.to_dict()
        assert data["persistent"] is False
        assert field.persistent is False

    # Positional arguments keep their original meaning.
    assert fields[0].default is True
    assert fields[1].min_val == 0 and fields[1].max_val == 5000
    assert fields[2].default == "abc"
    assert fields[3].options == ["Dark", "Light"] and fields[3].default == "Light"
    assert fields[4].provider == "provider" and fields[4].icon == "ic_icon"


def test_field_persistent_true_roundtrip_in_schema():
    ui = UIBuilder(
        title="Persistent UI",
        description="Persists some fields.",
        settings={
            "enable": BoolField("Enable", True, persistent=True),
            "delay": IntField("Delay", 1000, persistent=True, min_val=10, max_val=5000),
            "label": StringField("Label", "value", persistent=True),
            "theme": DropdownField("Theme", ["Dark", "Light"], persistent=True),
            "auth": OAuthField("Login", "provider", "ic_icon", persistent=True),
            "ephemeral": StringField("Ephemeral", "tmp"),
        },
    )

    schema = ui.to_schema()
    assert schema["plugin_title"] == "Persistent UI"
    assert schema["plugin_description"] == "Persists some fields."
    assert list(schema["settings"].keys()) == [
        "enable", "delay", "label", "theme", "auth", "ephemeral"
    ]
    for key in ("enable", "delay", "label", "theme", "auth"):
        assert schema["settings"][key]["persistent"] is True
    assert schema["settings"]["ephemeral"]["persistent"] is False
    assert schema["settings"]["delay"]["min"] == 10
    assert schema["settings"]["delay"]["max"] == 5000
    assert schema["settings"]["theme"]["options"] == ["Dark", "Light"]
    assert schema["settings"]["auth"]["icon"] == "ic_icon"
    assert "default" not in schema["settings"]["auth"]


def test_music_picker_field_schema_and_defaults():
    ui = UIBuilder(
        title="Note",
        description="Set a note with music.",
        settings={
            "music": MusicPickerField(
                label="Music",
                description="Pick a song.",
            )
        },
    )
    field = ui.to_schema()["settings"]["music"]
    assert field["type"] == "music_picker"
    assert field["label"] == "Music"
    assert field["description"] == "Pick a song."
    assert field["default"] is None
    assert field["persistent"] is False

def test_picker_fields_schema_defaults():
    ui = UIBuilder(
        title="Pickers",
        description="Picker fields.",
        settings={
            "music": MusicPickerField("Music", "Pick a song."),
            "location": LocationPickerField("Location", "Pick a place."),
            "gif": GifPickerField("GIF", "Pick a GIF."),
            "style": StylePickerField(
                "Style",
                [
                    {"id": "default", "label": "Default", "background_hex": "", "text_hex": ""},
                    {"id": "mint", "label": "Mint", "background_hex": "#81fa8d", "text_hex": "#132020"},
                ],
                description="Pick a style.",
            ),
        },
    )
    settings = ui.to_schema()["settings"]
    assert settings["music"]["type"] == "music_picker"
    assert settings["music"]["default"] is None
    assert settings["location"]["type"] == "location_picker"
    assert settings["location"]["persistent"] is False
    assert settings["gif"]["type"] == "gif_picker"
    assert settings["style"]["type"] == "style_picker"
    assert settings["style"]["default"] == "default"
    assert settings["style"]["persistent"] is False
    assert settings["style"]["styles"][1]["background_hex"] == "#81fa8d"
    json.dumps(ui.to_schema())


def test_string_field_multiline_flag_roundtrip():
    plain = StringField("Name", "x")
    multiline = StringField("Note", "", "Supports newlines.", multiline=True)
    assert "multiline" not in plain.to_dict()
    data = multiline.to_dict()
    assert data["multiline"] is True
    assert data["type"] == "string"
    schema = UIBuilder("Plugin", "Desc", {"note": multiline}).to_schema()
    assert schema["settings"]["note"]["multiline"] is True


def test_app_picker_field_schema_defaults_to_empty_list():
    field = AppPickerField(
        "Music apps",
        description="Choose allowed music apps.",
        persistent=True,
    )
    data = field.to_dict()
    assert data["type"] == "app_picker"
    assert data["label"] == "Music apps"
    assert data["description"] == "Choose allowed music apps."
    assert data["default"] == []
    assert data["persistent"] is True
    schema = UIBuilder("Euterpe", "Desc", {"music_apps": field}).to_schema()
    assert schema["settings"]["music_apps"] == data
    json.dumps(schema)
