from .base import BaseModule

class NotesModule(BaseModule):
    def create(self, text: str, color: str = "default", music: str = None,
               visibility: str = "ALL", gif: str = None, location: str = None):
        """Creates an Instagram Note."""
        return self._sdk.execute_action(
            action="notes.create",
            action_type="WRITE",
            text=text,
            color=color,
            music=music,
            visibility=visibility,
            gif=gif,
            location=location
        )

    def parse(self, target_username: str = None):
        return self._sdk.execute_action(action="notes.parse", action_type="READ", target_username=target_username)

    def delete(self):
        return self._sdk.execute_action(action="notes.delete", action_type="WRITE")