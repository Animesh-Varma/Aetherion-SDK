import json
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from aetherion import AetherionSDK as ATSDK
from aetherion.core.transport import BaseTransport, MockTransport


class RecordingTransport(BaseTransport):
    """Captures the last action request without printing or side effects."""

    def __init__(self):
        self.requests = []

    def send(self, request):
        self.requests.append(request)
        return {
            "request_id": request.get("request_id"),
            "status": "SUCCESS",
            "data": {"mocked": True},
            "error_message": None,
        }


def make_sdk():
    transport = RecordingTransport()
    return ATSDK(transport=transport), transport


def run_request(action):
    sdk, transport = make_sdk()
    response = action(sdk)
    assert response["status"] == "SUCCESS"
    assert len(transport.requests) == 1
    return response, transport.requests[0]


def test_create_defaults_and_envelope():
    response, request = run_request(lambda sdk: sdk.notes.create(text="Hello note"))

    assert request["action"] == "notes.create"
    assert request["action_type"] == "WRITE"
    assert request["priority"] == "STANDARD"
    assert request["request_id"] == response["request_id"]
    assert isinstance(request["timestamp"], float)

    payload = request["payload"]
    assert payload == {
        "text": "Hello note",
        "color": "default",
        "music": None,
        "visibility": "ALL",
        "gif": None,
        "location": None,
        "comments_enabled": None,
    }
    # The payload must remain plain JSON data for the host transport.
    json.dumps(request)


@pytest.mark.parametrize(
    "color, expected",
    [
        (0, 0),
        (11, 11),
        ("5", 5),
        ("default", "default"),
        ("Default", "default"),
        ("text", 0),
        ("MUSIC", 1),
        ("location", 5),
        ("gif", 11),
        (None, "default"),
    ],
)
def test_create_color_simple_forms(color, expected):
    _, request = run_request(
        lambda sdk: sdk.notes.create(text="Colored note", color=color)
    )
    assert request["payload"]["color"] == expected


def test_create_color_structured_mapping_preserves_fields_and_extra_theme_keys():
    customization = {
        "text_color_hex": "#112233",
        "secondary_text_color_hex": "#445566",
        "font_style": None,
        "activation_type": "dummy_activation",
        "customization_id": None,
        "custom_emoji": None,
        "background_color_hex": "#778899",
        "stroke_color": "#aabbcc",
        "background_color_gradient_hexes": ["#111111", "#222222"],
    }
    _, request = run_request(
        lambda sdk: sdk.notes.create(text="Custom note", color=customization)
    )

    assert request["payload"]["color"] == customization
    assert request["payload"]["color"] is not customization


@dataclass
class ColorStub:
    text_color_hex: str
    secondary_text_color_hex: str
    font_style: object = None
    activation_type: str = "dummy_activation"
    customization_id: object = None
    custom_emoji: object = None
    background_color_hex: str = "#778899"


def test_create_color_accepts_dataclass_and_namespace_objects():
    obj = ColorStub(
        text_color_hex="#112233",
        secondary_text_color_hex="#445566",
        background_color_hex="#778899",
    )
    expected = {
        "text_color_hex": "#112233",
        "secondary_text_color_hex": "#445566",
        "font_style": None,
        "activation_type": "dummy_activation",
        "customization_id": None,
        "custom_emoji": None,
        "background_color_hex": "#778899",
    }

    _, request = run_request(
        lambda sdk: sdk.notes.create(text="Dataclass note", color=obj)
    )
    assert request["payload"]["color"] == expected

    namespace = SimpleNamespace(**expected)
    _, request = run_request(
        lambda sdk: sdk.notes.create(text="Namespace note", color=namespace)
    )
    assert request["payload"]["color"] == expected


def test_create_music_structured_mapping_with_empty_text():
    music = {
        "start_time": 1200,
        "audio_cluster_id": "dummy-cluster-id",
        "selected_lyrics": None,
        "duration": 30000,
        "audio_asset_id": "dummy-asset-id",
        "audio_apply_source": 15,
        "browse_session_id": "dummy-browse-session-id",
        "alacorn_session_id": "dummy-alacorn-session-id",
    }
    _, request = run_request(
        lambda sdk: sdk.notes.create(
            text="",
            color="music",
            music=music,
            visibility="CLOSE_FRIENDS",
            comments_enabled=False,
        )
    )

    payload = request["payload"]
    assert payload["text"] == ""
    assert payload["color"] == 1
    assert payload["music"] == music
    assert payload["visibility"] == "CLOSE_FRIENDS"
    assert payload["comments_enabled"] is False


def test_create_music_structured_object_and_optional_fields():
    music = SimpleNamespace(
        start_time=1500,
        audio_cluster_id="dummy-cluster-id",
        selected_lyrics="dummy lyrics line",
        duration=45000,
        audio_asset_id="dummy-asset-id",
        audio_apply_source=15,
        browse_session_id="dummy-browse-session-id",
        alacorn_session_id="dummy-alacorn-session-id",
    )
    _, request = run_request(
        lambda sdk: sdk.notes.create(text="Music caption", music=music)
    )

    assert request["payload"]["music"] == {
        "start_time": 1500,
        "audio_cluster_id": "dummy-cluster-id",
        "selected_lyrics": "dummy lyrics line",
        "duration": 45000,
        "audio_asset_id": "dummy-asset-id",
        "audio_apply_source": 15,
        "browse_session_id": "dummy-browse-session-id",
        "alacorn_session_id": "dummy-alacorn-session-id",
    }


