import importlib.util

import pytest
import json
import os
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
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


@pytest.fixture(autouse=True)
def _reset_euterpe_globals_between_tests():
    euterpe._LAST_AUTO_SIGNATURE = None
    euterpe._LAST_AUTO_AT = 0.0
    euterpe._LAST_LOCAL_TRACK = None
    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    euterpe._LOCAL_PLAYBACK_OBSERVED = False
    yield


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


def feed_xml(
    track=True,
    artist="Synthetic Artist",
    title="Synthetic Track",
    pub_date=None,
    username="synthetic_user",
    channel_title=None,
):
    title_text = channel_title if channel_title is not None else f"{username} - recent tracks"
    if not track:
        return (
            '<?xml version="1.0"?><rss version="2.0"><channel><title>'
            + title_text
            + "</title></channel></rss>"
        )
    date_line = f"      <pubDate>{pub_date}</pubDate>\n" if pub_date else ""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:lfm="https://www.last.fm/api">
  <channel>
    <title>{title_text}</title>
    <item>
      <title>{artist} - {title}</title>
      <link>https://www.last.fm/music/Synthetic+Artist/_/Synthetic+Track</link>
{date_line}      <lfm:artist>{artist}</lfm:artist>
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
CLEAN_MUSIC = {key: value for key, value in MUSIC.items() if key != "title"}


def music_match(music=None):
    return {"music": music if music is not None else dict(MUSIC)}


def test_euterpe_attach_music_default_calls_find_music_and_attaches_clean_payload():
    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml()}, "SUCCESS", None
        if request["action"] == "notes.find_music":
            return music_match(), "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "playing_text": "{title} — {artist}",
            "style": "default",
            "visibility": "Friends",
            "comments_enabled": True,
        },
    )
    assert result["ok"] is True
    assert result["has_music"] is True
    find = actions(transport, "notes.find_music")
    assert len(find) == 1
    assert find[0]["action_type"] == "READ"
    assert find[0]["payload"] == {
        "title": "Synthetic Track",
        "artist": "Synthetic Artist",
        "album": "Synthetic Album",
    }
    create = actions(transport, "notes.create")[0]
    payload = create["payload"]
    assert payload["music"] == CLEAN_MUSIC
    assert "title" not in payload["music"]


def test_euterpe_attach_music_disabled_skips_search_and_music():
    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml()}, "SUCCESS", None
        if request["action"] == "notes.find_music":
            raise AssertionError("attach_music=false must not search music")
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "attach_music": False,
            "visibility": "Friends",
        },
    )
    assert result["ok"] is True
    assert result["has_music"] is False
    assert actions(transport, "notes.find_music") == []
    assert actions(transport, "notes.create")[0]["payload"]["music"] is None


def test_euterpe_attach_music_no_match_or_failure_falls_back_to_text_only():
    for find_response in (
        ({}, "SUCCESS", None),
        ({}, "FAILED", "No matching song found on Instagram."),
        ({"music": {"audio_asset_id": "missing-fields"}}, "SUCCESS", None),
    ):
        def handler(request, find_response=find_response):
            if request["action"] == "net.get_text":
                return {"text": feed_xml()}, "SUCCESS", None
            if request["action"] == "notes.find_music":
                return find_response
            return {}, "SUCCESS", None

        _reset_euterpe_state()
        transport = ScriptedTransport(handler)
        sdk = ATSDK(transport=transport)
        result = euterpe.run(
            sdk,
            {
                "username": "synthetic_user",
                "playing_text": "{title} — {artist}",
                "visibility": "Friends",
            },
        )
        assert result["ok"] is True
        assert result["has_music"] is False
        assert len(actions(transport, "notes.find_music")) == 1
        payload = actions(transport, "notes.create")[0]["payload"]
        assert payload["text"] == "Synthetic Track — Synthetic Artist"
        assert payload["music"] is None


def test_euterpe_idle_never_calls_find_music_even_with_attach_music():
    transport = ScriptedTransport(_idle_handler)
    sdk = ATSDK(transport=transport)
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "idle_mode": "Text",
            "idle_text": "Idle",
            "attach_music": True,
            "visibility": "Friends",
        },
    )
    assert result["ok"] is True
    assert result["has_music"] is False
    assert actions(transport, "notes.find_music") == []
    assert actions(transport, "notes.create")[0]["payload"]["music"] is None


def test_euterpe_metadata_and_schema():
    assert euterpe.PLUGIN_ID == "euterpe"
    assert euterpe.PLUGIN_TITLE == "Euterpe"
    assert euterpe.PLUGIN_VERSION == "0.0.1"
    assert euterpe.PLUGIN_AUTHOR == "Animesh Varma"
    assert euterpe.PLUGIN_PERMISSIONS == {
        "actions": ["media.read", "notes.create", "notes.read"],
        "network_domains": ["lfm.xiffy.nl"],
        "storage": True,
        "secrets": [],
        "background_work": True,
    }
    assert euterpe.PLUGIN_CONFIRM_RUN is True
    schema = euterpe.build_ui().to_schema()
    settings = schema["settings"]
    assert set(settings) == {
        "music_apps", "username", "playing_text", "attach_music", "poll_minutes", "style",
        "idle_mode", "idle_text", "idle_gif", "lastfm_fallback", "visibility", "comments_enabled",
    }
    assert settings["music_apps"]["type"] == "app_picker"
    assert settings["music_apps"]["default"] == []
    assert settings["music_apps"]["persistent"] is True
    assert settings["attach_music"]["type"] == "bool"
    assert settings["attach_music"]["default"] is True
    assert settings["attach_music"]["persistent"] is True
    assert "unintended" in settings["attach_music"]["description"].lower()
    assert "turn this off" in settings["attach_music"]["description"].lower()
    assert settings["poll_minutes"]["options"] == ["1 min", "5 min", "10 min", "15 min", "30 min", "60 min"]
    assert settings["poll_minutes"]["default"] == "5 min"
    assert "fallback" in settings["poll_minutes"]["description"].lower()
    assert "zero network polling" in settings["poll_minutes"]["description"].lower()
    assert "{title}" in settings["playing_text"]["description"]
    assert "{artist}" in settings["playing_text"]["description"]
    assert "{album}" in settings["playing_text"]["description"]
    assert "{last_listened_hm}" in settings["idle_text"]["description"]
    assert "{last_listened_mins}" in settings["idle_text"]["description"]
    assert "{last_listened_at}" in settings["idle_text"]["description"]
    assert "{last_listened_at_24}" in settings["idle_text"]["description"]
    assert "4:54 AM" in settings["idle_text"]["description"]
    assert "16:54" in settings["idle_text"]["description"]
    assert "never" in settings["idle_text"]["description"]
    assert "api_key" not in settings
    assert settings["username"]["persistent"] is True
    assert "lfm.xiffy.nl" in settings["username"]["description"]
    assert settings["lastfm_fallback"]["default"] is True
    assert settings["playing_text"]["default"] == "Currently listening to {title} — {artist}"
    assert settings["playing_text"]["multiline"] is True
    assert settings["idle_text"]["default"] == (
        "Not listening to anything right now\nLast listened at {last_listened_at}"
    )
    assert "two lines" in settings["idle_text"]["description"]
    assert settings["idle_text"]["multiline"] is True
    assert "Last listened at {last_listened_at}" in settings["idle_text"]["description"]
    assert settings["idle_mode"]["label"] == "Idle"
    assert settings["idle_mode"]["options"] == [
        "Text", "GIF", "Text + GIF", "Text + theme", "GIF + theme", "Text + GIF + theme"
    ]
    assert "nothing is playing" in settings["idle_mode"]["description"]
    assert settings["idle_gif"]["type"] == "gif_picker"
    assert settings["idle_gif"]["persistent"] is True
    assert "Text + GIF" in settings["idle_gif"]["description"]
    assert "non-sensitive" in settings["idle_gif"]["description"]
    style_ids = [item["id"] for item in settings["style"]["styles"]]
    assert style_ids[:5] == ["default", "mint", "sky", "blush", "disco"]
    assert "white" in style_ids and "red" in style_ids and "blue" in style_ids and "pink" in style_ids
    assert settings["style"]["type"] == "style_picker"
    json.dumps(schema)


