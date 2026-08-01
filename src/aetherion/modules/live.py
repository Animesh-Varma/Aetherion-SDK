from .base import BaseModule

class LiveModule(BaseModule):
    def join_stream(self, broadcast_id: str):
        return self._sdk.execute_action(action="live.join_stream", broadcast_id=broadcast_id)

    def read_comments(self, broadcast_id: str):
        return self._sdk.execute_action(action="live.read_comments", broadcast_id=broadcast_id)

    def send_comment(self, broadcast_id: str, text: str):
        return self._sdk.execute_action(action="live.send_comment", broadcast_id=broadcast_id, text=text)

    def react(self, broadcast_id: str, reaction: str):
        return self._sdk.execute_action(action="live.react", broadcast_id=broadcast_id, reaction=reaction)