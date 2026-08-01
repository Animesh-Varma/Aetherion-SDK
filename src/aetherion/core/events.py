from typing import Callable, Dict, List


class EventDispatcher:
    """Manages event listener registration for the Aetherion SDK."""

    def __init__(self):
        self._listeners: Dict[str, List[Callable]] = {}

    def _register(self, event_name: str):
        """Decorator factory to register a function to an event."""

        def decorator(func: Callable):
            if event_name not in self._listeners:
                self._listeners[event_name] = []
            self._listeners[event_name].append(func)
            return func

        return decorator

    # --- Notification Decorators ---
    @property
    def on_dm_received(self):
        return self._register("dm_received")

    @property
    def on_story_mention(self):
        return self._register("story_mention")

    @property
    def on_comment_mention(self):
        return self._register("comment_mention")

    @property
    def on_post_mention(self):
        return self._register("post_mention")

    @property
    def on_live_mention(self):
        return self._register("live_mention")

    @property
    def on_story_upload(self):
        return self._register("story_upload")

    @property
    def on_post_upload(self):
        return self._register("post_upload")

    @property
    def on_follower_gained(self):
        return self._register("follower_gained")

    @property
    def on_like_received(self):
        return self._register("like_received")

    @property
    def on_msg_request(self):
        return self._register("msg_request")

    # --- Plugin Intents & Exceptions ---
    @property
    def on_plugin_intent(self):
        return self._register("plugin_intent")

    @property
    def on_exception(self):
        return self._register("exception_received")

    # --- Developer Testing ---
    def mock_incoming_event(self, event_name: str, payload: Dict):
        """
        Allows simulation of incoming Android events locally to test plugins
        """
        print(f"\n[Aetherion Event Sim] Simulating incoming: {event_name}")
        if event_name in self._listeners:
            for listener in self._listeners[event_name]:
                listener(payload)
        else:
            print(f"  -> No listeners registered for {event_name}")