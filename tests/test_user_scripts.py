import importlib.util
import json
from pathlib import Path

import pytest

from aetherion import AetherionSDK as ATSDK
from aetherion.core.transport import BaseTransport

PLUGINS_DIR = Path(__file__).resolve().parents[1] / "examples" / "plugins"


def load_plugin(name):
    spec = importlib.util.spec_from_file_location(
        "aetherion_example_" + name, PLUGINS_DIR / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


profile_viewer = load_plugin("profile_viewer")
set_note = load_plugin("set_note")


class RecordingTransport(BaseTransport):
    def __init__(self, status="SUCCESS", error_message=None, data=None):
        self.requests = []
        self.status = status
        self.error_message = error_message
        self.data = data if data is not None else {}

    def send(self, request):
        self.requests.append(request)
        return {
            "request_id": request.get("request_id"),
            "status": self.status,
            "data": self.data,
            "error_message": self.error_message,
        }


def make_sdk(**transport_kwargs):
    transport = RecordingTransport(**transport_kwargs)
    return ATSDK(transport=transport), transport


def actions(transport, name=None):
    if name is None:
        return transport.requests
    return [request for request in transport.requests if request["action"] == name]


MUSIC_FIELD = {
    "title": "Synthetic Track",
    "display_artist": "Synthetic Artist",
    "cover_artwork_uri": "https://example.invalid/art.jpg",
    "start_time": 1200,
    "duration": 30000,
    "audio_asset_id": "dummy-asset-id",
    "audio_cluster_id": "dummy-cluster-id",
    "audio_apply_source": 15,
    "browse_session_id": "dummy-browse-session-id",
    "alacorn_session_id": "dummy-alacorn-session-id",
    "selected_lyrics": "dummy lyric line",
}
LOCATION_FIELD = {
    "location_id": "dummy-place-id",
    "location_id_type": "META_PLACE_ID",
    "latitude": 12.345,
    "longitude": -67.89,
    "name": "Synthetic Place",
    "subtitle": "Synthetic City",
}
GIF_FIELD = {
    "gif_media_id": "dummy-gif-media-id",
    "is_sticker": True,
    "title": "Synthetic GIF",
    "preview_url": "https://example.invalid/gif.gif",
}


def test_plugin_metadata_is_declared_in_python():
    assert profile_viewer.PLUGIN_ID == "profile_viewer"
    assert profile_viewer.PLUGIN_TITLE == "Profile Viewer"
    assert profile_viewer.PLUGIN_VERSION == "0.0.1"
    assert set_note.PLUGIN_ID == "set_note"
    assert set_note.PLUGIN_TITLE == "Set Note"
    assert set_note.PLUGIN_VERSION == "0.0.1"
    assert set_note.PLUGIN_AUTHOR == "Animesh Varma"
    assert set_note.PLUGIN_CONFIRM_RUN is True
    assert profile_viewer.PLUGIN_AUTHOR == "Animesh Varma"
    assert profile_viewer.PLUGIN_PERMISSIONS == {
        "actions": ["profile.read"],
        "network_domains": [],
        "storage": False,
        "secrets": [],
        "background_work": False,
    }
    assert set_note.PLUGIN_PERMISSIONS == {
        "actions": ["notes.create"],
        "network_domains": [],
        "storage": True,
        "secrets": [],
        "background_work": False,
    }


def test_profile_viewer_schema_declares_username_only():
    schema = profile_viewer.build_ui().to_schema()
    assert schema["plugin_title"] == "Profile Viewer"
    assert set(schema["settings"]) == {"username"}
    username = schema["settings"]["username"]
    assert username["type"] == "string"
    assert username["default"] == ""
    assert username["persistent"] is False
    json.dumps(schema)


def test_set_note_schema_exposes_full_composer_options():
    schema = set_note.build_ui().to_schema()
    assert schema["plugin_title"] == "Set Note"
    settings = schema["settings"]
    assert set(settings) == {
        "text", "music", "location", "gif", "style", "visibility", "comments_enabled"
    }
    assert settings["text"]["type"] == "string"
    assert settings["music"]["type"] == "music_picker"
    assert settings["music"]["persistent"] is False
    assert settings["location"]["type"] == "location_picker"
    assert settings["gif"]["type"] == "gif_picker"
    assert settings["style"]["type"] == "style_picker"
    style_ids = [item["id"] for item in settings["style"]["styles"]]
    assert style_ids == [
        "default", "mint", "sky", "blush", "disco",
        "white", "black", "gray", "red", "orange", "yellow", "green", "teal", "blue", "purple", "pink",
    ]
    assert settings["style"]["default"] == "default"
    assert settings["style"]["persistent"] is False
    assert settings["visibility"]["type"] == "dropdown"
    assert settings["visibility"]["options"] == ["Friends", "Close friends"]
    assert settings["visibility"]["default"] == "Friends"
    assert settings["visibility"]["persistent"] is True
    assert settings["comments_enabled"]["type"] == "bool"
    assert settings["comments_enabled"]["default"] is True
    json.dumps(schema)


def test_profile_viewer_calls_read_action_and_returns_profile():
    profile = {
        "username": "synthetic_user",
        "full_name": "Synthetic User",
        "biography": "Synthetic bio",
        "posts": [],
    }
    sdk, transport = make_sdk(data={"profile": profile})
    logs = []
    result = profile_viewer.run(sdk, {"username": "  @synthetic_user "}, log=logs.append)
    assert result["ok"] is True
    assert result["view"] == "profile"
    assert result["profile"] == profile
    request = actions(transport, "profile.get")[0]
    assert request["action_type"] == "READ"
    assert request["payload"] == {"username": "synthetic_user"}
    assert logs
    assert all("synthetic_user" not in line for line in logs)


@pytest.mark.parametrize(
    "username",
    ["", "   ", "@", "bad name", "a" * 31, ".start", "end.", "two..dots"],
)
def test_profile_viewer_rejects_invalid_username_without_request(username):
    sdk, transport = make_sdk(data={"profile": {"username": "synthetic"}})
    result = profile_viewer.run(sdk, {"username": username})
    assert result["ok"] is False
    assert "username" in result["error"].lower()
    assert actions(transport, "profile.get") == []


def test_profile_viewer_reports_host_failure_without_profile():
    sdk, transport = make_sdk(
        status="FAILED", error_message="Profile not found.", data=None
    )
    result = profile_viewer.run(sdk, {"username": "synthetic_user"})
    assert result["ok"] is False
    assert result["error"] == "Profile not found."
    assert len(actions(transport, "profile.get")) == 1


def test_set_note_text_uses_friends_visibility_and_default_style():
    sdk, transport = make_sdk()
    logs = []
    result = set_note.run(
        sdk,
        {"text": "Synthetic note", "visibility": "Friends", "style": "default"},
        log=logs.append,
    )
    assert result["ok"] is True
    assert result["action"] == "notes.create"
    assert result["has_music"] is False
    assert result["has_location"] is False
    assert result["has_gif"] is False
    assert result["has_style"] is False
    request = actions(transport, "notes.create")[0]
    assert request["action_type"] == "WRITE"
    payload = request["payload"]
    assert payload["text"] == "Synthetic note"
    assert payload["color"] == "default"
    assert payload["music"] is None
    assert payload["location"] is None
    assert payload["gif"] is None
    assert payload["visibility"] == "FRIENDS"
    assert payload["comments_enabled"] is True
    assert logs
    assert all("Synthetic note" not in line for line in logs)


def test_set_note_music_payload_is_clean_and_maps_close_friends():
    sdk, transport = make_sdk()
    result = set_note.run(
        sdk,
        {
            "text": "Synthetic caption",
            "music": MUSIC_FIELD,
            "visibility": "Close friends",
        },
    )
    assert result["ok"] is True
    assert result["has_music"] is True
    assert result["color"] == "music"
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["color"] == 1
    assert payload["visibility"] == "CLOSE_FRIENDS"
    assert payload["music"] == {
        "audio_asset_id": "dummy-asset-id",
        "audio_cluster_id": "dummy-cluster-id",
        "browse_session_id": "dummy-browse-session-id",
        "alacorn_session_id": "dummy-alacorn-session-id",
        "start_time": 1200,
        "duration": 30000,
        "audio_apply_source": 15,
        "selected_lyrics": "dummy lyric line",
    }
    assert "title" not in payload["music"]


def test_set_note_location_payload():
    sdk, transport = make_sdk()
    result = set_note.run(
        sdk,
        {"text": "", "location": LOCATION_FIELD, "visibility": "Friends"},
    )
    assert result["ok"] is True
    assert result["has_location"] is True
    assert result["color"] == "location"
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["color"] == 5
    assert payload["location"] == {
        "location_id": "dummy-place-id",
        "location_id_type": "META_PLACE_ID",
        "latitude": 12.345,
        "longitude": -67.89,
    }
    assert "name" not in payload["location"]


def test_set_note_gif_payload():
    sdk, transport = make_sdk()
    result = set_note.run(
        sdk,
        {"text": "", "gif": GIF_FIELD, "visibility": "Friends"},
    )
    assert result["ok"] is True
    assert result["has_gif"] is True
    assert result["color"] == "gif"
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["color"] == 11
    assert payload["gif"] == {"gif_media_id": "dummy-gif-media-id", "is_sticker": True}


def test_set_note_style_text_and_gif_combo():
    sdk, transport = make_sdk()
    text_result = set_note.run(
        sdk,
        {"text": "Colored note", "style": "mint", "visibility": "Friends"},
    )
    assert text_result["ok"] is True
    assert text_result["has_style"] is True
    text_payload = actions(transport, "notes.create")[0]["payload"]
    assert text_payload["color"] == {
        "text_color_hex": "#132020",
        "secondary_text_color_hex": "#132020",
        "background_color_hex": "#81fa8d",
        "activation_type": "eoy_2026_battery",
    }

    gif_sdk, gif_transport = make_sdk()
    gif_result = set_note.run(
        gif_sdk,
        {"text": "Caption", "gif": GIF_FIELD, "style": "disco", "visibility": "Friends"},
    )
    assert gif_result["ok"] is True
    gif_payload = actions(gif_transport, "notes.create")[0]["payload"]
    assert gif_payload["color"] == {
        "text_color_hex": "#132020",
        "secondary_text_color_hex": "#132020",
        "background_color_hex": "#ff3fd5",
        "activation_type": "eoy_2026_disco_ball",
    }
    assert gif_payload["gif"] == {
        "gif_media_id": "dummy-gif-media-id",
        "is_sticker": True,
    }


def test_set_note_music_only_and_validation_errors():
    music = {
        "start_time": 0,
        "duration": 30000,
        "audio_asset_id": "asset",
        "audio_cluster_id": "cluster",
        "audio_apply_source": 15,
        "browse_session_id": "browse",
        "alacorn_session_id": "alacorn",
    }
    sdk, transport = make_sdk()
    result = set_note.run(sdk, {"text": "", "music": music, "visibility": "Friends"})
    assert result["ok"] is True
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["text"] == ""
    assert payload["music"]["start_time"] == 0

    empty_sdk, empty_transport = make_sdk()
    empty = set_note.run(empty_sdk, {"text": "  ", "music": None})
    assert empty["ok"] is False
    assert "note" in empty["error"].lower() or "add music" in empty["error"].lower()
    assert actions(empty_transport, "notes.create") == []

    bad_music_sdk, bad_music_transport = make_sdk()
    bad_music = set_note.run(
        bad_music_sdk, {"text": "Hello", "music": {"audio_asset_id": "x"}}
    )
    assert bad_music["ok"] is False
    assert actions(bad_music_transport, "notes.create") == []

    bad_visibility_sdk, bad_visibility_transport = make_sdk()
    bad_visibility = set_note.run(
        bad_visibility_sdk, {"text": "Hello", "visibility": "Followers"}
    )
    assert bad_visibility["ok"] is False
    assert "visibility" in bad_visibility["error"].lower() or "share with" in bad_visibility["error"].lower()
    assert actions(bad_visibility_transport, "notes.create") == []


def test_set_note_rejects_conflicting_attachments_and_style_combo():
    sdk, transport = make_sdk()
    conflict = set_note.run(
        sdk,
        {
            "text": "Hello",
            "music": MUSIC_FIELD,
            "location": LOCATION_FIELD,
            "visibility": "Friends",
        },
    )
    assert conflict["ok"] is False
    assert "one of music" in conflict["error"].lower()
    assert actions(transport, "notes.create") == []

    style_music_sdk, style_music_transport = make_sdk()
    style_music = set_note.run(
        style_music_sdk,
        {"text": "Hello", "music": MUSIC_FIELD, "style": "mint", "visibility": "Friends"},
    )
    assert style_music["ok"] is True
    style_payload = actions(style_music_transport, "notes.create")[0]["payload"]
    assert style_payload["color"]["activation_type"] == "eoy_2026_battery"
    assert style_payload["music"]["audio_asset_id"] == MUSIC_FIELD["audio_asset_id"]

    color_music_sdk, color_music_transport = make_sdk()
    color_music = set_note.run(
        color_music_sdk,
        {"text": "Hello", "music": MUSIC_FIELD, "style": "blue", "visibility": "Friends"},
    )
    assert color_music["ok"] is True
    color_payload = actions(color_music_transport, "notes.create")[0]["payload"]
    assert color_payload["color"] == {
        "text_color_hex": "#FFFFFF",
        "secondary_text_color_hex": "#FFFFFF",
        "background_color_hex": "#0A84FF",
        "activation_type": "user_led_customization",
    }
    assert color_payload["music"]["audio_asset_id"] == MUSIC_FIELD["audio_asset_id"]

    bad_location_sdk, bad_location_transport = make_sdk()
    bad_location = set_note.run(
        bad_location_sdk,
        {"text": "Hello", "location": {"location_id": "place-only", "latitude": 1.0}},
    )
    assert bad_location["ok"] is False
    assert actions(bad_location_transport, "notes.create") == []

    bad_gif_sdk, bad_gif_transport = make_sdk()
    bad_gif = set_note.run(bad_gif_sdk, {"text": "Hello", "gif": {"is_sticker": True}})
    assert bad_gif["ok"] is False
    assert actions(bad_gif_transport, "notes.create") == []


def test_set_note_reports_host_failure():
    sdk, transport = make_sdk(
        status="FAILED", error_message="Instagram rate-limited the Notes request."
    )
    result = set_note.run(sdk, {"text": "Synthetic", "visibility": "Friends"})
    assert result["ok"] is False
    assert result["action"] == "notes.create"
    assert result["error"] == "Instagram rate-limited the Notes request."
    assert len(actions(transport, "notes.create")) == 1


def test_set_note_schema_multiline_and_newline_preservation():
    from pathlib import Path
    import importlib.util
    from aetherion import AetherionSDK as ATSDK

    path = Path(__file__).resolve().parents[1] / "examples" / "plugins" / "set_note.py"
    spec = importlib.util.spec_from_file_location("aetherion_example_set_note", path)
    set_note = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(set_note)
    schema = set_note.build_ui().to_schema()
    assert schema["settings"]["text"]["multiline"] is True

    class Transport:
        def __init__(self):
            self.requests = []

        def send(self, request):
            self.requests.append(request)
            return {"request_id": request.get("request_id"), "status": "SUCCESS", "data": {}, "error_message": None}

    transport = Transport()
    result = set_note.run(
        ATSDK(transport=transport),
        {
            "text": "  First line\nSecond line  ",
            "visibility": "Friends",
            "comments_enabled": True,
        },
    )
    assert result["ok"] is True
    creates = [request for request in transport.requests if request["action"] == "notes.create"]
    assert creates[0]["payload"]["text"] == "First line\nSecond line"
