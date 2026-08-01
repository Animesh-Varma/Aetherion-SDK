from typing import Any, Dict, Optional
from .base import BaseModule

class MiscModule(BaseModule):
    def safely_stop(self, custom_action_payload: Optional[Dict] = None):
        return self._sdk._execute(action="misc.safely_stop", custom_action_payload=custom_action_payload)

    def memory_save(self, key: str, value: Any):
        return self._sdk._execute(action="misc.memory_save", key=key, value=value)

    def memory_retrieve(self, key: str):
        return self._sdk._execute(action="misc.memory_retrieve", key=key)

    def emit_intent(self, intent_name: str, payload: Dict):
        return self._sdk._execute(action="misc.emit_intent", intent_name=intent_name, payload=payload)

    def emit_exception(self, exception_name: str, message: str):
        return self._sdk._execute(action="misc.emit_exception", exception_name=exception_name, message=message)

    def url_to_media_id(self, url: str):
        return self._sdk._execute(action="misc.url_to_media_id", url=url)

    def shortcode_to_media_id(self, shortcode: str):
        return self._sdk._execute(action="misc.shortcode_to_media_id", shortcode=shortcode)

    def mimic_human(self, enabled: bool):
        return self._sdk._execute(action="misc.mimic_human", enabled=enabled)

    def log_info(self, message: str):
        return self._sdk._execute(action="misc.log_info", message=message)

    def log_error(self, message: str):
        return self._sdk._execute(action="misc.log_error", message=message)