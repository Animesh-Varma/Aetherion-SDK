# Aetherion SDK

Python SDK for **Aetherion**, an early local-first Android Instagram protocol, Notes and
plugin proof of concept. It is not production-ready, not undetectable, and not a general
automation platform; use it on a test account and device you control.

SDK modules build JSON action requests and select an `action_type` (`READ` or `WRITE`); a
transport delivers the request to the Android host, which is authoritative for validation,
permissions, approval and execution. Plugins run in-process in the app's Python runtime and
are **not sandboxed**; true isolation is not implemented. The SDK has no runtime dependencies
and supports Python 3.8+.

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

## UI schema and persistent fields

`UIBuilder(title, description, settings).to_schema()` returns
`plugin_title`, `plugin_description`, and `settings`, where each setting is a
field dict (`type`, `label`, `default` except OAuth, `description`,
`persistent`, plus `options` for dropdowns and `min`/`max`/`provider`/`icon`
where applicable).

All field classes (`BoolField`, `IntField`, `StringField`, `DropdownField`,
`OAuthField`, `MusicPickerField`, `LocationPickerField`, `GifPickerField`,
`StylePickerField`) accept an optional `persistent: bool = False`
keyword at the end of their constructors; existing positional calls keep
working. A field with `persistent=True` asks the host to store the user's value
and restore it on the next render instead of resetting to `default`.
Non-persistent fields reset to their default. Plugins should not mark secrets
or one-shot IDs as persistent; `MusicPickerField` is intended to stay
non-persistent because its value carries picker session data.

Picker field types are rendered natively by the host app:

- `MusicPickerField` (`type: "music_picker"`) opens the music picker with
  suggestions and song search. The selected value is a dict with the fields
  needed by `sdk.notes.create(music=...)` (`start_time`, `duration`,
  `audio_asset_id`, `audio_cluster_id`, `audio_apply_source`, `browse_session_id`,
  `alacorn_session_id`, optional `selected_lyrics`, plus display metadata).
- `LocationPickerField` (`type: "location_picker"`) opens place search and
  returns `location_id`, `location_id_type`, `latitude`, `longitude` plus
  display metadata.
- `GifPickerField` (`type: "gif_picker"`) opens GIF search and returns
  `gif_media_id`, optional `is_sticker`, plus display metadata.
- `StylePickerField` (`type: "style_picker"`, `styles: [...]`) renders a swatch
  picker and returns the selected option id. Each option dict has `id`,
  `label`, `background_hex`, `text_hex` (and optional extra display keys).
  Picker selections carry one-shot session state and are treated as ephemeral
  by the host.

```python
ui = UIBuilder(
    title="Example",
    description="Demo",
    settings={
        "mode": DropdownField("Mode", ["read", "create"], persistent=True),
        "target": StringField("Target username"),
    },
)
schema = ui.to_schema()
assert schema["settings"]["mode"]["persistent"] is True
assert schema["settings"]["target"]["persistent"] is False
```

## Plugin contract

An Aetherion plugin is a standalone Python module inside the app's `plugins/`
package. Bundled and Hub plugins can be `.py` files or precompiled `.pyc`
bundles produced by the SDK; local **Add plugin** import accepts only `.py`
sources (compiled `.pyc` bundles require an authoritative Hub manifest). The
Plugins manager hosts the plugin's own settings form declared by `build_ui()`,
renders only what the plugin declares, and executes only `run()` with the
collected fields. Discovery and import inspection never execute plugin code:
they list file/module names and statically read the literal
`PLUGIN_PERMISSIONS` with Python `ast`. Plugin code is imported only after
explicit consent and while the plugin is enabled. The bundled plugins are
`examples/plugins/profile_viewer.py` (look up a username and open the profile
in the app), `examples/plugins/set_note.py` (share a note with text, music
search, location search, GIF search, color/style, audience and comments) and
`examples/plugins/euterpe.py` (the **Euterpe** v1.2 plugin for Last.fm
latest-track notes with themes, normal colors, and text + GIF idle fallbacks;
username-only via the public `lfm.xiffy.nl` RSS feed because official Last.fm
API keys now require Pro).
`examples/plugins/notes_test.py` is a developer fixture covering the raw Notes
parameter surface.

