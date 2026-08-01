from .base import BaseModule

class InfoModule(BaseModule):
    def get_thread_id(self, username: str):
        return self._sdk.execute_action(action="info.get_thread_id", username=username)

    def get_group_id(self, group_name: str):
        return self._sdk.execute_action(action="info.get_group_id", group_name=group_name)

    def get_profile_id(self, username: str):
        return self._sdk.execute_action(action="info.get_profile_id", username=username)

    def get_self_info(self):
        return self._sdk.execute_action(action="info.get_self_info")