def test_euterpe_fallback_track_without_music_match_keeps_style():
    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml()}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    logs = []
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "playing_text": "Latest {title} by {artist} ({album})",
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
    assert result["has_music"] is False
    net_request = actions(transport, "net.get_text")[0]
    assert net_request["action_type"] == "READ"
    parsed = urlparse(net_request["payload"]["url"])
    assert parsed.scheme == "https"
    assert parsed.netloc == "lfm.xiffy.nl"
    assert parsed.path == "/synthetic_user"
    assert parsed.query.startswith("cb=")
    assert len(actions(transport, "notes.find_music")) == 1
    create = actions(transport, "notes.create")[0]
    assert create["action_type"] == "WRITE"
    payload = create["payload"]
    assert payload["text"] == "Latest Synthetic Track by Synthetic Artist (Synthetic Album)"
    assert payload["color"]["background_color_hex"] == "#81fa8d"
    assert payload["color"]["activation_type"] == "eoy_2026_battery"
    assert payload["music"] is None
    assert payload["visibility"] == "FRIENDS"
    assert payload["comments_enabled"] is True
    assert all("synthetic_user" not in line for line in logs)


def test_euterpe_track_falls_back_to_text_and_style_without_music():
    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml()}, "SUCCESS", None
        return {}, "SUCCESS", None

    sdk = ATSDK(transport=ScriptedTransport(handler))
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "playing_text": "{title} — {artist}",
            "style": "sky",
            "visibility": "Friends",
        },
    )
    assert result["ok"] is True
    assert result["has_music"] is False
    assert len(actions(sdk.transport, "notes.find_music")) == 1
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

    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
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

    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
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

    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    bad_sdk = ATSDK(transport=ScriptedTransport(malformed_handler))
    malformed = euterpe.run(bad_sdk, {"username": "synthetic_user"})
    assert malformed["ok"] is False
    assert "not readable" in malformed["error"].lower()
    assert actions(bad_sdk.transport, "notes.create") == []


def test_euterpe_normal_color_works_with_text_gif_combo():
    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml()}, "SUCCESS", None
        return {}, "SUCCESS", None

    sdk = ATSDK(transport=ScriptedTransport(handler))
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "style": "blue",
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
    assert payload["music"] is None
    assert len(actions(sdk.transport, "notes.find_music")) == 1

    def idle_handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml(track=False)}, "SUCCESS", None
        return {}, "SUCCESS", None

    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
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
    _reset_euterpe_state()
    state = {"title": "Synthetic Track", "username": "synthetic_user"}

    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml(title=state["title"], username=state["username"])}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    options = {
        "username": "synthetic_user",
        "playing_text": "{title} — {artist}",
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
    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    third = euterpe.run(sdk, options)
    assert third["ok"] is True
    assert not third.get("skipped")
    assert len(actions(transport, "notes.create")) == 2
    assert actions(transport, "notes.create")[-1]["payload"]["text"] == "Different Song — Synthetic Artist"

    # Changing the username invalidates the auto-sync snapshot even with a matching feed.
    state["username"] = "synthetic_user_2"
    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    other_user = euterpe.run(sdk, dict(options, username="synthetic_user_2"))
    assert other_user["ok"] is True
    assert not other_user.get("skipped")
    assert len(actions(transport, "notes.create")) == 3

    # Manual runs are not suppressed by the auto-sync cache.
    state["username"] = "synthetic_user"
    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    manual = euterpe.run(sdk, {k: v for k, v in options.items() if k != "_auto_sync"})
    assert manual["ok"] is True
    assert len(actions(transport, "notes.create")) == 4

    # Ephemeral GIF picker is absent in auto runs: fall back to text instead of erroring.
    _reset_euterpe_state()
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
    assert idle_payload["text"] == "Not listening to anything right now\nLast listened at never"
    assert idle_payload["gif"] is None


def test_euterpe_uses_selected_music_app_now_playing_without_feed_polling():
    def handler(request):
        if request["action"] == "media.now_playing":
            return {
                "playing": True,
                "track": {
                    "title": "Current Local Song",
                    "artist": "Local Artist",
                    "album": "Local Album",
                    "source": "device",
                    "package_name": "com.example.music",
                    "app_label": "Example Music",
                },
            }, "SUCCESS", None
        if request["action"] == "net.get_text":
            raise AssertionError("no feed poll while selected music app is playing")
        if request["action"] == "notes.find_music":
            return music_match(), "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    result = euterpe.run(
        sdk,
        {
            "music_apps": ["com.example.music"],
            "playing_text": "{title} — {artist}",
            "style": "blue",
            "visibility": "Friends",
        },
    )
    assert result["ok"] is True
    assert result["playing"] is True
    assert result["has_music"] is True
    assert actions(transport, "net.get_text") == []
    find = actions(transport, "notes.find_music")
    assert len(find) == 1
    assert find[0]["payload"] == {
        "title": "Current Local Song",
        "artist": "Local Artist",
        "album": "Local Album",
    }
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["text"] == "Current Local Song — Local Artist"
    assert payload["color"]["activation_type"] == "user_led_customization"
    assert payload["music"] == CLEAN_MUSIC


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
            "music_apps": ["com.example.music"],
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


def test_euterpe_local_now_playing_logs_track_and_package_but_not_username():
    _reset_euterpe_state()
    logs = []

    def handler(request):
        if request["action"] == "media.now_playing":
            return {
                "playing": True,
                "media_access": True,
                "track": {
                    "title": "Local Song",
                    "artist": "Local Artist",
                    "album": "",
                    "package_name": "com.example.music",
                },
            }, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    result = euterpe.run(
        ATSDK(transport=transport),
        {
            "music_apps": ["com.example.music"],
            "lastfm_fallback": False,
            "username": "synthetic_user",
            "playing_text": "Now {title}",
            "log": logs.append,
        },
        log=logs.append,
    )
    assert result["ok"] is True
    joined = "\n".join(logs)
    assert "Local Song — Local Artist [com.example.music]" in joined
    assert "synthetic_user" not in joined