@pytest.mark.parametrize("is_sticker", [None, True, False])
def test_create_gif_structured_payload(is_sticker):
    gif = {"gif_media_id": "dummy-gif-media-id", "is_sticker": is_sticker}
    _, request = run_request(
        lambda sdk: sdk.notes.create(text="", color="gif", gif=gif)
    )

    assert request["payload"]["gif"] == gif
    assert request["payload"]["text"] == ""
    assert request["payload"]["color"] == 11


def test_create_location_structured_payload():
    location = {
        "location_id": "dummy-location-id",
        "location_id_type": "META_PLACE_ID",
        "latitude": 12.345,
        "longitude": -67.89,
    }
    _, request = run_request(
        lambda sdk: sdk.notes.create(
            text="Location caption", color="location", location=location
        )
    )

    payload = request["payload"]
    assert payload["location"] == location
    assert payload["color"] == 5
    assert payload["location"]["latitude"] == 12.345
    assert payload["location"]["longitude"] == -67.89


@pytest.mark.parametrize(
    "visibility, expected",
    [
        ("ALL", "ALL"),
        ("FRIENDS", "FRIENDS"),
        ("CLOSE_FRIENDS", "CLOSE_FRIENDS"),
        ("close_friends", "CLOSE_FRIENDS"),
        ("close friends", "CLOSE_FRIENDS"),
        ("close-friends", "CLOSE_FRIENDS"),
        (None, "ALL"),
    ],
)
def test_create_visibility_normalization(visibility, expected):
    _, request = run_request(
        lambda sdk: sdk.notes.create(text="Visibility note", visibility=visibility)
    )
    assert request["payload"]["visibility"] == expected


def test_create_comments_enabled_and_extra_options():
    _, request = run_request(
        lambda sdk: sdk.notes.create(
            text="Options note",
            comments_enabled=True,
            external_content_uri="dummy://content",
            external_attribution_url="dummy://attribution",
        )
    )

    payload = request["payload"]
    assert payload["comments_enabled"] is True
    assert payload["external_content_uri"] == "dummy://content"
    assert payload["external_attribution_url"] == "dummy://attribution"


def test_parse_defaults_and_action_type():
    _, request = run_request(lambda sdk: sdk.notes.parse())

    assert request["action"] == "notes.parse"
    assert request["action_type"] == "READ"
    assert request["payload"] == {
        "target_username": None,
        "target_user_id": None,
        "scope": "profile",
    }


def test_parse_targets_and_scopes():
    _, request = run_request(
        lambda sdk: sdk.notes.parse(target_username="dummy_user")
    )
    assert request["payload"]["target_username"] == "dummy_user"
    assert request["payload"]["target_user_id"] is None
    assert request["payload"]["scope"] == "profile"

    _, request = run_request(
        lambda sdk: sdk.notes.parse(
            target_user_id="12345678901", scope="inbox_tray"
        )
    )
    assert request["payload"]["target_username"] is None
    assert request["payload"]["target_user_id"] == "12345678901"
    assert request["payload"]["scope"] == "inbox_tray"

    _, request = run_request(lambda sdk: sdk.notes.parse(scope="OWN"))
    assert request["payload"]["scope"] == "own"


def test_parse_rejects_unknown_scope():
    sdk, transport = make_sdk()
    with pytest.raises(ValueError):
        sdk.notes.parse(scope="unknown")
    assert transport.requests == []


def test_delete_no_arg_compatibility():
    _, request = run_request(lambda sdk: sdk.notes.delete())

    assert request["action"] == "notes.delete"
    assert request["action_type"] == "WRITE"
    assert request["payload"] == {"note_id": None}


def test_delete_explicit_note_id_and_item_id_alias():
    _, request = run_request(lambda sdk: sdk.notes.delete(note_id="dummy-note-id"))
    assert request["action"] == "notes.delete"
    assert request["action_type"] == "WRITE"
    assert request["payload"] == {"note_id": "dummy-note-id"}

    _, request = run_request(lambda sdk: sdk.notes.delete(item_id="dummy-item-id"))
    assert request["payload"] == {"note_id": "dummy-item-id"}

    _, request = run_request(
        lambda sdk: sdk.notes.delete(
            note_id="dummy-same-id", item_id="dummy-same-id"
        )
    )
    assert request["payload"] == {"note_id": "dummy-same-id"}


def test_delete_rejects_conflicting_ids():
    sdk, transport = make_sdk()
    with pytest.raises(ValueError):
        sdk.notes.delete(note_id="dummy-note-id", item_id="dummy-other-id")
    assert transport.requests == []


def test_notes_action_type_routing_via_mock_transport(capsys):
    sdk = ATSDK(mock_mode=True)
    assert isinstance(sdk.transport, MockTransport)

    assert sdk.notes.parse(target_username="dummy_user")["status"] == "SUCCESS"
    parse_output = capsys.readouterr().out
    assert "notes.parse" in parse_output
    assert "(READ)" in parse_output

    assert sdk.notes.create(text="Hello")["status"] == "SUCCESS"
    create_output = capsys.readouterr().out
    assert "notes.create" in create_output
    assert "(WRITE)" in create_output

    assert sdk.notes.delete(note_id="dummy-note-id")["status"] == "SUCCESS"
    delete_output = capsys.readouterr().out
    assert "notes.delete" in delete_output
    assert "(WRITE)" in delete_output
