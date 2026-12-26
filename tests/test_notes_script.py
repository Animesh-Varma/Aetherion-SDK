import importlib.util
import json
from pathlib import Path

import pytest

from aetherion import AetherionSDK as ATSDK
from aetherion.core.transport import BaseTransport

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "examples" / "plugins" / "notes_test.py"


def load_script_module():
    spec = importlib.util.spec_from_file_location("aetherion_example_notes_test", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = load_script_module()


class RecordingTransport(BaseTransport):
    """Captures every action request and returns a synthetic success response."""

    def __init__(self, status="SUCCESS", error_message=None):
        self.requests = []
        self.status = status
        self.error_message = error_message

    def send(self, request):
        self.requests.append(request)
        return {
            "request_id": request.get("request_id"),
            "status": self.status,
            "data": {"mocked": True},
            "error_message": self.error_message,
        }


def make_sdk(**transport_kwargs):
    transport = RecordingTransport(**transport_kwargs)
    return ATSDK(transport=transport), transport


def actions(transport, name=None):
    if name is None:
        return transport.requests
    return [request for request in transport.requests if request["action"] == name]


def run_script(sdk, options, log=None):
    return script.run(sdk, options, log=log)


EXPECTED_FIELDS = {
    "mode",
    "scope",
    "target_user_id",
    "target_username",
    "text",
    "visibility",
    "color",
    "text_color_hex",
    "secondary_text_color_hex",
    "background_color_hex",
    "activation_type",
    "audio_asset_id",
    "audio_cluster_id",
    "start_time",
    "duration",
    "audio_apply_source",
    "browse_session_id",
    "alacorn_session_id",
    "selected_lyrics",
    "gif_media_id",
    "is_sticker",
    "location_id",
    "location_id_type",
    "latitude",
    "longitude",
    "comments_enabled",
    "note_id",
}

PERSISTENT_FIELDS = {
    "mode",
    "scope",
    "visibility",
    "color",
    "text_color_hex",
    "secondary_text_color_hex",
    "background_color_hex",
    "activation_type",
    "comments_enabled",
}


def test_build_ui_schema_contains_all_fields_and_persistent_flags():
    ui = script.build_ui()
    schema = ui.to_schema()
    assert schema["plugin_title"]
    assert schema["plugin_description"]
    settings = schema["settings"]
    assert set(settings.keys()) == EXPECTED_FIELDS
    for key, field in settings.items():
        assert isinstance(field["persistent"], bool), key
        assert field["persistent"] is (key in PERSISTENT_FIELDS), key

    assert settings["mode"]["type"] == "dropdown"
    assert settings["mode"]["options"] == [
        "read_inbox_tray", "read_profile", "create", "delete"
    ]
    assert settings["scope"]["options"] == ["profile", "inbox_tray", "own"]
    assert settings["visibility"]["options"] == ["ALL", "FRIENDS", "CLOSE_FRIENDS"]
    assert "custom" in settings["color"]["options"]
    assert "default" in settings["color"]["options"]
    assert settings["activation_type"]["options"] == [
        "none",
        "eoy_2026_battery",
        "eoy_2026_poop",
        "eoy_2026_zzz",
        "eoy_2026_disco_ball",
    ]
    assert settings["is_sticker"]["type"] == "bool"
    assert settings["comments_enabled"]["type"] == "bool"
    assert settings["comments_enabled"]["default"] is True
    for key in (
        "target_user_id", "target_username", "text", "audio_asset_id",
        "audio_cluster_id", "start_time", "duration", "audio_apply_source",
        "browse_session_id", "alacorn_session_id", "selected_lyrics",
        "gif_media_id", "location_id", "location_id_type", "latitude",
        "longitude", "note_id", "text_color_hex",
        "secondary_text_color_hex", "background_color_hex",
    ):
        assert settings[key]["type"] == "string"


def test_build_ui_schema_is_json_serializable():
    schema = script.build_ui().to_schema()
    json.dumps(schema)


def test_read_inbox_tray_ignores_scope_and_targets():
    sdk, transport = make_sdk()
    logs = []
    result = run_script(
        sdk,
        {
            "mode": "read_inbox_tray",
            "scope": "profile",
            "target_username": "synthetic_user",
            "target_user_id": "10000000001",
        },
        log=logs.append,
    )
    assert result["ok"] is True
    assert result["action"] == "notes.parse"
    assert result["scope"] == "inbox_tray"

    requests = actions(transport, "notes.parse")
    assert len(requests) == 1
    assert requests[0]["action_type"] == "READ"
    assert requests[0]["payload"] == {
        "target_username": None,
        "target_user_id": None,
        "scope": "inbox_tray",
    }
    assert logs


def test_read_profile_with_target_username():
    sdk, transport = make_sdk()
    result = run_script(
        sdk,
        {
            "mode": "read_profile",
            "scope": "profile",
            "target_username": "synthetic_user",
            "target_user_id": "",
        },
    )
    assert result["ok"] is True
    request = actions(transport, "notes.parse")[0]
    assert request["action_type"] == "READ"
    assert request["payload"] == {
        "target_username": "synthetic_user",
        "target_user_id": None,
        "scope": "profile",
    }


def test_read_profile_with_target_user_id():
    sdk, transport = make_sdk()
    result = run_script(
        sdk,
        {
            "mode": "read_profile",
            "scope": "profile",
            "target_username": "",
            "target_user_id": "10000000001",
        },
    )
    assert result["ok"] is True
    request = actions(transport, "notes.parse")[0]
    assert request["payload"] == {
        "target_username": None,
        "target_user_id": "10000000001",
        "scope": "profile",
    }


def test_read_profile_own_ignores_targets():
    sdk, transport = make_sdk()
    result = run_script(
        sdk,
        {
            "mode": "read_profile",
            "scope": "OWN",
            "target_username": "synthetic_user",
            "target_user_id": "10000000001",
        },
    )
    assert result["ok"] is True
    request = actions(transport, "notes.parse")[0]
    assert request["payload"] == {
        "target_username": None,
        "target_user_id": None,
        "scope": "own",
    }


def test_read_rejects_unknown_scope_without_sending_request():
    sdk, transport = make_sdk()
    logs = []
    result = run_script(sdk, {"mode": "read_profile", "scope": "bogus"}, log=logs.append)
    assert result["ok"] is False
    assert "scope" in result["error"]
    assert actions(transport, "notes.parse") == []
    assert any("scope" in line for line in logs)


def test_create_text_defaults():
    sdk, transport = make_sdk()
    logs = []
    result = run_script(
        sdk,
        {"mode": "create", "text": "Synthetic note text"},
        log=logs.append,
    )
    assert result["ok"] is True
    assert result["action"] == "notes.create"
    request = actions(transport, "notes.create")[0]
    assert request["action_type"] == "WRITE"
    assert request["payload"] == {
        "text": "Synthetic note text",
        "color": "default",
        "music": None,
        "visibility": "ALL",
        "gif": None,
        "location": None,
        "comments_enabled": True,
    }
    json.dumps(request)
    assert logs


def test_create_custom_color_payload():
    sdk, transport = make_sdk()
    result = run_script(
        sdk,
        {
            "mode": "create",
            "text": "Custom note",
            "visibility": "FRIENDS",
            "color": "custom",
            "text_color_hex": "#112233",
            "secondary_text_color_hex": "#445566",
            "background_color_hex": "#778899",
            "activation_type": "eoy_2026_battery",
            "comments_enabled": False,
        },
    )
    assert result["ok"] is True
    assert result["color"] == "custom"
    request = actions(transport, "notes.create")[0]
    assert request["payload"]["color"] == {
        "text_color_hex": "#112233",
        "secondary_text_color_hex": "#445566",
        "background_color_hex": "#778899",
        "activation_type": "eoy_2026_battery",
    }
    assert request["payload"]["visibility"] == "FRIENDS"
    assert request["payload"]["comments_enabled"] is False


def test_create_custom_color_without_hex_is_rejected():
    sdk, transport = make_sdk()
    result = run_script(sdk, {"mode": "create", "text": "x", "color": "custom"})
    assert result["ok"] is False
    assert "custom color" in result["error"]
    assert actions(transport, "notes.create") == []


@pytest.mark.parametrize(
    "activation_type, expected",
    [
        ("eoy_2026_battery", "eoy_2026_battery"),
        ("eoy_2026_poop", "eoy_2026_poop"),
        ("eoy_2026_zzz", "eoy_2026_zzz"),
        ("eoy_2026_disco_ball", "eoy_2026_disco_ball"),
    ],
)
def test_create_custom_activation_type_values(activation_type, expected):
    sdk, transport = make_sdk()
    result = run_script(
        sdk,
        {
            "mode": "create",
            "text": "",
            "color": "custom",
            "text_color_hex": "#112233",
            "secondary_text_color_hex": "#445566",
            "background_color_hex": "#778899",
            "activation_type": activation_type,
        },
    )
    assert result["ok"] is True
    color = actions(transport, "notes.create")[0]["payload"]["color"]
    assert color["activation_type"] == expected


def test_create_custom_color_requires_full_customization():
    sdk, transport = make_sdk()
    partial = run_script(
        sdk,
        {
            "mode": "create",
            "text": "",
            "color": "custom",
            "text_color_hex": "#112233",
            "activation_type": "eoy_2026_battery",
        },
    )
    assert partial["ok"] is False
    assert "custom color" in partial["error"]
    missing_activation = run_script(
        sdk,
        {
            "mode": "create",
            "text": "",
            "color": "custom",
            "text_color_hex": "#112233",
            "secondary_text_color_hex": "#445566",
            "background_color_hex": "#778899",
            "activation_type": "none",
        },
    )
    assert missing_activation["ok"] is False
    assert "activation_type" in missing_activation["error"]
    assert actions(transport, "notes.create") == []


def test_read_logs_do_not_include_target_identifiers():
    sdk, transport = make_sdk()
    logs = []
    result = run_script(
        sdk,
        {
            "mode": "read_profile",
            "scope": "profile",
            "target_username": "synthetic_user",
            "target_user_id": "10000000001",
        },
        log=logs.append,
    )
    assert result["ok"] is True
    joined = "\n".join(logs)
    assert "synthetic_user" not in joined
    assert "10000000001" not in joined


def test_delete_log_does_not_include_note_id():
    sdk, transport = make_sdk()
    logs = []
    result = run_script(
        sdk,
        {"mode": "delete", "note_id": "dummy-note-id"},
        log=logs.append,
    )
    assert result["ok"] is True
    joined = "\n".join(logs)
    assert "dummy-note-id" not in joined


def test_create_music_payload_converts_numeric_strings():
    sdk, transport = make_sdk()
    result = run_script(
        sdk,
        {
            "mode": "create",
            "text": "",
            "color": "music",
            "visibility": "CLOSE_FRIENDS",
            "audio_asset_id": "dummy-asset-id",
            "audio_cluster_id": "dummy-cluster-id",
            "start_time": "1200",
            "duration": "30000",
            "audio_apply_source": "15",
            "browse_session_id": "dummy-browse-session-id",
            "alacorn_session_id": "dummy-alacorn-session-id",
            "selected_lyrics": "dummy lyrics line",
        },
    )
    assert result["ok"] is True
    assert result["has_music"] is True
    request = actions(transport, "notes.create")[0]
    payload = request["payload"]
    assert payload["color"] == 1  # SDK maps named style "music" to 1
    assert payload["visibility"] == "CLOSE_FRIENDS"
    assert payload["music"] == {
        "start_time": 1200,
        "duration": 30000,
        "audio_apply_source": 15,
        "audio_asset_id": "dummy-asset-id",
        "audio_cluster_id": "dummy-cluster-id",
        "browse_session_id": "dummy-browse-session-id",
        "alacorn_session_id": "dummy-alacorn-session-id",
        "selected_lyrics": "dummy lyrics line",
    }


def test_create_music_without_fields_is_rejected():
    sdk, transport = make_sdk()
    result = run_script(sdk, {"mode": "create", "text": "", "color": "music"})
    assert result["ok"] is False
    assert "music" in result["error"]
    assert actions(transport, "notes.create") == []


def test_create_music_invalid_integer_is_rejected():
    sdk, transport = make_sdk()
    logs = []
    result = run_script(
        sdk,
        {
            "mode": "create",
            "text": "",
            "color": "music",
            "audio_asset_id": "dummy-asset-id",
            "start_time": "not-a-number",
        },
        log=logs.append,
    )
    assert result["ok"] is False
    assert "start_time" in result["error"]
    assert actions(transport, "notes.create") == []
    assert any("start_time" in line for line in logs)


def test_create_gif_payload():
    sdk, transport = make_sdk()
    result = run_script(
        sdk,
        {
            "mode": "create",
            "text": "",
            "color": "gif",
            "gif_media_id": "dummy-gif-media-id",
            "is_sticker": True,
        },
    )
    assert result["ok"] is True
    assert result["has_gif"] is True
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["color"] == 11  # SDK maps named style "gif" to 11
    assert payload["gif"] == {"gif_media_id": "dummy-gif-media-id", "is_sticker": True}
    assert payload["music"] is None
    assert payload["location"] is None


def test_create_location_payload_parses_decimal_coordinates():
    sdk, transport = make_sdk()
    result = run_script(
        sdk,
        {
            "mode": "create",
            "text": "Location caption",
            "color": "location",
            "location_id": "dummy-location-id",
            "location_id_type": "META_PLACE_ID",
            "latitude": "12.345",
            "longitude": "-67.89",
        },
    )
    assert result["ok"] is True
    assert result["has_location"] is True
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["color"] == 5  # SDK maps named style "location" to 5
    assert payload["location"] == {
        "location_id": "dummy-location-id",
        "location_id_type": "META_PLACE_ID",
        "latitude": 12.345,
        "longitude": -67.89,
    }


def test_create_location_invalid_coordinate_is_rejected():
    sdk, transport = make_sdk()
    result = run_script(
        sdk,
        {
            "mode": "create",
            "text": "",
            "location_id": "dummy-location-id",
            "latitude": "north",
        },
    )
    assert result["ok"] is False
    assert "latitude" in result["error"]
    assert actions(transport, "notes.create") == []


def test_create_rejects_unknown_visibility_without_sending_request():
    sdk, transport = make_sdk()
    result = run_script(sdk, {"mode": "create", "text": "x", "visibility": "PUBLIC"})
    assert result["ok"] is False
    assert "visibility" in result["error"]
    assert actions(transport, "notes.create") == []


def test_delete_with_note_id():
    sdk, transport = make_sdk()
    result = run_script(sdk, {"mode": "delete", "note_id": "dummy-note-id"})
    assert result["ok"] is True
    assert result["action"] == "notes.delete"
    request = actions(transport, "notes.delete")[0]
    assert request["action_type"] == "WRITE"
    assert request["payload"] == {"note_id": "dummy-note-id"}


def test_delete_without_note_id_uses_host_resolution():
    sdk, transport = make_sdk()
    result = run_script(sdk, {"mode": "delete", "note_id": ""})
    assert result["ok"] is True
    request = actions(transport, "notes.delete")[0]
    assert request["payload"] == {"note_id": None}


def test_unknown_mode_returns_error_and_no_notes_request():
    sdk, transport = make_sdk()
    logs = []
    result = run_script(sdk, {"mode": "post"}, log=logs.append)
    assert result["ok"] is False
    assert "mode" in result["error"]
    assert actions(transport, "notes.parse") == []
    assert actions(transport, "notes.create") == []
    assert actions(transport, "notes.delete") == []
    assert any("mode" in line for line in logs)


def test_logs_reach_callback_and_host_log_action():
    sdk, transport = make_sdk()
    logs = []
    run_script(sdk, {"mode": "delete", "note_id": "dummy-note-id"}, log=logs.append)
    log_actions = actions(transport, "misc.log_info")
    assert log_actions
    assert log_actions[0]["action_type"] == "WRITE"
    assert [request["payload"]["message"] for request in log_actions] == logs
    assert all(isinstance(line, str) for line in logs)


def test_script_works_without_log_callback():
    sdk, transport = make_sdk()
    result = run_script(sdk, {"mode": "delete", "note_id": "dummy-note-id"})
    assert result["ok"] is True
    assert actions(transport, "misc.log_info")
    assert actions(transport, "notes.delete")


def test_non_success_host_response_reports_error():
    sdk, transport = make_sdk(status="FAILURE", error_message="synthetic host failure")
    logs = []
    result = run_script(sdk, {"mode": "delete", "note_id": "dummy-note-id"}, log=logs.append)
    assert result["ok"] is False
    assert result["status"] == "FAILURE"
    assert result["error"] == "synthetic host failure"
    assert any("synthetic host failure" in line for line in logs)


def test_transport_exception_is_caught_and_logged():
    class FailingTransport(BaseTransport):
        def send(self, request):
            raise RuntimeError("synthetic transport failure")

    sdk = ATSDK(transport=FailingTransport())
    logs = []
    result = run_script(
        sdk,
        {"mode": "create", "text": "Synthetic note", "gif_media_id": "dummy-gif-id"},
        log=logs.append,
    )
    # ScriptLogger swallows log-sink failures; the SDK call error is still reported.
    assert any("synthetic transport failure" in line for line in logs)
    assert result["ok"] is False
    assert "synthetic transport failure" in result["error"]