### Metadata authority and scopes

Python constants such as `PLUGIN_TITLE`, `PLUGIN_VERSION`, `PLUGIN_AUTHOR` and
`PLUGIN_ID` are convenience values for local development and the SDK compile
tool. **The app does not trust them for display, versioning, authorship or
verification.** Instead:

- **Bundled plugins** are described by the app-owned manifest
  (`app/src/main/assets/plugins_manifest.json` in Aetherion-app) and display a
  quiet **Built-in** badge with the manifest publisher.
- **Hub plugins** are described by the authoritative manifest fetched from the
  Aetherion Hub registry for the plugin bundle. The host manifest checks require
  `source: "hub"`, `hub_reviewed: true`, matching module, matching bundle
  SHA-256 and a unique ID not colliding with built-ins; a plugin's own constants
  cannot claim another author or verified status. **Signature/allowlist
  verification is not implemented yet** and the Hub is offline/empty in this
  build, so no plugin currently gets the **Hub reviewed** label. The label would
  mean "listed in the authoritative Hub manifest", not a security guarantee.
- **Unofficial/custom plugins** imported from a local file show
  **Unofficial — at your own risk**, no publisher/version from Python constants,
  and the bundle's SHA-256 file hash.

Plugins declare the scopes they need with `PLUGIN_PERMISSIONS` as a **top-level
static literal** dict (`actions`, `network_domains`, `storage`, `secrets`,
`background_work`, `no_step`). `background_work` defaults to `false`: without it,
the host blocks plugin runs/actions whenever Aetherion is not in the foreground.
Euterpe requests `background_work: true`; profile_viewer and set_note stay
foreground-only. `no_step` defaults to `false`: the host automatically performs
the relevant native read-only preparation before each SDK action (composer
preloads before `notes.create`, music shelf/filter reads before
`notes.find_music`, profile refreshes before profile/notes reads) unless the
plugin opts out with `no_step: true`; plugin developers should not script those
steps themselves. Dynamic expressions are rejected for local custom plugins. The host shows those
scopes in an enable/install consent sheet and enforces the consented snapshot
for actions and network hosts; for Hub plugins the authoritative manifest's
scopes apply. Unofficial/custom plugins never get a persisted "don't ask again"
option and re-prompt if their hash or scopes change. The host can also auto-run
manifest-declared background plugins at a fixed interval (Euterpe's host
manifest sets 7 seconds) while enabled and consented; Euterpe skips duplicate
Note writes in auto mode until the track/text/theme changes. Hub-reviewed plugins may
offer an opt-out for that plugin's unchanged updates only; new Hub installs and
expanded scopes still prompt. Bundled `profile_viewer` uses `profile.read`,
`set_note` uses `notes.create` and settings storage, and Euterpe uses
`notes.read`, `notes.create`, `lfm.xiffy.nl`, settings storage and
`background_work`, with no API key or secret field. In-process Python plugins are **not sandboxed** and run with
the app process's access; review custom plugin files before importing. Disabling
or deleting a plugin revokes its consent and removes its stored secrets.

A plugin module must expose two top-level callables (metadata constants are
optional and only used for local dev/compile tooling):

```python
PLUGIN_ID = "my_plugin"
PLUGIN_TITLE = "My Plugin"
PLUGIN_DESCRIPTION = "What this plugin does."
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Author Name"
PLUGIN_ACTION_LABEL = "Run"          # optional local dev label
PLUGIN_PERMISSIONS = {              # required top-level static literal for custom plugins
    "actions": ["notes.create"],
    "network_domains": [],
    "storage": True,
    "secrets": [],
    "background_work": False,       # explicit background-work permission; default false
}
PLUGIN_CONFIRM_RUN = False           # optional pre-run confirmation dialog
PLUGIN_CONFIRM_TITLE = ""            # optional dialog title
PLUGIN_CONFIRM_MESSAGE = ""          # optional dialog message

def build_ui():
    ...  # return UIBuilder(...) or a schema dict

def run(sdk, options, log=None):
    ...  # return a small JSON-serializable dict with ok/error
```