def test_euterpe_auto_idle_skips_without_observed_playback():
    _reset_euterpe_state()

    def handler(request):
        if request["action"] == "media.now_playing":
            return {"playing": False, "track": None, "media_access": True}, "SUCCESS", None
        raise AssertionError("cold auto idle must not call notes.create or the network")

    transport = ScriptedTransport(handler)
    result = euterpe.run(
        ATSDK(transport=transport),
        {
            "music_apps": ["com.example.music"],
            "username": "synthetic_user",
            "idle_mode": "Text",
            "idle_text": "Idle",
            "_auto_sync": True,
        },
    )
    assert result["ok"] is True
    assert result.get("skipped") is True
    assert result["message"] == "Skipped idle update until playback is seen."
    assert actions(transport, "notes.create") == []
    assert actions(transport, "net.get_text") == []


def test_euterpe_cold_auto_idle_skips_when_media_status_unavailable_or_failed():
    _reset_euterpe_state()

    def unavailable_handler(request):
        if request["action"] == "media.now_playing":
            return {"playing": False, "track": None, "media_access": False}, "SUCCESS", None
        if request["action"] == "net.get_text":
            return {"text": feed_xml(track=False)}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(unavailable_handler)
    sdk = ATSDK(transport=transport)
    base = {
        "music_apps": ["com.example.music"],
        "username": "synthetic_user",
        "idle_mode": "Text",
        "idle_text": "Idle",
        "_auto_sync": True,
    }
    fallback_off = euterpe.run(sdk, dict(base, lastfm_fallback=False))
    assert fallback_off.get("skipped") is True
    assert actions(transport, "notes.create") == []
    assert actions(transport, "net.get_text") == []

    fallback_on = euterpe.run(sdk, dict(base, lastfm_fallback=True))
    assert fallback_on.get("skipped") is True
    assert len(actions(transport, "net.get_text")) == 1
    assert actions(transport, "notes.create") == []

    _reset_euterpe_state()

    def failing_media_handler(request):
        if request["action"] == "media.now_playing":
            raise RuntimeError("media status unavailable")
        if request["action"] == "net.get_text":
            raise AssertionError("fallback is disabled in this path")
        return {}, "SUCCESS", None

    failing_transport = ScriptedTransport(failing_media_handler)
    failed = euterpe.run(
        ATSDK(transport=failing_transport),
        dict(base, lastfm_fallback=False),
    )
    assert failed.get("skipped") is True
    assert actions(failing_transport, "notes.create") == []


def test_euterpe_idle_check_writes_after_local_playback_and_resets_observation():
    _reset_euterpe_state()
    playing = {"value": True}

    def handler(request):
        if request["action"] == "media.now_playing":
            if playing["value"]:
                return {
                    "playing": True,
                    "media_access": True,
                    "track": {
                        "title": "Local Song",
                        "artist": "Local Artist",
                        "album": "",
                        "package_name": "com.example.music",
                    },
                }, "SUCCESS", None
            return {
                "playing": False,
                "media_access": True,
                "track": None,
                "last_played_at_ms": 1798470000000,
            }, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    options = {
        "music_apps": ["com.example.music"],
        "lastfm_fallback": False,
        "playing_text": "Now {title}",
        "idle_mode": "Text",
        "idle_text": "Idle since {last_listened_at}",
        "_auto_sync": True,
    }
    first = euterpe.run(sdk, options)
    assert first["ok"] is True and first["playing"] is True
    assert euterpe._LOCAL_PLAYBACK_OBSERVED is True

    playing["value"] = False
    second = euterpe.run(sdk, dict(options, _idle_check=True))
    assert second["ok"] is True and second["playing"] is False
    assert len(actions(transport, "notes.create")) == 2
    assert euterpe._LOCAL_PLAYBACK_OBSERVED is False

    # A later cold fallback tick with no new playback must not overwrite the note again.
    euterpe._LAST_AUTO_SIGNATURE = None
    third = euterpe.run(sdk, {k: v for k, v in options.items()})
    assert third.get("skipped") is True
    assert len(actions(transport, "notes.create")) == 2


def test_euterpe_relative_idle_template_does_not_rewrite_on_every_poll(monkeypatch):
    _reset_euterpe_state()
    now = [1_800_000_000.0]
    monkeypatch.setattr(euterpe.time, "time", lambda: now[0])
    stored = int(now[0] * 1000) - 45 * 60_000

    def handler(request):
        action = request["action"]
        if action == "media.now_playing":
            return {"playing": False, "track": None, "media_access": False}, "SUCCESS", None
        if action == "net.get_text":
            return {"text": feed_xml(track=False)}, "SUCCESS", None
        if action == "misc.memory_retrieve":
            return {"value": stored, "found": True}, "SUCCESS", None
        if action == "misc.memory_save":
            return {"saved": True}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    options = {
        "username": "synthetic_user",
        "idle_mode": "Text",
        "idle_text": "Last listened {last_listened_mins} ago",
        "_auto_sync": True,
    }
    first = euterpe.run(sdk, options)
    assert first["ok"] is True
    created = actions(transport, "notes.create")
    assert len(created) == 1
    assert created[0]["payload"]["text"] == "Last listened 45 mins ago"

    now[0] += 300.0
    second = euterpe.run(sdk, options)
    assert second["ok"] is True and second.get("skipped") is True
    assert second["message"] == "Note already up to date."
    assert len(actions(transport, "notes.create")) == 1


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
    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    accepted = euterpe.run(sdk, options)
    assert accepted["ok"] is True
    assert not accepted.get("skipped")
    assert euterpe._LAST_LOCAL_TRACK is None
    assert len(actions(transport, "notes.create")) == 1

    feed.update(title="Old Song", artist="Old Artist")
    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    later = euterpe.run(sdk, options)
    assert later["ok"] is True
    assert not later.get("skipped")
    assert len(actions(transport, "notes.create")) == 2


def _reset_euterpe_state():
    euterpe._LAST_AUTO_SIGNATURE = None
    euterpe._LAST_AUTO_AT = 0.0
    euterpe._LAST_LOCAL_TRACK = None
    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    euterpe._LOCAL_PLAYBACK_OBSERVED = False


def _idle_handler(request):
    if request["action"] == "media.now_playing":
        return {"playing": False, "track": None}, "SUCCESS", None
    if request["action"] == "net.get_text":
        return {"text": feed_xml(track=False)}, "SUCCESS", None
    return {}, "SUCCESS", None


EXPECTED_COLORS = {
    "default": "default",
    "mint": {
        "text_color_hex": "#132020",
        "secondary_text_color_hex": "#132020",
        "background_color_hex": "#81fa8d",
        "activation_type": "eoy_2026_battery",
    },
    "disco": {
        "text_color_hex": "#132020",
        "secondary_text_color_hex": "#132020",
        "background_color_hex": "#ff3fd5",
        "activation_type": "eoy_2026_disco_ball",
    },
    "blue": {
        "text_color_hex": "#FFFFFF",
        "secondary_text_color_hex": "#FFFFFF",
        "background_color_hex": "#0A84FF",
        "activation_type": "user_led_customization",
    },
}


def test_euterpe_idle_text_gif_and_theme_manual_payload():
    _reset_euterpe_state()
    transport = ScriptedTransport(_idle_handler)
    sdk = ATSDK(transport=transport)
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "idle_mode": "Text + GIF + theme",
            "idle_text": "Taking a break",
            "idle_gif": {"gif_media_id": "dummy-gif", "is_sticker": False},
            "style": "disco",
            "visibility": "Friends",
            "comments_enabled": True,
        },
    )
    assert result["ok"] is True
    assert result["playing"] is False
    assert result["has_gif"] is True
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["text"] == "Taking a break"
    assert payload["gif"] == {"gif_media_id": "dummy-gif", "is_sticker": False}
    assert payload["color"] == EXPECTED_COLORS["disco"]
    assert payload["music"] is None


