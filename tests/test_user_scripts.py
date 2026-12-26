import importlib.util
import json
from pathlib import Path

import pytest

from aetherion import AetherionSDK as ATSDK
from aetherion.core.transport import BaseTransport

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "examples" / "scripts"


def load_script(name):
    spec = importlib.util.spec_from_file_location(
        "aetherion_example_" + name, SCRIPTS_DIR / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


profile_viewer = load_script("profile_viewer")
set_note = load_script("set_note")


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


def test_profile_viewer_schema_declares_username_only():
    schema = profile_viewer.build_ui().to_schema()
    assert schema["plugin_title"] == "View profile"
    assert set(schema["settings"]) == {"username"}
    username = schema["settings"]["username"]
    assert username["type"] == "string"
    assert username["default"] == ""
    assert username["persistent"] is False
    json.dumps(schema)


def test_set_note_schema_uses_native_music_picker_and_friendly_choices():
    schema = set_note.build_ui().to_schema()
    assert schema["plugin_title"] == "Set note"
    settings = schema["settings"]
    assert set(settings) == {"text", "music", "visibility"}
    assert settings["text"]["type"] == "string"
    assert settings["text"]["persistent"] is False
    assert settings["music"]["type"] == "music_picker"
    assert settings["music"]["persistent"] is False
    assert settings["visibility"]["type"] == "dropdown"
    assert settings["visibility"]["options"] == ["Friends", "Close friends"]
    assert settings["visibility"]["default"] == "Friends"
    assert settings["visibility"]["persistent"] is True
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
    result = profile_viewer.run(
        sdk, {"username": "  @synthetic_user "}, log=logs.append
    )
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
        {"text": "Synthetic note", "visibility": "Friends", "music": None},
        log=logs.append,
    )
    assert result["ok"] is True
    assert result["action"] == "notes.create"
    assert result["has_music"] is False
    request = actions(transport, "notes.create")[0]
    assert request["action_type"] == "WRITE"
    payload = request["payload"]
    assert payload["text"] == "Synthetic note"
    assert payload["color"] == "default"
    assert payload["music"] is None
    assert payload["visibility"] == "FRIENDS"
    assert logs
    assert all("Synthetic note" not in line for line in logs)


def test_set_note_music_payload_is_clean_and_maps_close_friends():
    music_field_value = {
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
    sdk, transport = make_sdk()
    result = set_note.run(
        sdk,
        {
            "text": "Synthetic caption",
            "music": music_field_value,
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
    assert "text" in empty["error"].lower() or "song" in empty["error"].lower()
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


def test_set_note_reports_host_failure():
    sdk, transport = make_sdk(
        status="FAILED", error_message="Instagram rate-limited the Notes request."
    )
    result = set_note.run(sdk, {"text": "Synthetic", "visibility": "Friends"})
    assert result["ok"] is False
    assert result["action"] == "notes.create"
    assert result["error"] == "Instagram rate-limited the Notes request."
    assert len(actions(transport, "notes.create")) == 1