- `build_ui() -> UIBuilder` (or a schema dict with the same keys): called with
  no arguments to render the form. Each key in `settings` is an option name.
  `persistent=True` on a field means the app keeps the last value across runs;
  non-persistent fields start from their `default`.
- `run(sdk, options, log=None) -> dict`: called with an `AetherionSDK`
  instance, the current option values, and an optional log callback. `options`
  is a dict keyed by the setting keys returned from `build_ui()`; dropdown
  values arrive as strings, booleans as booleans, and numeric text fields as
  strings unless declared as `IntField`. Missing keys should fall back to the
  field defaults. `sdk` is constructed by the app with a host transport that
  dispatches SDK actions; plugins must not create transports, open sockets, or
  hardcode account IDs or credentials. Return a small JSON-serializable dict
  for the UI, including `ok` (bool) and `error` (string) when `ok` is false.

Logging: the optional `log` argument is a `Callable[[str], None]` that appends
to the Plugins activity panel. The helper `aetherion.plugins.PluginLogger(sdk,
log)` is callable and forwards each message to both the callback and
`sdk.misc.log_info`. Plugins should log short status lines and errors, not
secrets. The old `aetherion.scripts.ScriptLogger` name remains as a compatible
alias.

Errors: validate inputs (dropdown values, numeric conversions, required
combinations) and, on expected validation or SDK errors, log the message and
return `{"ok": False, "error": "..."}` instead of crashing. If a host response
has a non-`SUCCESS` status, report it as `ok: False` with the host error.
Unexpected exceptions may propagate to the app host, which logs and displays
them.

### Compiling plugins

The app can bundle `.py` plugin files directly, or precompiled plugin bundles
built with the SDK command:

```bash
python -m aetherion.plugin_tools compile examples/plugins build/plugins
# or, when the package is installed:
aetherion-plugins compile examples/plugins build/plugins
```

The command compiles each plugin `.py` to a source-less `.pyc` file in the
output directory and writes a local `manifest.json` with each plugin's
self-reported metadata (id, title, description, version, confirmation settings,
file name) plus declared permissions. That local manifest is dev tooling and
is not authoritative for display or trust; the app uses its own bundled
manifest or the Hub manifest for the bundle. The hub repository (not online
yet) will serve authoritative manifests and compiled bundles.

## Profile API

`profile.get(username)` (READ) returns the host profile-view payload for the
profile viewer. `examples/plugins/profile_viewer.py` uses it and returns the
profile data for the app to display.

## External APIs and music lookup

- `sdk.net.get_json(url)` (READ) performs an allowlisted HTTPS JSON GET through
  the host's external network policy. The host does not log URLs, query
  strings, credentials or response bodies.
- `sdk.net.get_text(url)` (READ) performs a similarly allowlisted, capped HTTPS
  plain-text/XML GET. Euterpe requests only `lfm.xiffy.nl` (the community
  Last.fm RSS feed) and declares that scope via `PLUGIN_PERMISSIONS`.
- `sdk.notes.find_music(query)` (READ) keeps the legacy first-result query
  behavior. Passing `title`, `artist` and optionally `album` lets the host try
  a few normalized query variants and rank candidates by title/artist
  similarity, rejecting covers by other artists; the result includes
  `music` (payload for `sdk.notes.create(music=...)`) and `match_score`.
- `sdk.notes.create(color=...)` accepts `"default"`, a named style/normal color
  mapping preset in the plugin, or a customization dict. Normal colors use
  `activation_type: "user_led_customization"` with text/background hexes;
  customization now works with text, GIF, music and location notes (host
  supports the combined payloads).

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
  `background_color_hex` (extra keys are forwarded to the host, which maps the
  supported fields). `color` also accepts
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
- Android host implementation: <https://github.com/Animesh-Varma/Aetherion-app>

## Modules

`AetherionSDK` exposes module namespaces for notes, feed, posts (including nested
comments), stories, highlights, profile, dm, groups, suggested users, info,
account, data fetching, search, live, misc, events, and UI schema registration.
See `src/aetherion/modules/` for each module's methods.

## License

The repository is currently licensed under GPL-3.0-or-later (see `LICENSE` and
`pyproject.toml`). The final project-wide license choice is deferred.