def test_euterpe_auto_idle_text_gif_theme_flows_persisted_gif_and_style():
    for style in ("mint", "blue"):
        _reset_euterpe_state()
        transport = ScriptedTransport(_idle_handler)
        sdk = ATSDK(transport=transport)
        result = euterpe.run(
            sdk,
            {
                "username": "synthetic_user",
                "idle_mode": "Text + GIF + theme",
                "idle_text": "Taking a break",
                "idle_gif": {"gif_media_id": "persisted-gif", "is_sticker": False},
                "style": style,
                "visibility": "Friends",
                "comments_enabled": True,
                "_auto_sync": True,
            },
        )
        assert result["ok"] is True
        assert result["playing"] is False
        assert result["has_gif"] is True
        created = actions(transport, "notes.create")
        assert len(created) == 1
        payload = created[0]["payload"]
        assert payload["text"] == "Taking a break"
        assert payload["gif"] == {"gif_media_id": "persisted-gif", "is_sticker": False}
        assert payload["color"] == EXPECTED_COLORS[style]
        assert payload["music"] is None


def test_euterpe_auto_idle_gif_mode_without_gif_degrades_to_text():
    _reset_euterpe_state()
    transport = ScriptedTransport(_idle_handler)
    sdk = ATSDK(transport=transport)
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "idle_mode": "GIF",
            "style": "default",
            "visibility": "Friends",
            "_auto_sync": True,
        },
    )
    assert result["ok"] is True
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["text"] == "Not listening to anything right now\nLast listened at never"
    assert payload["gif"] is None
    assert payload["color"] == "default"


def test_euterpe_plugin_self_check_all_idle_modes_styles_and_gif_presence():
    """Regression guard: every idle mode over default/theme/color with and without idle_gif."""
    styles = ("default", "mint", "blue")
    gif = {"gif_media_id": "dummy-gif", "is_sticker": False}
    required_payload_keys = {
        "text", "color", "music", "gif", "location", "visibility", "comments_enabled",
    }
    gif_modes = {"GIF", "Text + GIF", "GIF + theme", "Text + GIF + theme"}

    # With an idle GIF selected, every mode succeeds with the expected payload shape.
    for mode in euterpe.IDLE_MODES:
        for style in styles:
            _reset_euterpe_state()
            transport = ScriptedTransport(_idle_handler)
            sdk = ATSDK(transport=transport)
            result = euterpe.run(
                sdk,
                {
                    "username": "synthetic_user",
                    "idle_mode": mode,
                    "idle_text": "Idle text",
                    "idle_gif": dict(gif),
                    "style": style,
                    "visibility": "Friends",
                    "comments_enabled": True,
                },
            )
            assert result["ok"] is True, (mode, style, result)
            created = actions(transport, "notes.create")
            assert len(created) == 1, (mode, style)
            payload = created[0]["payload"]
            assert required_payload_keys <= set(payload), (mode, style)
            assert payload["text"] == "Idle text"
            assert payload["music"] is None
            assert payload["visibility"] == "FRIENDS"
            if mode in gif_modes:
                assert payload["gif"] == gif, (mode, style)
            else:
                assert payload["gif"] is None, (mode, style)
            if style == "default":
                # notes.create maps the named "gif" style to its protocol note_style 11.
                expected_color = 11 if mode in gif_modes else "default"
            else:
                expected_color = EXPECTED_COLORS[style]
            assert payload["color"] == expected_color, (mode, style)

    # Without an idle GIF, automatic runs still succeed (degrading to text) for GIF modes,
    # while manual runs return a structured validation error rather than raising.
    for mode in euterpe.IDLE_MODES:
        for style in styles:
            _reset_euterpe_state()
            transport = ScriptedTransport(_idle_handler)
            sdk = ATSDK(transport=transport)
            options = {
                "username": "synthetic_user",
                "idle_mode": mode,
                "idle_text": "Idle text",
                "style": style,
                "visibility": "Friends",
                "comments_enabled": True,
            }
            if mode in gif_modes:
                manual = euterpe.run(sdk, options)
                assert manual["ok"] is False, (mode, style)
                assert "gif" in manual["error"].lower()
                assert actions(transport, "notes.create") == []

                _reset_euterpe_state()
                auto_transport = ScriptedTransport(_idle_handler)
                auto = euterpe.run(
                    ATSDK(transport=auto_transport),
                    dict(options, _auto_sync=True),
                )
                assert auto["ok"] is True, (mode, style, auto)
                created = actions(auto_transport, "notes.create")
                assert len(created) == 1, (mode, style)
                payload = created[0]["payload"]
                assert required_payload_keys <= set(payload), (mode, style)
                assert payload["gif"] is None
                assert payload["text"] == "Idle text"
                expected_color = "default" if style == "default" else EXPECTED_COLORS[style]
                assert payload["color"] == expected_color, (mode, style)
            else:
                result = euterpe.run(sdk, options)
                assert result["ok"] is True, (mode, style, result)
                created = actions(transport, "notes.create")
                assert len(created) == 1, (mode, style)
                payload = created[0]["payload"]
                assert required_payload_keys <= set(payload), (mode, style)
                assert payload["gif"] is None
                assert payload["text"] == "Idle text"
                expected_color = "default" if style == "default" else EXPECTED_COLORS[style]
                assert payload["color"] == expected_color, (mode, style)


def test_euterpe_media_access_confirmed_stopped_goes_idle_without_lastfm_poll():
    euterpe._LAST_AUTO_SIGNATURE = None
    euterpe._LAST_AUTO_AT = 0.0
    euterpe._LAST_LOCAL_TRACK = None

    def handler(request):
        if request["action"] == "media.now_playing":
            return {"playing": False, "track": None, "media_access": True}, "SUCCESS", None
        if request["action"] == "net.get_text":
            raise AssertionError("confirmed stopped playback must not poll Last.fm feed")
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    result = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "music_apps": ["com.example.music"],
            "lastfm_fallback": False,
            "idle_mode": "Text + GIF + theme",
            "idle_text": "Not listening right now",
            "idle_gif": {"gif_media_id": "persisted-gif", "is_sticker": False},
            "style": "mint",
            "visibility": "Friends",
        },
    )
    assert result["ok"] is True
    assert result["playing"] is False
    assert actions(transport, "net.get_text") == []
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["text"] == "Not listening right now"
    assert payload["gif"] == {"gif_media_id": "persisted-gif", "is_sticker": False}
    assert payload["color"]["background_color_hex"] == "#81fa8d"


def test_euterpe_lastfm_fallback_is_opt_in_when_media_access_unavailable():
    def handler(request):
        if request["action"] == "media.now_playing":
            return {"playing": False, "track": None, "media_access": False}, "SUCCESS", None
        if request["action"] == "net.get_text":
            return {"text": feed_xml()}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    off = euterpe.run(
        sdk,
        {
            "username": "synthetic_user",
            "lastfm_fallback": False,
            "idle_mode": "Text",
            "idle_text": "Not listening right now",
        },
    )
    assert off["ok"] is True and off["playing"] is False
    assert actions(transport, "net.get_text") == []
    assert actions(transport, "notes.create")[0]["payload"]["text"] == "Not listening right now"

    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    on_transport = ScriptedTransport(handler)
    on = euterpe.run(
        ATSDK(transport=on_transport),
        {
            "username": "synthetic_user",
            "lastfm_fallback": True,
            "idle_mode": "Text",
            "idle_text": "Not listening right now",
        },
    )
    assert on["ok"] is True and on["playing"] is True
    assert len(actions(on_transport, "net.get_text")) == 1
    assert "Synthetic Track" in actions(on_transport, "notes.create")[0]["payload"]["text"]


