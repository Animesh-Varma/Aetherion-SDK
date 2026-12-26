import importlib.util
import json
from pathlib import Path
from urllib.parse import urlparse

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


def feed_xml(track=True, artist="Synthetic Artist", title="Synthetic Track"):
    if not track:
        return """<?xml version="1.0"?><rss version="2.0"><channel><title>Empty</title></channel></rss>"""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:lfm="https://www.last.fm/api">
  <channel>
    <title>synthetic_user - recent tracks</title>
    <item>
      <title>{artist} - {title}</title>
      <link>https://www.last.fm/music/Synthetic+Artist/_/Synthetic+Track</link>
      <lfm:artist>{artist}</lfm:artist>
      <lfm:track>{title}</lfm:track>
      <lfm:album>Synthetic Album</lfm:album>
    </item>
  </channel>
</rss>"""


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
    assert euterpe.PLUGIN_VERSION == "0.0.1"
    assert euterpe.PLUGIN_AUTHOR == "Animesh Varma"
    assert euterpe.PLUGIN_PERMISSIONS == {
        "actions": ["media.read", "notes.read", "notes.create"],
        "network_domains": ["lfm.xiffy.nl"],
        "storage": True,
        "secrets": [],
        "background_work": True,
    }
    assert euterpe.PLUGIN_CONFIRM_RUN is True
    schema = euterpe.build_ui().to_schema()
    settings = schema["settings"]
    assert set(settings) == {
        "username", "playing_text", "attach_music", "style",
        "idle_mode", "idle_text", "idle_gif", "visibility", "comments_enabled",
    }
    assert "api_key" not in settings
    assert settings["username"]["persistent"] is True
    assert "lfm.xiffy.nl" in settings["username"]["description"]
    assert settings["idle_mode"]["options"] == [
        "Text", "GIF", "Text + GIF", "Text + theme", "GIF + theme", "Text + GIF + theme"
    ]
    assert "no tracks" in settings["idle_mode"]["description"]
    assert settings["idle_gif"]["type"] == "gif_picker"
    assert "Text + GIF" in settings["idle_gif"]["description"]
    style_ids = [item["id"] for item in settings["style"]["styles"]]
    assert style_ids[:5] == ["default", "mint", "sky", "blush", "disco"]
    assert "white" in style_ids and "red" in style_ids and "blue" in style_ids and "pink" in style_ids
    assert settings["style"]["type"] == "style_picker"
    json.dumps(schema)


def test_euterpe_track_with_music_attachment():
    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml()}, "SUCCESS", None
        if request["action"] == "notes.find_music":
            return {"music": MUSIC}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    logs = []
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "playing_text": "Latest {title} by {artist} ({album})",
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
    net_request = actions(transport, "net.get_text")[0]
    assert net_request["action_type"] == "READ"
    parsed = urlparse(net_request["payload"]["url"])
    assert parsed.scheme == "https"
    assert parsed.netloc == "lfm.xiffy.nl"
    assert parsed.path == "/synthetic_user"

    find_request = actions(transport, "notes.find_music")[0]
    assert find_request["action_type"] == "READ"
    assert find_request["payload"] == {
        "title": "Synthetic Track",
        "artist": "Synthetic Artist",
        "album": "Synthetic Album",
    }

    create = actions(transport, "notes.create")[0]
    assert create["action_type"] == "WRITE"
    payload = create["payload"]
    assert payload["text"] == "Latest Synthetic Track by Synthetic Artist (Synthetic Album)"
    assert payload["color"]["background_color_hex"] == "#81fa8d"
    assert payload["color"]["activation_type"] == "eoy_2026_battery"
    assert payload["music"]["audio_asset_id"] == "dummy-asset"
    assert "title" not in payload["music"]
    assert payload["visibility"] == "FRIENDS"
    assert payload["comments_enabled"] is True
    assert all("synthetic_user" not in line for line in logs)


def test_euterpe_track_falls_back_to_text_and_style_without_music():
    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml()}, "SUCCESS", None
        if request["action"] == "notes.find_music":
            return {}, "FAILED", "No matching song"
        return {}, "SUCCESS", None

    sdk = ATSDK(transport=ScriptedTransport(handler))
    result = euterpe.run(
        sdk,
        {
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
        if request["action"] == "net.get_text":
            return {"text": feed_xml(track=False)}, "SUCCESS", None
        return {}, "SUCCESS", None

    sdk = ATSDK(transport=ScriptedTransport(handler))
    result = euterpe.run(
        sdk,
        {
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

    sdk = ATSDK(transport=ScriptedTransport(handler))
    result = euterpe.run(
        sdk,
        {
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
    missing = euterpe.run(sdk, {})
    assert missing["ok"] is False
    assert "username" in missing["error"].lower()
    assert actions(sdk.transport, "net.get_text") == []

    invalid_name = euterpe.run(sdk, {"username": "bad user!"})
    assert invalid_name["ok"] is False
    assert "valid last.fm username" in invalid_name["error"].lower()
    assert actions(sdk.transport, "net.get_text") == []

    def error_handler(request):
        if request["action"] == "net.get_text":
            return {}, "FAILED", "External request failed."
        return {}, "SUCCESS", None

    err_sdk = ATSDK(transport=ScriptedTransport(error_handler))
    failed = euterpe.run(
        err_sdk,
        {"username": "synthetic_user", "idle_mode": "Text", "idle_text": "x"},
    )
    assert failed["ok"] is False
    assert "last.fm" in failed["error"].lower() or "external" in failed["error"].lower()
    assert actions(err_sdk.transport, "notes.create") == []

    def malformed_handler(request):
        return {"text": "not xml"}, "SUCCESS", None

    bad_sdk = ATSDK(transport=ScriptedTransport(malformed_handler))
    malformed = euterpe.run(bad_sdk, {"username": "synthetic_user"})
    assert malformed["ok"] is False
    assert "not readable" in malformed["error"].lower()
    assert actions(bad_sdk.transport, "notes.create") == []


def test_euterpe_normal_color_works_with_music_and_text_gif_combo():
    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml()}, "SUCCESS", None
        if request["action"] == "notes.find_music":
            return {"music": MUSIC}, "SUCCESS", None
        return {}, "SUCCESS", None

    sdk = ATSDK(transport=ScriptedTransport(handler))
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "style": "blue",
            "attach_music": True,
            "visibility": "Friends",
        },
    )
    assert result["ok"] is True
    payload = actions(sdk.transport, "notes.create")[0]["payload"]
    assert payload["color"] == {
        "text_color_hex": "#FFFFFF",
        "secondary_text_color_hex": "#FFFFFF",
        "background_color_hex": "#0A84FF",
        "activation_type": "user_led_customization",
    }
    assert payload["music"]["audio_asset_id"] == "dummy-asset"

    def idle_handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml(track=False)}, "SUCCESS", None
        return {}, "SUCCESS", None

    idle_sdk = ATSDK(transport=ScriptedTransport(idle_handler))
    idle = euterpe.run(
        idle_sdk,
        {
            "username": "synthetic_user",
            "idle_mode": "Text + GIF",
            "idle_text": "Taking a break",
            "idle_gif": {"gif_media_id": "dummy-gif", "is_sticker": False},
            "style": "pink",
            "visibility": "Friends",
        },
    )
    assert idle["ok"] is True
    payload = actions(idle_sdk.transport, "notes.create")[0]["payload"]
    assert payload["text"] == "Taking a break"
    assert payload["gif"] == {"gif_media_id": "dummy-gif", "is_sticker": False}
    assert payload["color"]["activation_type"] == "user_led_customization"
    assert payload["color"]["background_color_hex"] == "#FF2D55"

    invalid = euterpe.run(
        idle_sdk,
        {
            "username": "synthetic_user",
            "idle_mode": "Text",
            "idle_text": "x",
            "style": "not-a-style",
            "visibility": "Friends",
        },
    )
    assert invalid["ok"] is False
    assert "valid theme or normal color" in invalid["error"].lower()


def test_euterpe_auto_sync_skips_duplicate_state_and_updates_on_change():
    euterpe._LAST_AUTO_SIGNATURE = None
    euterpe._LAST_AUTO_AT = 0.0
    state = {"title": "Synthetic Track"}

    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml(title=state["title"])}, "SUCCESS", None
        if request["action"] == "notes.find_music":
            return {}, "FAILED", "No matching song"
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    options = {
        "username": "synthetic_user",
        "playing_text": "{title} — {artist}",
        "attach_music": False,
        "style": "default",
        "visibility": "Friends",
        "_auto_sync": True,
    }
    first = euterpe.run(sdk, options)
    assert first["ok"] is True
    assert len(actions(transport, "notes.create")) == 1

    second = euterpe.run(sdk, options)
    assert second["ok"] is True
    assert second.get("skipped") is True
    assert len(actions(transport, "notes.create")) == 1

    state["title"] = "Different Song"
    third = euterpe.run(sdk, options)
    assert third["ok"] is True
    assert not third.get("skipped")
    assert len(actions(transport, "notes.create")) == 2
    assert actions(transport, "notes.create")[-1]["payload"]["text"] == "Different Song — Synthetic Artist"

    # Changing the username invalidates the auto-sync snapshot even with the same feed.
    other_user = euterpe.run(sdk, dict(options, username="synthetic_user_2"))
    assert other_user["ok"] is True
    assert not other_user.get("skipped")
    assert len(actions(transport, "notes.create")) == 3

    # Manual runs are not suppressed by the auto-sync cache.
    manual = euterpe.run(sdk, {k: v for k, v in options.items() if k != "_auto_sync"})
    assert manual["ok"] is True
    assert len(actions(transport, "notes.create")) == 4

    # Ephemeral GIF picker is absent in auto runs: fall back to text instead of erroring.
    idle_transport = ScriptedTransport(lambda r: (
        ({"text": feed_xml(track=False)}, "SUCCESS", None)
        if r["action"] == "net.get_text" else ({}, "SUCCESS", None)
    ))
    idle_sdk = ATSDK(transport=idle_transport)
    idle = euterpe.run(
        idle_sdk,
        {"username": "synthetic_user", "idle_mode": "GIF", "style": "default", "_auto_sync": True},
    )
    assert idle["ok"] is True
    idle_payload = actions(idle_transport, "notes.create")[0]["payload"]
    assert idle_payload["text"] == "Not listening right now"
    assert idle_payload["gif"] is None


def test_euterpe_uses_device_now_playing_without_feed_polling():
    def handler(request):
        if request["action"] == "media.now_playing":
            return {
                "playing": True,
                "track": {
                    "title": "Current Local Song",
                    "artist": "Local Artist",
                    "album": "Local Album",
                    "source": "device",
                },
            }, "SUCCESS", None
        if request["action"] == "notes.find_music":
            return {"music": MUSIC}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "playing_text": "{title} — {artist}",
            "attach_music": True,
            "style": "blue",
            "visibility": "Friends",
        },
    )
    assert result["ok"] is True
    assert result["playing"] is True
    assert actions(transport, "net.get_text") == []
    find_request = actions(transport, "notes.find_music")[0]
    assert find_request["payload"]["title"] == "Current Local Song"
    assert find_request["payload"]["artist"] == "Local Artist"
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["text"] == "Current Local Song — Local Artist"
    assert payload["color"]["activation_type"] == "user_led_customization"
    assert payload["music"]["audio_asset_id"] == "dummy-asset"


def test_euterpe_two_minute_idle_check_skips_lastfm_feed():
    euterpe._LAST_AUTO_SIGNATURE = None
    euterpe._LAST_AUTO_AT = 0.0

    def handler(request):
        if request["action"] == "media.now_playing":
            return {"playing": False, "track": None}, "SUCCESS", None
        if request["action"] == "net.get_text":
            raise AssertionError("idle check must not poll Last.fm feed")
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "idle_mode": "Text",
            "idle_text": "Not listening right now",
            "visibility": "Friends",
            "_auto_sync": True,
            "_idle_check": True,
        },
    )
    assert result["ok"] is True
    assert result["playing"] is False
    assert actions(transport, "net.get_text") == []
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["text"] == "Not listening right now"


def test_euterpe_fallback_ignores_previously_played_local_track_after_idle():
    euterpe._LAST_AUTO_SIGNATURE = None
    euterpe._LAST_AUTO_AT = 0.0
    euterpe._LAST_LOCAL_TRACK = ("old song", "old artist")

    def handler(request):
        if request["action"] == "media.now_playing":
            return {"playing": False, "track": None}, "SUCCESS", None
        if request["action"] == "net.get_text":
            return {"text": feed_xml(artist="Old Artist", title="Old Song")}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "idle_mode": "Text",
            "idle_text": "Not listening right now",
            "visibility": "Friends",
            "_auto_sync": True,
        },
    )
    assert result["ok"] is True
    assert result.get("skipped") is True
    assert actions(transport, "notes.create") == []


def test_euterpe_stale_local_suppression_clears_after_different_fallback_track():
    euterpe._LAST_AUTO_SIGNATURE = None
    euterpe._LAST_AUTO_AT = 0.0
    euterpe._LAST_LOCAL_TRACK = ("old song", "old artist")

    feed = {"title": "Old Song", "artist": "Old Artist"}

    def handler(request):
        if request["action"] == "media.now_playing":
            return {"playing": False, "track": None}, "SUCCESS", None
        if request["action"] == "net.get_text":
            return {"text": feed_xml(artist=feed["artist"], title=feed["title"])}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    options = {
        "username": "synthetic_user",
        "idle_mode": "Text",
        "idle_text": "Not listening right now",
        "visibility": "Friends",
        "_auto_sync": True,
    }
    skipped = euterpe.run(sdk, options)
    assert skipped.get("skipped") is True
    assert actions(transport, "notes.create") == []

    feed.update(title="New Song", artist="New Artist")
    accepted = euterpe.run(sdk, options)
    assert accepted["ok"] is True
    assert not accepted.get("skipped")
    assert euterpe._LAST_LOCAL_TRACK is None
    assert len(actions(transport, "notes.create")) == 1

    feed.update(title="Old Song", artist="Old Artist")
    later = euterpe.run(sdk, options)
    assert later["ok"] is True
    assert not later.get("skipped")
    assert len(actions(transport, "notes.create")) == 2
