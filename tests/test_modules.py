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