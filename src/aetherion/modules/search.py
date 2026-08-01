from .base import BaseModule

class SearchModule(BaseModule):
    def query(self, search_text: str):
        return self._sdk.execute_action(action="search.query", search_text=search_text)

    def select_username(self, username: str):
        return self._sdk.execute_action(action="search.select_username", username=username)

    def select_media(self, media_id: str):
        return self._sdk.execute_action(action="search.select_media", media_id=media_id)