def test_euterpe_works_without_username_when_local_media_or_idle():
    def playing_handler(request):
        if request["action"] == "media.now_playing":
            return {
                "playing": True,
                "media_access": True,
                "track": {
                    "title": "Local Song",
                    "artist": "Local Artist",
                    "album": "",
                    "package_name": "com.example.music",
                },
            }, "SUCCESS", None
        if request["action"] == "net.get_text":
            raise AssertionError("no feed poll when selected local app playing")
        return {}, "SUCCESS", None

    transport = ScriptedTransport(playing_handler)
    playing = euterpe.run(
        ATSDK(transport=transport),
        {
            "music_apps": ["com.example.music"],
            "lastfm_fallback": False,
            "visibility": "Friends",
        },
    )
    assert playing["ok"] is True and playing["playing"] is True
    assert "Local Song" in actions(transport, "notes.create")[0]["payload"]["text"]

    def idle_handler(request):
        if request["action"] == "media.now_playing":
            return {"playing": False, "media_access": True, "track": None}, "SUCCESS", None
        if request["action"] == "net.get_text":
            raise AssertionError("no feed poll when fallback disabled")
        return {}, "SUCCESS", None

    idle_transport = ScriptedTransport(idle_handler)
    idle = euterpe.run(
        ATSDK(transport=idle_transport),
        {
            "music_apps": ["com.example.music"],
            "lastfm_fallback": False,
            "idle_mode": "Text",
            "idle_text": "Not listening right now",
        },
    )
    assert idle["ok"] is True and idle["playing"] is False
    assert actions(idle_transport, "notes.create")[0]["payload"]["text"] == "Not listening right now"


def test_euterpe_blank_username_errors_only_when_fallback_is_actually_used():
    def handler(request):
        if request["action"] == "media.now_playing":
            return {"playing": False, "track": None, "media_access": False}, "SUCCESS", None
        if request["action"] == "net.get_text":
            raise AssertionError("must validate username before network fetch")
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    result = euterpe.run(
        sdk,
        {"lastfm_fallback": True, "idle_mode": "Text", "idle_text": "Not listening right now"},
    )
    assert result["ok"] is False
    assert "last.fm username" in result["error"].lower()
    assert actions(transport, "net.get_text") == []
    assert actions(transport, "notes.create") == []


def test_last_listened_template_formatting_is_exact():
    now = 1_700_000_000_000
    minute = 60_000
    assert euterpe._format_last_listened_hm(None, now) == "never"
    assert euterpe._format_last_listened_mins(None, now) == "never"
    assert euterpe._format_last_listened_hm(now - 45 * minute, now) == "45 mins"
    assert euterpe._format_last_listened_mins(now - 45 * minute, now) == "45 mins"
    assert euterpe._format_last_listened_hm(now - 1 * minute, now) == "1 min"
    assert euterpe._format_last_listened_mins(now - 1 * minute, now) == "1 min"
    assert euterpe._format_last_listened_hm(now - 60 * minute, now) == "1 hour 0 mins"
    assert euterpe._format_last_listened_mins(now - 60 * minute, now) == "60 mins"
    assert euterpe._format_last_listened_hm(now - 61 * minute, now) == "1 hour 1 min"
    assert euterpe._format_last_listened_mins(now - 61 * minute, now) == "61 mins"
    assert euterpe._format_last_listened_hm(now - 135 * minute, now) == "2 hours 15 mins"
    assert euterpe._format_last_listened_mins(now - 135 * minute, now) == "135 mins"
    assert euterpe._format_last_listened_hm(now + 5 * minute, now) == "0 mins"
    assert euterpe._format_last_listened_mins(now + 5 * minute, now) == "0 mins"
    assert euterpe._format_idle_text(
        "Last listened {last_listened_hm} ago ({last_listened_mins}).",
        now - 135 * minute,
        now,
    ) == "Last listened 2 hours 15 mins ago (135 mins)."
    assert euterpe._format_idle_text(
        "Last listened {last_listened_hm} / {last_listened_mins}",
        None,
        now,
    ) == "Last listened never / never"


def test_euterpe_idle_text_uses_persisted_last_listened_memory():
    _reset_euterpe_state()
    now_ms = int(time.time() * 1000)
    stored = now_ms - 135 * 60_000 - 20_000
    memory = {"last_listened_at_ms": stored}

    def handler(request):
        action = request["action"]
        if action == "media.now_playing":
            return {"playing": False, "track": None, "media_access": True}, "SUCCESS", None
        if action == "misc.memory_retrieve":
            return {"value": memory.get("last_listened_at_ms"), "found": True}, "SUCCESS", None
        if action == "misc.memory_save":
            memory["last_listened_at_ms"] = request["payload"]["value"]
            return {"saved": True}, "SUCCESS", None
        if action == "net.get_text":
            raise AssertionError("confirmed stopped playback must not poll Last.fm")
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    result = euterpe.run(
        ATSDK(transport=transport),
        {
            "username": "",
            "lastfm_fallback": False,
            "idle_mode": "Text",
            "idle_text": "Last listened {last_listened_hm} ago ({last_listened_mins}).",
        },
    )
    assert result["ok"] is True and result["playing"] is False
    text = actions(transport, "notes.create")[0]["payload"]["text"]
    assert text == "Last listened 2 hours 15 mins ago (135 mins)."


def test_euterpe_local_playback_uses_host_stop_timestamp_and_persists_memory():
    _reset_euterpe_state()
    memory = {}
    state = {"playing": True, "last_played": None}
    stop_ms = int(time.time() * 1000) - 45 * 60_000 - 20_000

    def handler(request):
        action = request["action"]
        if action == "media.now_playing":
            if state["playing"]:
                return {"playing": True, "media_access": True, "track": {"title": "Local Song", "artist": "Local Artist", "album": "", "package_name": "com.example.music"}}, "SUCCESS", None
            return {"playing": False, "media_access": True, "last_played_at_ms": state["last_played"], "track": None}, "SUCCESS", None
        if action == "misc.memory_retrieve":
            return {"value": memory.get("last_listened_at_ms"), "found": "last_listened_at_ms" in memory}, "SUCCESS", None
        if action == "misc.memory_save":
            memory["last_listened_at_ms"] = request["payload"]["value"]
            return {"saved": True}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    playing = euterpe.run(
        sdk,
        {
            "username": "",
            "music_apps": ["com.example.music"],
            "lastfm_fallback": False,
            "playing_text": "Now {title}",
            "idle_mode": "Text",
            "idle_text": "Idle",
        },
    )
    assert playing["ok"] is True and playing["playing"] is True
    saved_playing = actions(transport, "misc.memory_save")[-1]["payload"]["value"]
    assert abs(saved_playing - int(time.time() * 1000)) < 60_000

    state["playing"] = False
    state["last_played"] = stop_ms
    idle = euterpe.run(
        sdk,
        {
            "username": "",
            "music_apps": ["com.example.music"],
            "lastfm_fallback": False,
            "idle_mode": "Text",
            "idle_text": "Last listened {last_listened_hm} ago ({last_listened_mins}).",
        },
    )
    assert idle["ok"] is True and idle["playing"] is False
    text = actions(transport, "notes.create")[-1]["payload"]["text"]
    assert text == "Last listened 45 mins ago (45 mins).", text
    assert memory["last_listened_at_ms"] == stop_ms


