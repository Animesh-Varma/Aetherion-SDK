import pytest
from aetherion import AetherionSDK as ATSDK


def test_module_initialization():
    """Ensure absolutely all modules are correctly attached to the SDK."""
    sdk = ATSDK(mock_mode=True)

    assert hasattr(sdk, "notes")
    assert hasattr(sdk, "feed")
    assert hasattr(sdk, "posts")
    assert hasattr(sdk.posts, "comments")
    assert hasattr(sdk, "stories")
    assert hasattr(sdk, "highlights")
    assert hasattr(sdk, "profile")

    assert hasattr(sdk, "dm")
    assert hasattr(sdk, "groups")
    assert hasattr(sdk, "suggested_users")
    assert hasattr(sdk, "info")

    assert hasattr(sdk, "account")
    assert hasattr(sdk, "data")
    assert hasattr(sdk, "search")
    assert hasattr(sdk, "live")
    assert hasattr(sdk, "misc")
    assert hasattr(sdk, "events")


def test_module_execution():
    """Test that module methods successfully construct and route the action payload."""
    sdk = ATSDK(mock_mode=True)

    # Test DM sending
    dm_res = sdk.dm.send_message(thread_id="thread_123", text="Hello world")
    assert dm_res["status"] == "SUCCESS"

    # Test Group creation
    group_res = sdk.groups.create(usernames=["user1", "user2"])
    assert group_res["status"] == "SUCCESS"

    # Test Info retrieval
    info_res = sdk.info.get_profile_id(username="test_user")
    assert info_res["status"] == "SUCCESS"

    # Test nested modules (Posts -> Comments)
    comment_res = sdk.posts.comments.like(comment_id="comment_456")
    assert comment_res["status"] == "SUCCESS"

    # Test Account local flag
    flag_res = sdk.account.flag_local(reason="Suspicious bot activity")
    assert flag_res["status"] == "SUCCESS"


def test_event_dispatcher():
    """Test that the event decorator system registers functions correctly."""
    sdk = ATSDK(mock_mode=True)

    @sdk.events.on_dm_received
    def my_dm_handler(event_data):
        pass

    @sdk.events.on_story_mention
    def my_story_handler(event_data):
        pass

    assert "dm_received" in sdk.events._listeners
    assert len(sdk.events._listeners["dm_received"]) == 1
    assert "story_mention" in sdk.events._listeners

def test_net_module_get_json_action():
    from aetherion import AetherionSDK as ATSDK
    from aetherion.core.transport import BaseTransport

    class RecordingTransport(BaseTransport):
        def __init__(self):
            self.requests = []
        def send(self, request):
            self.requests.append(request)
            return {"request_id": request.get("request_id"), "status": "SUCCESS", "data": {"json": {}}, "error_message": None}

    transport = RecordingTransport()
    sdk = ATSDK(transport=transport)
    sdk.net.get_json("https://ws.audioscrobbler.com/2.0/?method=ping")
    sdk.notes.find_music("synthetic query")
    assert transport.requests[0]["action"] == "net.get_json"
    assert transport.requests[0]["action_type"] == "READ"
    assert transport.requests[1]["action"] == "notes.find_music"
    assert transport.requests[1]["payload"] == {"query": "synthetic query"}


def test_renamed_neutral_actions_and_removed_legacy_methods():
    from aetherion import AetherionSDK as ATSDK
    from aetherion.core.transport import BaseTransport

    class RecordingTransport(BaseTransport):
        def __init__(self):
            self.requests = []

        def send(self, request):
            self.requests.append(request)
            return {
                "request_id": request.get("request_id"),
                "status": "SUCCESS",
                "data": {},
                "error_message": None,
            }

    transport = RecordingTransport()
    sdk = ATSDK(transport=transport)
    assert sdk.misc.session_pacing(enabled=True)["status"] == "SUCCESS"
    assert sdk.account.set_request_spacing(enabled=True, intensity="LOW")["status"] == "SUCCESS"
    assert sdk.account.configure_rate_limit(limit_config={"max_per_hour": 30})["status"] == "SUCCESS"

    assert [(r["action"], r["action_type"], r["payload"]) for r in transport.requests] == [
        ("misc.session_pacing", "WRITE", {"enabled": True}),
        ("account.set_request_spacing", "WRITE", {"enabled": True, "intensity": "LOW"}),
        ("account.configure_rate_limit", "WRITE", {"limit_config": {"max_per_hour": 30}}),
    ]
    assert not hasattr(sdk.misc, "mimic_human")
    assert not hasattr(sdk.account, "set_human_jitter")
    assert not hasattr(sdk.account, "suggest_rate_limit")


def test_net_module_get_text_and_structured_find_music_payloads():
    from aetherion import AetherionSDK as ATSDK
    from aetherion.core.transport import BaseTransport

    class RecordingTransport(BaseTransport):
        def __init__(self):
            self.requests = []

        def send(self, request):
            self.requests.append(request)
            return {
                "request_id": request.get("request_id"),
                "status": "SUCCESS",
                "data": {"text": "<rss/>"},
                "error_message": None,
            }

    transport = RecordingTransport()
    sdk = ATSDK(transport=transport)
    sdk.net.get_text("https://lfm.xiffy.nl/synthetic_user")
    sdk.notes.find_music(
        title="Obscure B-Side",
        artist="Original Artist",
        album="Synthetic Album",
    )
    assert transport.requests[0]["action"] == "net.get_text"
    assert transport.requests[0]["action_type"] == "READ"
    assert transport.requests[0]["payload"] == {"url": "https://lfm.xiffy.nl/synthetic_user"}
    assert transport.requests[1]["action"] == "notes.find_music"
    assert transport.requests[1]["action_type"] == "READ"
    assert transport.requests[1]["payload"] == {
        "title": "Obscure B-Side",
        "artist": "Original Artist",
        "album": "Synthetic Album",
    }
