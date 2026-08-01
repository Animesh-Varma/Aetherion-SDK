import json
from abc import ABC, abstractmethod
from typing import Any, Dict


class BaseTransport(ABC):
    """Abstract base class for IPC transport layers."""

    @abstractmethod
    def send(self, request: Dict[str, Any]) -> Dict[str, Any]:
        """
        Sends a JSON dictionary to the host and waits for a response.

        Args:
            request (Dict[str, Any]): The formatted action request.

        Returns:
            Dict[str, Any]: The response from the host.
        """
        pass


class MockTransport(BaseTransport):
    """Mock transport layer for local development and testing."""

    def send(self, request: Dict[str, Any]) -> Dict[str, Any]:
        action = request.get("action", "unknown")
        payload = request.get("payload", {})

        print(f"\n[Aetherion Mock] Executing: {action}")

        if action == "notes.create":
            print(f"   -> Note set to: '{payload.get('text')}' (Color: {payload.get('color')})")
        elif action == "feed.scroll":
            print(f"   -> Scrolling feed by {payload.get('amount')} posts.")
        elif action.startswith("post.comment"):
            print(f"   -> Comment Action: {action.split('.')[-1].upper()} on {payload.get('comment_id', 'post')}")
        elif action == "profile.follow":
            print(f"   -> Following user: {payload.get('username')}")
        elif action == "dm.send_message":
            print(f"   -> DM to {payload.get('thread_id')}: '{payload.get('text')}'")
        elif action == "group.create":
            print(f"   -> Creating group with: {payload.get('usernames')}")
        elif action == "misc.log_info":
            print(f"   -> [INFO] {payload.get('message')}")
        elif action == "account.flag_local":
            print(f"   -> [FLAG] {payload.get('reason')}")
        else:
            print(f"   -> Payload: {payload}")

        return {
            "request_id": request.get("request_id"),
            "status": "SUCCESS",
            "data": {"mocked": True},
            "error_message": None
        }