def test_euterpe_lastfm_feed_pubdate_sets_last_listened_timestamp():
    _reset_euterpe_state()
    memory = {}
    published = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=135)

    def handler(request):
        action = request["action"]
        if action == "media.now_playing":
            return {"playing": False, "media_access": False, "track": None}, "SUCCESS", None
        if action == "misc.memory_retrieve":
            return {"value": memory.get("last_listened_at_ms"), "found": "last_listened_at_ms" in memory}, "SUCCESS", None
        if action == "misc.memory_save":
            memory["last_listened_at_ms"] = request["payload"]["value"]
            return {"saved": True}, "SUCCESS", None
        if action == "net.get_text":
            return {"text": feed_xml(pub_date=format_datetime(published))}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    result = euterpe.run(
        ATSDK(transport=transport),
        {
            "username": "synthetic_user",
            "lastfm_fallback": True,
            "playing_text": "Now {title}",
            "idle_mode": "Text",
            "idle_text": "Idle",
        },
    )
    assert result["ok"] is True and result["playing"] is False
    expected_ms = int(published.timestamp() * 1000)
    assert memory["last_listened_at_ms"] == expected_ms
    assert actions(transport, "misc.memory_save")[-1]["payload"]["value"] == expected_ms
    assert actions(transport, "notes.find_music") == []
    payload = actions(transport, "notes.create")[0]["payload"]
    assert payload["text"] == "Idle"
    assert payload["music"] is None


def test_euterpe_lastfm_recent_scrobble_updates_idle_last_listened_only():
    _reset_euterpe_state()
    old_tz = os.environ.get("TZ")
    os.environ["TZ"] = "Asia/Kolkata"
    time.tzset()
    try:
        memory = {}
        published = datetime(2026, 12, 31, 21, 3, 0, tzinfo=timezone.utc)  # 1 Jan 2027, 02:33 IST
        pub_date = format_datetime(published)
        logs = []

        def handler(request):
            action = request["action"]
            if action == "media.now_playing":
                return {"playing": False, "media_access": False, "track": None}, "SUCCESS", None
            if action == "misc.memory_retrieve":
                return {"value": memory.get("last_listened_at_ms"), "found": "last_listened_at_ms" in memory}, "SUCCESS", None
            if action == "misc.memory_save":
                memory["last_listened_at_ms"] = request["payload"]["value"]
                return {"saved": True}, "SUCCESS", None
            if action == "notes.find_music":
                raise AssertionError("recent scrobble fallback must not attach music")
            if action == "net.get_text":
                return {
                    "text": feed_xml(
                        artist="Hollow Coves",
                        title="Be Alright",
                        pub_date=pub_date,
                    )
                }, "SUCCESS", None
            return {}, "SUCCESS", None

        transport = ScriptedTransport(handler)
        result = euterpe.run(
            ATSDK(transport=transport),
            {
                "username": "synthetic_user",
                "playing_text": "Currently listening to {title} — {artist}",
                "idle_mode": "Text",
                "idle_text": "Not listening to anything right now\nLast listened at {last_listened_at}",
                "attach_music": True,
                "visibility": "Friends",
            },
            log=logs.append,
        )
        assert result["ok"] is True
        assert result["playing"] is False
        assert result["has_music"] is False
        assert actions(transport, "notes.find_music") == []
        payload = actions(transport, "notes.create")[0]["payload"]
        assert payload["text"] == "Not listening to anything right now\nLast listened at 1 jan 2:33 AM"
        assert "Be Alright" not in payload["text"]
        assert "Hollow Coves" not in payload["text"]
        assert "Currently listening" not in payload["text"]
        assert payload["music"] is None
        assert memory["last_listened_at_ms"] == int(published.timestamp() * 1000)
        joined = "\n".join(logs)
        assert "Latest Last.fm recent scrobble" in joined
        assert "Be Alright — Hollow Coves" in joined
        assert "not now playing" in joined
        assert "synthetic_user" not in joined
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()


def test_euterpe_lastfm_recent_scrobble_repeated_auto_sync_no_rewrite():
    _reset_euterpe_state()
    memory = {}
    saves = []
    published = datetime(2026, 12, 31, 21, 3, 0, tzinfo=timezone.utc)
    feed = {"pub_date": format_datetime(published)}

    def handler(request):
        action = request["action"]
        if action == "media.now_playing":
            return {"playing": False, "media_access": False, "track": None}, "SUCCESS", None
        if action == "misc.memory_retrieve":
            return {"value": memory.get("last_listened_at_ms"), "found": "last_listened_at_ms" in memory}, "SUCCESS", None
        if action == "misc.memory_save":
            memory["last_listened_at_ms"] = request["payload"]["value"]
            saves.append(memory["last_listened_at_ms"])
            return {"saved": True}, "SUCCESS", None
        if action == "net.get_text":
            return {
                "text": feed_xml(
                    artist="Hollow Coves",
                    title="Be Alright",
                    pub_date=feed["pub_date"],
                )
            }, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    options = {
        "username": "synthetic_user",
        "idle_mode": "Text",
        "idle_text": "Not listening to anything right now\nLast listened at {last_listened_at}",
        "_auto_sync": True,
    }
    first = euterpe.run(sdk, options)
    assert first["ok"] is True and first["playing"] is False
    created = actions(transport, "notes.create")
    assert len(created) == 1
    first_text = created[0]["payload"]["text"]
    assert "Last listened at " in first_text
    assert "Be Alright" not in first_text
    assert saves == [int(published.timestamp() * 1000)]

    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    second = euterpe.run(sdk, options)
    assert second["ok"] is True
    assert second.get("skipped") is True
    assert second["message"] == "Note already up to date."
    assert len(actions(transport, "notes.create")) == 1
    assert saves == [int(published.timestamp() * 1000)]

    # A genuinely newer scrobble updates the idle note once with the new timestamp.
    published = published + timedelta(minutes=5)
    feed["pub_date"] = format_datetime(published)
    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    third = euterpe.run(sdk, options)
    assert third["ok"] is True
    assert not third.get("skipped")
    created = actions(transport, "notes.create")
    assert len(created) == 2
    assert created[1]["payload"]["text"] != first_text
    assert saves[-1] == int(published.timestamp() * 1000)


