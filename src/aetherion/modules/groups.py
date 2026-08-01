from typing import List
from .base import BaseModule

class GroupsModule(BaseModule):
    def create(self, usernames: List[str]):
        return self._sdk.execute_action(action="group.create", usernames=usernames)

    def add_user(self, group_id: str, username: str):
        return self._sdk.execute_action(action="group.add_user", group_id=group_id, username=username)

    def remove_user(self, group_id: str, username: str):
        return self._sdk.execute_action(action="group.remove_user", group_id=group_id, username=username)

    def tag_user(self, group_id: str, username: str):
        return self._sdk.execute_action(action="group.tag_user", group_id=group_id, username=username)

    def list_members(self, group_id: str):
        return self._sdk.execute_action(action="group.list_members", group_id=group_id)

    def make_admin(self, group_id: str, username: str):
        return self._sdk.execute_action(action="group.make_admin", group_id=group_id, username=username)

    def remove_admin(self, group_id: str, username: str):
        return self._sdk.execute_action(action="group.remove_admin", group_id=group_id, username=username)

    def send_poll(self, group_id: str, question: str, options: List[str]):
        return self._sdk.execute_action(action="group.send_poll", group_id=group_id, question=question, options=options)

    def review_poll(self, group_id: str, poll_id: str):
        return self._sdk.execute_action(action="group.review_poll", group_id=group_id, poll_id=poll_id)

    def vote_poll(self, group_id: str, poll_id: str, option_index: int):
        return self._sdk.execute_action(action="group.vote_poll", group_id=group_id, poll_id=poll_id, option_index=option_index)