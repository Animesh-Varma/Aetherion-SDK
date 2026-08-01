import pytest
from aetherion import AetherionSDK as ATSDK


def test_module_initialization():
    """Ensure all modules are correctly attached to the SDK."""
    sdk = ATSDK(mock_mode=True)
    assert hasattr(sdk, "posts")
    assert hasattr(sdk, "dm")
    assert hasattr(sdk, "groups")
    assert hasattr(sdk, "info")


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