import pytest
from aetherion.core.contract import build_action_request
from aetherion import AetherionSDK as ATSDK


def test_contract_builder():
    """Test that the dynamic JSON builder structures data correctly."""
    req = build_action_request(
        action="test.action",
        payload={"username": "john_doe"},
        priority="HIGH"
    )

    assert "request_id" in req
    assert "timestamp" in req
    assert req["action"] == "test.action"
    assert req["priority"] == "HIGH"
    assert req["payload"]["username"] == "john_doe"


def test_sdk_execute(capsys):
    """
    Test that the SDK executes via MockTransport, formats the payload dynamically,
    and returns a success response.
    """
    # Instantiate using the alias
    sdk = ATSDK(mock_mode=True)

    response = sdk.execute_action(
        action="dm.send",
        text="Hello!",
        thread_id="12345"
    )

    # 1. Check Response
    assert response["status"] == "SUCCESS"
    assert response["data"]["mocked"] is True

    # 2. Check that MockTransport printed the correct human-readable text to console
    captured = capsys.readouterr().out
    assert "[Aetherion Mock] Executing: dm.send" in captured
    assert "'text': 'Hello!'" in captured
    assert "'thread_id': '12345'" in captured