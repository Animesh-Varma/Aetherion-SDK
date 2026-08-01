from .base import BaseModule

class StoriesModule(BaseModule):
    def parse(self, story_id: str):
        return self._sdk.execute_action(action="story.parse", story_id=story_id)

    def add_music(self, story_id: str, music_id: str):
        return self._sdk.execute_action(action="story.add_music", story_id=story_id, music_id=music_id)

    def like(self, story_id: str):
        return self._sdk.execute_action(action="story.like", story_id=story_id)

    def comment(self, story_id: str, text: str):
        return self._sdk.execute_action(action="story.comment", story_id=story_id, text=text)

    def direct_message(self, story_id: str, text: str):
        return self._sdk.execute_action(action="story.direct_message", story_id=story_id, text=text)