from typing import List, Optional
from .base import BaseModule

class PostCommentModule(BaseModule):
    def like(self, comment_id: str):
        return self._sdk._execute(action="post.comment.like", comment_id=comment_id)

    def reply(self, comment_id: str, text: str):
        return self._sdk._execute(action="post.comment.reply", comment_id=comment_id, text=text)

    def set_enabled(self, post_id: str, enabled: bool):
        return self._sdk._execute(action="post.comment.set_enabled", post_id=post_id, enabled=enabled)

    def pin(self, comment_id: str):
        return self._sdk._execute(action="post.comment.pin", comment_id=comment_id)

    def unpin(self, comment_id: str):
        return self._sdk._execute(action="post.comment.unpin", comment_id=comment_id)

    def delete(self, comment_id: str):
        return self._sdk._execute(action="post.comment.delete", comment_id=comment_id)

class PostsModule(BaseModule):
    def __init__(self, sdk):
        super().__init__(sdk)
        self.comments = PostCommentModule(sdk)

    def parse(self, post_id: str):
        return self._sdk._execute(action="post.parse", post_id=post_id)

    def like(self, post_id: str):
        return self._sdk._execute(action="post.like", post_id=post_id)

    def repost(self, post_id: str):
        return self._sdk._execute(action="post.repost", post_id=post_id)

    def share(self, post_id: str, target_usernames: List[str]):
        return self._sdk._execute(action="post.share", post_id=post_id, target_usernames=target_usernames)

    def read_description(self, post_id: str):
        return self._sdk._execute(action="post.read_description", post_id=post_id)