def test_euterpe_static_idle_text_does_not_rewrite_for_timestamp_only_change():
    _reset_euterpe_state()
    memory = {}
    state = {"last_played": 1_800_000_000_000}

    def handler(request):
        action = request["action"]
        if action == "media.now_playing":
            return {
                "playing": False,
                "media_access": True,
                "track": None,
                "last_played_at_ms": state["last_played"],
            }, "SUCCESS", None
        if action == "misc.memory_retrieve":
            return {"value": memory.get("last_listened_at_ms"), "found": "last_listened_at_ms" in memory}, "SUCCESS", None
        if action == "misc.memory_save":
            memory["last_listened_at_ms"] = request["payload"]["value"]
            return {"saved": True}, "SUCCESS", None
        if action == "net.get_text":
            raise AssertionError("confirmed stopped playback must not poll Last.fm")
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    options = {
        "music_apps": ["com.example.music"],
        "lastfm_fallback": False,
        "idle_mode": "Text",
        "idle_text": "Taking a break",
        "_auto_sync": True,
        "_idle_check": True,
    }
    first = euterpe.run(sdk, options)
    assert first["ok"] is True and first["playing"] is False
    assert len(actions(transport, "notes.create")) == 1

    state["last_played"] += 120_000
    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    second = euterpe.run(sdk, options)
    assert second["ok"] is True
    assert second.get("skipped") is True
    assert second["message"] == "Note already up to date."
    assert len(actions(transport, "notes.create")) == 1
    assert memory["last_listened_at_ms"] == state["last_played"]


def test_lastfm_parser_handles_item_order_and_nowplaying_variants():
    now_after_scrobble = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:lfm="https://www.last.fm/api">
  <channel>
    <title>synthetic_user - recent tracks</title>
    <item>
      <title>Synthetic Artist - Older Track</title>
      <pubDate>Sun, 27 Dec 2026 10:00:00 GMT</pubDate>
      <lfm:artist>Synthetic Artist</lfm:artist>
      <lfm:track>Older Track</lfm:track>
    </item>
    <item>
      <title>Synthetic Artist - Live Track</title>
      <lfm:artist>Synthetic Artist</lfm:artist>
      <lfm:track>Live Track</lfm:track>
    </item>
  </channel>
</rss>"""
    parsed = euterpe._extract_track(now_after_scrobble, username="synthetic_user")
    assert parsed["title"] == "Live Track"
    assert parsed["now_playing"] is True
    assert parsed["published_at_ms"] is None

    attr_now = """<?xml version="1.0"?>
<rss version="2.0" xmlns:lfm="https://www.last.fm/api"><channel><title>synthetic_user - recent tracks</title>
  <item nowPlaying="true">
    <title>Synthetic Artist - Flagged Track</title>
    <pubDate>Sun, 27 Dec 2026 10:00:00 GMT</pubDate>
    <lfm:artist>Synthetic Artist</lfm:artist>
    <lfm:track>Flagged Track</lfm:track>
  </item>
</channel></rss>"""
    parsed = euterpe._extract_track(attr_now, username="synthetic_user")
    assert parsed["title"] == "Flagged Track"
    assert parsed["now_playing"] is True
    assert parsed["published_at_ms"] is None

    child_now = """<?xml version="1.0"?>
<rss version="2.0" xmlns:lfm="https://www.last.fm/api"><channel><title>synthetic_user - recent tracks</title>
  <item>
    <title>Synthetic Artist - Child Flagged</title>
    <pubDate>Sun, 27 Dec 2026 10:00:00 GMT</pubDate>
    <lfm:nowplaying>true</lfm:nowplaying>
    <lfm:artist>Synthetic Artist</lfm:artist>
    <lfm:track>Child Flagged</lfm:track>
  </item>
