class BaseModule:
    """Base class for all API modules. Gives them access to the parent SDK."""
    def __init__(self, sdk):
        self._sdk = sdk  # Reference to the main AetherionSDK instance