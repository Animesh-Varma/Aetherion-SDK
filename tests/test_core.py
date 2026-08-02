import pytest
from aetherion.core.contract import build_action_request
from aetherion import AetherionSDK as ATSDK


def test_contract_builder():
    """Test that the dynamic JSON builder structures data correctly."""
    req = build_action_request(
        action="test.action",
        payload={"username": "john_doe"},
        priority="STANDARD"
    )

    assert "request_id" in req
    assert "timestamp" in req
    assert req["action"] == "test.action"
    assert req["priority"] == "STANDARD"
    assert req["payload"]["username"] == "john_doe"


def test_action_type_routing(capsys):
    """
    Test that the SDK correctly routes READ and WRITE action types,
    and that the MockTransport visually formats them differently.
    """
    sdk = ATSDK(mock_mode=True)

    # 1. Execute a READ action
    read_response = sdk.notes.parse(target_username="test_user")
    read_captured = capsys.readouterr().out

    assert read_response["status"] == "SUCCESS"
    assert "notes.parse" in read_captured
    assert "(READ)" in read_captured

    # 2. Execute a WRITE action
    write_response = sdk.notes.create(text="Hello")
    write_captured = capsys.readouterr().out

    assert write_response["status"] == "SUCCESS"
    assert "notes.create" in write_captured
    assert "(WRITE)" in write_captured


def test_sdk_execute(capsys):
    """
    Test that the SDK executes via MockTransport, formats the payload dynamically,
    and returns a success response.
    """
    # Instantiate using the alias
    sdk = ATSDK(mock_mode=True)

    response = sdk.execute_action(
        action="dm.send_message",
        text="Hello!",
        thread_id="12345"
    )

    # 1. Check Response
    assert response["status"] == "SUCCESS"
    assert response["data"]["mocked"] is True

    # 2. Check that MockTransport printed the correct ASCII structure to console
    # (Testing contiguous strings to safely ignore ANSI color injections)
    captured = capsys.readouterr().out
    assert "[ACTION EXECUTED] -> dm.send_message" in captured
    assert "Target: Thread 12345" in captured
    assert "Text  : 'Hello!'" in captured