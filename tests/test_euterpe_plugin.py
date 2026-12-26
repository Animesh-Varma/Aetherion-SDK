import importlib.util
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from aetherion import AetherionSDK as ATSDK
from aetherion.core.transport import BaseTransport

PLUGIN_PATH = Path(__file__).resolve().parents[1] / "examples" / "plugins" / "euterpe.py"


def load_plugin():
    spec = importlib.util.spec_from_file_location("aetherion_example_euterpe", PLUGIN_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


euterpe = load_plugin()


class ScriptedTransport(BaseTransport):
    def __init__(self, handler):
        self.handler = handler
        self.requests = []

    def send(self, request):
        self.requests.append(request)
        data, status, error = self.handler(request)
        return {
            "request_id": request.get("request_id"),
            "status": status,
            "data": data,
            "error_message": error,
        }


def actions(transport, name):
    return [request for request in transport.requests if request["action"] == name]


def playing_payload(now_playing=True):
    return {
        "recenttracks": {
            "track": {
                "name": "Synthetic Track",
                "artist": {"#text": "Synthetic Artist"},
                "album": {"#text": "Synthetic Album"},
                "@attr": {"nowplaying": "true" if now_playing else "false"},
            }
        }
    }


MUSIC = {
    "start_time": 1200,
    "duration": 30000,
    "audio_asset_id": "dummy-asset",
    "audio_cluster_id": "dummy-cluster",
    "audio_apply_source": 15,
    "browse_session_id": "dummy-browse",
    "alacorn_session_id": "dummy-alacorn",
    "title": "Synthetic Track",
}


def test_euterpe_metadata_and_schema():
    assert euterpe.PLUGIN_ID == "euterpe"
    assert euterpe.PLUGIN_TITLE == "Euterpe"
    assert euterpe.PLUGIN_VERSION == "1.0.0"
    assert euterpe.PLUGIN_AUTHOR == "Animesh Varma"
    assert euterpe.PLUGIN_PERMISSIONS == {
        "actions": ["notes.read", "notes.create"],
        "network_domains": ["ws.audioscrobbler.com"],
        "storage": True,
        "secrets": ["api_key"],
        "background_work": False,
    }
    assert euterpe.PLUGIN_CONFIRM_RUN is True
    schema = euterpe.build_ui().to_schema()
    settings = schema["settings"]
    assert set(settings) == {
        "api_key", "username", "playing_text", "attach_music", "style",
        "idle_mode", "idle_text", "idle_gif", "visibility", "comments_enabled",
    }
    assert settings["api_key"]["persistent"] is True
    assert settings["username"]["persistent"] is True
    assert settings["idle_mode"]["options"] == ["Text", "GIF", "Text + theme", "GIF + theme"]
    assert settings["idle_gif"]["type"] == "gif_picker"
    assert settings["style"]["type"] == "style_picker"
    json.dumps(schema)


def test_euterpe_playing_with_music_attachment():
    def handler(request):
        if request["action"] == "net.get_json":
            return {"json": playing_payload(True)}, "SUCCESS", None
        if request["action"] == "notes.find_music":
            return {"music": MUSIC}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    logs = []
    result = euterpe.run(
        sdk,
        {
            "api_key": "dummy-api-key",
            "username": "synthetic_user",
            "playing_text": "Now playing {title} by {artist} ({album})",
            "attach_music": True,
            "style": "mint",
            "idle_mode": "Text",
            "idle_text": "Idle",
            "visibility": "Friends",
            "comments_enabled": True,
        },
        log=logs.append,
    )
    assert result["ok"] is True
    assert result["playing"] is True
    net_request = actions(transport, "net.get_json")[0]
    assert net_request["action_type"] == "READ"
    url = net_request["payload"]["url"]
    parsed = urlparse(url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "ws.audioscrobbler.com"
    assert parsed.path == "/2.0/"
    query = parse_qs(parsed.query)
    assert query["method"] == ["user.getrecenttracks"]
    assert query["user"] == ["synthetic_user"]
    assert query["api_key"] == ["dummy-api-key"]
    assert query["format"] == ["json"]
    assert query["limit"] == ["1"]

    find_request = actions(transport, "notes.find_music")[0]
    assert find_request["action_type"] == "READ"
    assert find_request["payload"] == {"query": "Synthetic Track Synthetic Artist"}

    create = actions(transport, "notes.create")[0]
    assert create["action_type"] == "WRITE"
    payload = create["payload"]
    assert payload["text"] == "Now playing Synthetic Track by Synthetic Artist (Synthetic Album)"
    assert payload["color"] == 1
    assert payload["music"]["audio_asset_id"] == "dummy-asset"
    assert "title" not in payload["music"]
    assert payload["visibility"] == "FRIENDS"
    assert payload["comments_enabled"] is True
    assert all("dummy-api-key" not in line for line in logs)


def test_euterpe_playing_falls_back_to_text_and_style_without_music():
    def handler(request):
        if request["action"] == "net.get_json":
            return {"json": playing_payload(True)}, "SUCCESS", None
        if request["action"] == "notes.find_music":
            return {}, "FAILED", "No matching song"
        return {}, "SUCCESS", None

    sdk = ATSDK(transport=ScriptedTransport(handler))
    result = euterpe.run(
        sdk,
        {
            "api_key": "dummy-api-key",
            "username": "synthetic_user",
            "playing_text": "{title} — {artist}",
            "attach_music": True,
            "style": "sky",
            "visibility": "Friends",
        },
    )
    assert result["ok"] is True
    assert result["has_music"] is False
    create = actions(sdk.transport, "notes.create")[0]
    payload = create["payload"]
    assert payload["text"] == "Synthetic Track — Synthetic Artist"
    assert payload["music"] is None
    assert payload["color"]["background_color_hex"] == "#9fe8ee"


def test_euterpe_idle_text_gif_and_theme_modes():
    def handler(request):
        if request["action"] == "net.get_json":
            return {"json": playing_payload(False)}, "SUCCESS", None
        return {}, "SUCCESS", None

    # Text + theme
    sdk = ATSDK(transport=ScriptedTransport(handler))
    result = euterpe.run(
        sdk,
        {
            "api_key": "dummy-api-key",
            "username": "synthetic_user",
            "idle_mode": "Text + theme",
            "idle_text": "Away from music",
            "style": "blush",
            "visibility": "Friends",
        },
    )
    assert result["ok"] is True
    assert result["playing"] is False
    payload = actions(sdk.transport, "notes.create")[0]["payload"]
    assert payload["text"] == "Away from music"
    assert payload["color"]["background_color_hex"] == "#ffd3ee"

    # GIF + theme
    sdk = ATSDK(transport=ScriptedTransport(handler))
    result = euterpe.run(
        sdk,
        {
            "api_key": "dummy-api-key",
            "username": "synthetic_user",
            "idle_mode": "GIF + theme",
            "idle_text": "Idle caption",
            "idle_gif": {"gif_media_id": "dummy-gif", "is_sticker": False},
            "style": "disco",
            "visibility": "Friends",
        },
    )
    assert result["ok"] is True
    assert result["has_gif"] is True
    payload = actions(sdk.transport, "notes.create")[0]["payload"]
    assert payload["gif"] == {"gif_media_id": "dummy-gif", "is_sticker": False}
    assert payload["color"]["background_color_hex"] == "#ff3fd5"
    assert payload["text"] == "Idle caption"


def test_euterpe_validation_and_errors():
    sdk = ATSDK(transport=ScriptedTransport(lambda r: ({}, "SUCCESS", None)))
    missing = euterpe.run(sdk, {"username": "synthetic_user"})
    assert missing["ok"] is False
    assert "api key" in missing["error"].lower()
    assert actions(sdk.transport, "net.get_json") == []

    def error_handler(request):
        return {"json": {"error": 6, "message": "User not found"}}, "SUCCESS", None

    err_sdk = ATSDK(transport=ScriptedTransport(error_handler))
    invalid = euterpe.run(
        err_sdk,
        {"api_key": "dummy-api-key", "username": "synthetic_user", "idle_mode": "Text", "idle_text": "x"},
    )
    assert invalid["ok"] is False
    assert "last.fm" in invalid["error"].lower()
    assert actions(err_sdk.transport, "notes.create") == []
