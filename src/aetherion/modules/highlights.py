from .base import BaseModule

class HighlightsModule(BaseModule):
    def get_from_feed(self):
        return self._sdk.execute_action(action="highlight.get_from_feed")

    def get_from_profile(self, username: str):
        return self._sdk.execute_action(action="highlight.get_from_profile", username=username)