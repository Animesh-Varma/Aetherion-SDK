from typing import Optional
from .base import BaseModule

class ProfileModule(BaseModule):
    def get_followers(self, username: Optional[str] = None):
        return self._sdk.execute_action(action="profile.get_followers", username=username)

    def get_following(self, username: Optional[str] = None):
        return self._sdk.execute_action(action="profile.get_following", username=username)

    def follow(self, username: str):
        return self._sdk.execute_action(action="profile.follow", username=username)

    def unfollow(self, username: str):
        return self._sdk.execute_action(action="profile.unfollow", username=username)

    def get_post_count(self, username: Optional[str] = None):
        return self._sdk.execute_action(action="profile.get_post_count", username=username)

    def get_total_views_likes(self, username: Optional[str] = None):
        return self._sdk.execute_action(action="profile.get_total_views_likes", username=username)

    def parse_report_post_reel(self, username: str):
        return self._sdk.execute_action(action="profile.parse_report", username=username)

    def update_description(self, text: str):
        return self._sdk.execute_action(action="profile.add_description", text=text)

    def parse_description(self, username: Optional[str] = None):
        return self._sdk.execute_action(action="profile.parse_description", username=username)

    def add_link(self, url: str, title: str):
        return self._sdk.execute_action(action="profile.add_link", url=url, title=title)

    def parse_link(self, username: Optional[str] = None):
        return self._sdk.execute_action(action="profile.parse_link", username=username)

    def update_pfp(self, image_path: str):
        return self._sdk.execute_action(action="profile.add_pfp", image_path=image_path)

    def parse_pfp(self, username: Optional[str] = None):
        return self._sdk.execute_action(action="profile.parse_pfp", username=username)

    def update_music(self, music_id: str):
        return self._sdk.execute_action(action="profile.add_music", music_id=music_id)

    def parse_music(self, username: Optional[str] = None):
        return self._sdk.execute_action(action="profile.parse_music", username=username)

    def get_pinned_posts(self, username: Optional[str] = None):
        return self._sdk.execute_action(action="profile.get_pinned_posts", username=username)