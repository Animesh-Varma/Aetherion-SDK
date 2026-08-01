from .base import BaseModule

class NotesModule(BaseModule):
    def create(self, text: str, color: str = "default", music: str = None,
               visibility: str = "ALL", gif: str = None, location: str = None):
        """Creates an Instagram Note."""
        return self._sdk.execute_action(
            action="notes.create",
            text=text,
            color=color,
            music=music,
            visibility=visibility,
            gif=gif,
            location=location
        )

    def parse(self, target_username: str = None):
        """Parses (reads) notes from the inbox. If None, reads all."""
        return self._sdk.execute_action(
            action="notes.parse",
            target_username=target_username
        )