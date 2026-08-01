from .base import BaseModule

class SuggestedUsersModule(BaseModule):
    def parse(self):
        return self._sdk.execute_action(action="suggested_users.parse")

    def refresh(self):
        return self._sdk.execute_action(action="suggested_users.refresh")