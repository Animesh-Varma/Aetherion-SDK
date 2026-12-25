# Aetherion SDK

Python SDK for the Aetherion Android Instagram Automation Framework. Modules build
JSON action requests and select an `action_type` (`READ` or `WRITE`); a transport
delivers the request to the Android host, which is authoritative for validation,
permissions, approval, and execution. The SDK has no runtime dependencies and
supports Python 3.8+.

## Install

Run from the repository root (editable install):

```bash
python -m pip install -e .
```

Run the test suite (pytest is the only test dependency):

```bash
pytest
```

## Quick start

### Mock mode

`mock_mode=True` uses `MockTransport`, which prints each action (with `READ`/`WRITE`
routing) and returns a synthetic success response for local development:

```python
from aetherion import AetherionSDK

sdk = AetherionSDK(mock_mode=True)

sdk.notes.create(text="Hello from the SDK")
sdk.notes.parse(target_username="example_user")
sdk.notes.delete(note_id="example-note-id")
```

### Component mode and custom transport

Pass any `BaseTransport` implementation to connect the SDK to a host or a test
harness. The transport receives the action envelope built by
`src/aetherion/core/contract.py`:

```python
from aetherion import AetherionSDK
from aetherion.core.transport import BaseTransport


class MyTransport(BaseTransport):
    def send(self, request):
        # Forward request to the Android host and return its JSON response.
        return handle_on_host(request)


sdk = AetherionSDK(transport=MyTransport())
response = sdk.notes.parse(scope="inbox_tray")
```

Action envelope fields: `request_id`, `timestamp`, `action`, `action_type`,
`priority`, and `payload`. Responses are dictionaries with `request_id`, `status`,
`data`, and `error_message`. Other surfaces include `sdk.register_ui(UIBuilder(...))`
and the event dispatcher under `sdk.events`.

## Notes API

Actions: `notes.create` (WRITE), `notes.parse` (READ), `notes.delete` (WRITE).
The host validates all payloads; structured fields are forwarded as JSON objects
with their key names and values preserved.

### `sdk.notes.create(...)`

```python
sdk.notes.create(
    text="Hello",                  # required; may be "" when music/gif/location is attached
    color="default",               # "default" | named style | int note_style | customization object
    music=None,                    # structured object or None
    visibility="ALL",              # "ALL" | "FRIENDS" | "CLOSE_FRIENDS"
    gif=None,                      # structured object or None
    location=None,                 # structured object or None
    comments_enabled=None,         # optional bool
    **options,                     # extra host-validated fields forwarded in the payload
)
```

Structured fields (dicts or objects/dataclasses with the same field names):

- `color` customization: `text_color_hex`, `secondary_text_color_hex`,
  `font_style`, `activation_type`, `customization_id`, `custom_emoji`,
  `background_color_hex` (extra theme keys are preserved). `color` also accepts
  `"default"`, a numeric `note_style`, a numeric string, or a named style
  (`"text"`, `"music"`, `"location"`, `"gif"`).
- `music`: `start_time`, `audio_cluster_id`, `selected_lyrics`, `duration`,
  `audio_asset_id`, `audio_apply_source`, `browse_session_id`,
  `alacorn_session_id`. The SDK never fabricates or encodes session IDs; supply
  the values obtained by the host composer flow.
- `gif`: `gif_media_id`, optional `is_sticker`.
- `location`: `location_id`, `location_id_type`, `latitude`, `longitude`.

`visibility` is sent as a named value and mapped by the host to the protocol
audience enum (`ALL`/`FRIENDS` -> Friends, `CLOSE_FRIENDS` -> Close Friends);
unknown values are rejected by the host.

Example:

```python
sdk.notes.create(
    text="",
    color="gif",
    gif={"gif_media_id": "example-gif-id", "is_sticker": False},
    visibility="FRIENDS",
)
```

### `sdk.notes.parse(...)`

```python
sdk.notes.parse(
    target_username=None,
    target_user_id=None,
    scope="profile",               # "profile" | "inbox_tray" | "own"
)
```

`target_username` is passed through for host-side resolution; `target_user_id`
supplies a numeric user id directly. `scope="inbox_tray"` reads the DM inbox tray
notes, `"profile"` reads a profile note (self when no target is given), and
`"own"` reads the caller's own note. The result is a list of notes plus
sparse/cache metadata as defined by the host contract.

### `sdk.notes.delete(...)`

```python
sdk.notes.delete(note_id=None, item_id=None)   # item_id is an alias for note_id
```

With no id the host resolves the active own note and refuses ambiguous state.
Supplying `note_id` targets that note id. Deleting an absent note is reported as
`already_absent` by the host, and the host does not blindly retry deletes.

### Host contract links

- Action envelope builder and payload shape: `src/aetherion/core/contract.py`
- Transport interface and mock implementation: `src/aetherion/core/transport.py`
- Notes module and payload normalization: `src/aetherion/modules/notes.py`
- Contract tests: `tests/test_notes.py`
- Android host implementation: <https://github.com/Animesh-varma/Aetherion-app>

## Modules

`AetherionSDK` exposes module namespaces for notes, feed, posts (including nested
comments), stories, highlights, profile, dm, groups, suggested users, info,
account, data fetching, search, live, misc, events, and UI schema registration.
See `src/aetherion/modules/` for each module's methods.

## License

The repository is currently licensed under GPL-3.0-or-later (see `LICENSE` and
`pyproject.toml`). The final project-wide license choice is deferred.