</channel></rss>"""
    parsed = euterpe._extract_track(child_now, username="synthetic_user")
    assert parsed["title"] == "Child Flagged"
    assert parsed["now_playing"] is True

    bad_date = euterpe._extract_track(feed_xml(pub_date="not a date"), username="synthetic_user")
    assert bad_date["now_playing"] is False
    assert bad_date["published_at_ms"] is None


def test_last_listened_wall_clock_formats_12h_and_24h_in_local_timezone():
    tz = timezone(timedelta(hours=5, minutes=30))
    cases = [
        (datetime(2026, 12, 3, 16, 54, tzinfo=tz), "3 dec 4:54 PM", "3 dec 16:54"),
        (datetime(2026, 12, 3, 4, 5, tzinfo=tz), "3 dec 4:05 AM", "3 dec 04:05"),
        (datetime(2026, 1, 1, 0, 5, tzinfo=tz), "1 jan 12:05 AM", "1 jan 00:05"),
        (datetime(2026, 12, 3, 12, 7, tzinfo=tz), "3 dec 12:07 PM", "3 dec 12:07"),
        (datetime(2026, 9, 9, 23, 0, tzinfo=tz), "9 sep 11:00 PM", "9 sep 23:00"),
    ]
    for dt, expected12, expected24 in cases:
        ts_ms = int(dt.timestamp() * 1000)
        assert euterpe._format_last_listened_at(ts_ms, tz=tz) == expected12
        assert euterpe._format_last_listened_at_24(ts_ms, tz=tz) == expected24
    assert euterpe._format_last_listened_at(None) == "never"
    assert euterpe._format_last_listened_at_24(None) == "never"
    assert euterpe._format_last_listened_at(0) == "never"
    assert euterpe._format_last_listened_at_24(0) == "never"


def test_last_listened_wall_clock_formats_differs_by_timezone():
    instant = int(datetime(2026, 12, 3, 22, 30, tzinfo=timezone.utc).timestamp() * 1000)
    utc = timezone.utc
    plus2 = timezone(timedelta(hours=2))
    assert euterpe._format_last_listened_at(instant, tz=utc) == "3 dec 10:30 PM"
    assert euterpe._format_last_listened_at_24(instant, tz=utc) == "3 dec 22:30"
    assert euterpe._format_last_listened_at(instant, tz=plus2) == "4 dec 12:30 AM"
    assert euterpe._format_last_listened_at_24(instant, tz=plus2) == "4 dec 00:30"


def test_idle_text_substitutes_wall_clock_variables_and_never_fallback():
    tz = timezone(timedelta(hours=5, minutes=30))
    ts_ms = int(datetime(2026, 12, 3, 16, 54, tzinfo=tz).timestamp() * 1000)
    now_ms = ts_ms + 135 * 60_000
    assert euterpe._format_idle_text(
        "Last heard {last_listened_at} ({last_listened_at_24}); {last_listened_hm} / {last_listened_mins}",
        ts_ms,
        now_ms,
        tz=tz,
    ) == "Last heard 3 dec 4:54 PM (3 dec 16:54); 2 hours 15 mins / 135 mins"
    assert euterpe._format_idle_text(
        "Last heard {last_listened_at} / {last_listened_at_24} / {last_listened_hm} / {last_listened_mins}",
        None,
        now_ms,
        tz=tz,
    ) == "Last heard never / never / never / never"
    assert euterpe._format_idle_text(
        euterpe.DEFAULT_IDLE_TEXT,
        None,
        now_ms,
        tz=tz,
    ) == "Not listening to anything right now\nLast listened at never"


def test_format_text_and_idle_text_preserve_newlines_and_only_trim():
    assert euterpe._format_text(
        "  Line one {title}\nLine two — {artist}\n\n{album}  ",
        {"title": "Song", "artist": "Artist", "album": "Album"},
    ) == "Line one Song\nLine two — Artist\n\nAlbum"
    assert euterpe._format_idle_text(
        "  Not listening\nLast heard {last_listened_at}\n{last_listened_at_24}  ",
        None,
        0,
    ) == "Not listening\nLast heard never\nnever"


def test_euterpe_run_sends_newlines_in_playing_and_idle_text():
    def playing_handler(request):
        if request["action"] == "media.now_playing":
            return {
                "playing": True,
                "media_access": True,
                "track": {
                    "title": "Synthetic Track",
                    "artist": "Synthetic Artist",
                    "album": "",
                    "package_name": "com.example.music",
                },
            }, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(playing_handler)
    playing = euterpe.run(
        ATSDK(transport=transport),
        {
            "music_apps": ["com.example.music"],
            "playing_text": "  Now playing\n{title} — {artist}\n  ",
            "style": "default",
            "visibility": "Friends",
        },
    )
    assert playing["ok"] is True
    assert actions(transport, "notes.create")[0]["payload"]["text"] == "Now playing\nSynthetic Track — Synthetic Artist"

    def idle_handler(request):
        if request["action"] == "media.now_playing":
            return {"playing": False, "media_access": True, "track": None}, "SUCCESS", None
        return {}, "SUCCESS", None

    song_idle_transport = ScriptedTransport(idle_handler)
    idle = euterpe.run(
        ATSDK(transport=song_idle_transport),
        {
            "music_apps": ["com.example.music"],
            "lastfm_fallback": False,
            "idle_mode": "Text",
            "idle_text": "  Not listening\nLast listened at {last_listened_at}\n  ",
            "visibility": "Friends",
        },
    )
    assert idle["ok"] is True
    assert actions(song_idle_transport, "notes.create")[0]["payload"]["text"] == "Not listening\nLast listened at never"


def test_euterpe_ignores_local_media_from_unselected_or_no_apps():
    def local_media_handler(request):
        if request["action"] == "media.now_playing":
            return {
                "playing": True,
                "media_access": True,
                "track": {
                    "title": "Local Song",
                    "artist": "Local Artist",
                    "album": "",
                    "package_name": "com.other.player",
                },
            }, "SUCCESS", None
        if request["action"] == "net.get_text":
            return {"text": feed_xml()}, "SUCCESS", None
        return {}, "SUCCESS", None

    # Selected app does not match the playing package: ignore local and use Last.fm.
    transport = ScriptedTransport(local_media_handler)
    result = euterpe.run(
        ATSDK(transport=transport),
        {
            "music_apps": ["com.example.music"],
            "username": "synthetic_user",
            "visibility": "Friends",
        },
    )
    assert result["ok"] is True
    assert "Local Song" not in actions(transport, "notes.create")[0]["payload"]["text"]
    assert "Synthetic Track" in actions(transport, "notes.create")[0]["payload"]["text"]
    assert len(actions(transport, "net.get_text")) == 1
    assert all("com.other.player" not in line for line in (result.get("logs") or []))

    # No selected apps: local media is not used even when playing, Last.fm is used.
    euterpe._LAST_LIVE_LOOKUP_AT_MS = 0
    no_apps_transport = ScriptedTransport(local_media_handler)
    no_apps = euterpe.run(
        ATSDK(transport=no_apps_transport),
        {"username": "synthetic_user", "visibility": "Friends"},
    )
    assert no_apps["ok"] is True
    assert "Local Song" not in actions(no_apps_transport, "notes.create")[0]["payload"]["text"]
    assert "Synthetic Track" in actions(no_apps_transport, "notes.create")[0]["payload"]["text"]


def test_euterpe_selected_app_preferred_even_when_fallback_default_on():
    def handler(request):
        if request["action"] == "media.now_playing":
            return {
                "playing": True,
                "media_access": True,
                "track": {
                    "title": "Local Win",
                    "artist": "Local Artist",
                    "album": "",
                    "package_name": "com.example.music",
                },
            }, "SUCCESS", None
        if request["action"] == "net.get_text":
            raise AssertionError("selected local app must not wait for Last.fm")
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    result = euterpe.run(
        ATSDK(transport=transport),
        {"music_apps": ["com.example.music"], "visibility": "Friends"},
    )
    assert result["ok"] is True
    assert result["playing"] is True
    assert actions(transport, "net.get_text") == []
    assert "Local Win" in actions(transport, "notes.create")[0]["payload"]["text"]


def test_lastfm_live_now_playing_row_detected_without_pubdate_and_validates_channel():
    live_feed = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:lfm="https://www.last.fm/api">
  <channel>
    <title>synthetic_user - recent tracks</title>
    <item>
      <title>Synthetic Artist - Live Track</title>
      <lfm:artist>Synthetic Artist</lfm:artist>
      <lfm:track>Live Track</lfm:track>
      <lfm:album>Live Album</lfm:album>
    </item>
    <item>
      <title>Synthetic Artist - Older Track</title>
      <pubDate>Sun, 27 Dec 2026 10:00:00 GMT</pubDate>
      <lfm:artist>Synthetic Artist</lfm:artist>
      <lfm:track>Older Track</lfm:track>
      <lfm:album>Older Album</lfm:album>
    </item>
  </channel>
</rss>"""
    track = euterpe._extract_track(live_feed, username="synthetic_user")
    assert track["title"] == "Live Track"
    assert track["artist"] == "Synthetic Artist"
    assert track["album"] == "Live Album"
    assert track["now_playing"] is True
    assert track["published_at_ms"] is None

    scrobbled = euterpe._extract_track(feed_xml(pub_date="Sun, 27 Dec 2026 10:00:00 GMT"), username="synthetic_user")
    assert scrobbled["title"] == "Synthetic Track"
    assert scrobbled["now_playing"] is False
    assert isinstance(scrobbled["published_at_ms"], int)

    for bad_xml in (
        feed_xml(username="other_user"),
        feed_xml(channel_title="synthetic_user - the end"),
        """<?xml version="1.0"?><rss version="2.0"><channel><title>synthetic_user - recent tracks</title><item></item></channel></rss>""",
    ):
        try:
            parsed = euterpe._extract_track(bad_xml, username="synthetic_user")
            assert parsed is None
        except ValueError:
            pass

    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": live_feed}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    result = euterpe.run(
        ATSDK(transport=transport),
        {"username": "synthetic_user", "visibility": "Friends"},
    )
    assert result["ok"] is True
    assert "Live Track" in actions(transport, "notes.create")[0]["payload"]["text"]
    url = actions(transport, "net.get_text")[0]["payload"]["url"]
    assert "cb=" in url


def test_lastfm_lookup_is_throttled_for_tight_media_changes():
    def handler(request):
        if request["action"] == "net.get_text":
            return {"text": feed_xml()}, "SUCCESS", None
        return {}, "SUCCESS", None

    transport = ScriptedTransport(handler)
    sdk = ATSDK(transport=transport)
    options = {"username": "synthetic_user", "visibility": "Friends"}
    first = euterpe.run(sdk, options)
    assert first["ok"] is True
    assert len(actions(transport, "net.get_text")) == 1

    second = euterpe.run(sdk, options)
    assert second["ok"] is True
    assert second.get("skipped") is True
    assert len(actions(transport, "net.get_text")) == 1

    euterpe._LAST_LIVE_LOOKUP_AT_MS = int(time.time() * 1000) - euterpe.LIVE_LOOKUP_MIN_INTERVAL_MS - 1
    third = euterpe.run(sdk, options)
    assert third["ok"] is True
    assert not third.get("skipped")
    assert len(actions(transport, "net.get_text")) == 2
