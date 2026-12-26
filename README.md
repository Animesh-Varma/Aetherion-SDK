# Aetherion SDK

**Python SDK, UI schema and plugin contract for Aetherion** — an early local-first Android
Instagram protocol, Notes and plugin proof of concept.

> **Status: public v0.0.1 (Hedgehog) preview.** Not production-ready and not a general
> automation platform. No guarantee against detection, account enforcement, or platform changes;
> use a test account and a device you control. Plugins run in-process in the app's embedded
> Python runtime (Chaquopy) and are **not sandboxed**; true isolation is not implemented.

Aetherion SDK is the Python side of the Aetherion project:

- **Aetherion-app** — Android host, native transport, Notes API and plugin manager:
  <https://github.com/Animesh-Varma/Aetherion-app>
- **Aetherion-hub** — public authoritative plugin metadata/README/bundle repository and web
  storefront (`master` branch): <https://github.com/Animesh-Varma/Aetherion-hub> and
  <https://animesh-varma.github.io/Aetherion-hub/>. The app bundles a metadata snapshot and can
  sync newer manifests + READMEs (never `.py` bundles); each plugin installs only on explicit
  request.
- **Project pages / availability sketch:** <https://animesh-varma.github.io/Aetherion-SDK/>

The SDK has no runtime dependencies (standard library only) and supports Python 3.8+. It builds
JSON action envelopes, declares plugin UI schemas and carries plugin contracts; the Android host
is authoritative for validation, permissions, consent, approvals and execution. "Native"
preparation means read-only on-device protocol requests matching the observed official client
flow, designed to mirror native client requests; it is an optimized warm-up, with no guarantee
against detection or enforcement.

---

## Install and test

Install `aetherion-sdk` from PyPI (v0.0.1 is prepared for publishing; if it is not yet visible in your index, use the source fallback below):

```bash
python -m pip install aetherion-sdk
```

For development from a source checkout (editable install fallback):

```bash
python -m pip install -e .
```

Run the test suite (pytest is the only test dependency):

```bash
pytest
```

A `pyproject.toml` console script, `aetherion-plugins`, is available after installation for
compiling plugin bundles. The PyPI distribution name is **`aetherion-sdk`**.

### Publishing (trusted publisher)

PyPI trusted-publisher fields for the maintainer:

| Field | Value |
|---|---|
| PyPI Project Name | `aetherion-sdk` |
| Owner | `animesh-varma` (GitHub login `Animesh-Varma`) |
| Repository | `Aetherion-SDK` |
| Workflow name | `publish.yml` |
| Environment | `release` |

The `publish.yml` workflow builds distributions on GitHub release and publishes through
`pypa/gh-action-pypi-publish` using trusted publishing; no PyPI token is stored in the repo.

---

## Quick start

### Mock mode

`mock_mode=True` uses `MockTransport`, which prints each action (with `READ`/`WRITE` routing)
and returns a synthetic success response for local development:

```python
from aetherion import AetherionSDK

sdk = AetherionSDK(mock_mode=True)

sdk.notes.create(text="Hello from the SDK")
sdk.notes.parse(target_username="example_user")
sdk.notes.delete(note_id="example-note-id")
```

### Component mode and custom transport

Pass any `BaseTransport` implementation to connect the SDK to a host or a test harness. The
transport receives the action envelope built by `src/aetherion/core/contract.py`:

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

Action envelope fields: `request_id`, `timestamp`, `action`, `action_type`, `priority` and
`payload`. Responses are dictionaries with `request_id`, `status`, `data` and `error_message`.
Other surfaces include `sdk.register_ui(UIBuilder(...))` and the event dispatcher under
`sdk.events`.

### Source layout

```
src/aetherion/
├─ core/        action contract, transport, events, SDK entry point
├─ modules/     notes, net, profile, feed, posts, stories, dm, ...
├─ ui/          UIBuilder, field types (including native pickers)
├─ plugins/     PluginLogger and host-facing plugin helpers
└─ plugin_tools.py  `python -m aetherion.plugin_tools compile|check` dev tool
examples/plugins/   included example plugins and the notes_test developer fixture
tests/              pytest suite
```

---

## UI schema and persistent fields

`UIBuilder(title, description, settings).to_schema()` returns `plugin_title`,
`plugin_description` and `settings`, where each setting is a field dict (`type`, `label`,
`default` except OAuth, `description`, `persistent`, plus `options` for dropdowns and
`min`/`max`/`provider`/`icon` where applicable).

All field classes (`BoolField`, `IntField`, `StringField`, `DropdownField`, `OAuthField`,
`MusicPickerField`, `LocationPickerField`, `GifPickerField`, `StylePickerField`) accept an
optional `persistent: bool = False` keyword at the end of their constructors; existing
positional calls keep working. A field with `persistent=True` asks the host to store the user's
value and restore it on the next render instead of resetting to `default`. Non-persistent fields
reset to their default. Plugins should not mark secrets or one-shot IDs as persistent;
`MusicPickerField` is intended to stay non-persistent because its value carries picker session
data. Only a non-sensitive GIF picker choice may opt in to persistence (Euterpe's idle GIF is
stored as `gif_media_id` + optional `is_sticker`, never title/preview URL; music and location
pickers stay non-persistent).

Picker field types are rendered natively by the host app:

- `MusicPickerField` (`type: "music_picker"`) opens the music picker with suggestions and live
  song search. The selected value is a dict with the fields needed by
  `sdk.notes.create(music=...)` (`start_time`, `duration`, `audio_asset_id`,
  `audio_cluster_id`, `audio_apply_source`, `browse_session_id`, `alacorn_session_id`, optional
  `selected_lyrics`, plus display metadata).
- `LocationPickerField` (`type: "location_picker"`) opens place search and returns
  `location_id`, `location_id_type`, `latitude`, `longitude` plus display metadata.
- `GifPickerField` (`type: "gif_picker"`) opens GIF search and returns `gif_media_id`, optional
  `is_sticker`, plus display metadata.
- `StylePickerField` (`type: "style_picker"`, `styles: [...]`) renders a swatch picker and
  returns the selected option id. Each option dict has `id`, `label`, `background_hex`,
  `text_hex` (and optional extra display keys).

By default, picker selections carry one-shot session state and are treated as ephemeral by the
host. Per-note pickers in Set Note remain ephemeral; a `GifPickerField` may ask the host to
persist a non-sensitive choice with `persistent=True` (Euterpe's idle GIF is stored only as
`gif_media_id` + optional `is_sticker`, never preview URLs). Music and location pickers are
never persisted.

```python
from aetherion.ui import DropdownField, StringField, UIBuilder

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

---

## Plugin contract

An Aetherion plugin is a standalone Python module. Hub plugins are installed into the app's
custom plugin directory as `custom.<id>` modules from `.py` bundles; future app-owned Included
plugins live in the app's own package. Precompiled `.pyc` bundles require an authoritative Hub
manifest; local **Add plugin** import accepts only `.py` sources. The Plugins manager hosts the
plugin's own settings form declared by `build_ui()`, renders only what the plugin declares, and
executes only `run()` with the collected fields.

The example plugins are:

- `examples/plugins/profile_viewer.py` (**Profile Viewer**) — look up a username and open the
  profile in the app, including private profiles visible to a mutual follower.
- `examples/plugins/set_note.py` (**Set Note**) — share a note with text, native music search,
  location, GIF, themes or normal colors, audience and comments.
- `examples/plugins/euterpe.py` (**Euterpe v0.0.1**) — share the currently playing track as a
  Note. Local now-playing comes live from the device media session (`sdk.media.now_playing()`,
  `media.read` scope) without network polling. When notification access confirms nothing is
  playing (or media access is unavailable and the opt-in fallback is off), it writes the idle
  Note instead of showing a stale track. An optional `lastfm_fallback` setting (off by default)
  reads the public community feed at `lfm.xiffy.nl` with only a username (no API key/secret;
  username is only required when this fallback is used);
  that feed is the latest *scrobbled* track, not live now-playing, so it is explicit opt-in and
  documented as a limitation. Supports themes, normal `user_led_customization` colors, optional
  matching music, text/GIF idle fallbacks (Text, GIF, Text + GIF, themed combinations, including
  persisted idle GIF + theme + text), and `background_work`. Background auto-sync is experimental
  and requires separate explicit opt-in consent; auto-sync also suppresses duplicate writes
  (`_auto_sync`). The idle GIF is stored only as `gif_media_id`/`is_sticker`, while per-note
  pickers in Set Note remain ephemeral. `playing_text` supports `{title}`, `{artist}`, `{album}`;
  `idle_text` supports these last-listened variables:

| Variable | Examples | Meaning |
|---|---|---|
| `{last_listened_hm}` | `2 hours 15 mins`, `45 mins`, `1 hour 1 min`, `1 min` | Hours + minutes since last listened (singular-aware; under one hour shows minutes only). Unknown/no recorded timestamp → `never`. |
| `{last_listened_mins}` | `135 mins`, `60 mins`, `1 min` | Total whole minutes since last listened. Unknown/no recorded timestamp → `never`. |
| `{last_listened_at}` | `3 dec at 4:54 AM`, `3 dec at 12:05 AM`, `3 dec at 12:07 PM` | Wall-clock last-listened day/month + 12-hour local time (`h:mm AM/PM`, uppercase; zero-padded minutes). Unknown/no recorded timestamp → `never`. |
| `{last_listened_at_24}` | `3 dec at 16:54`, `3 dec at 00:05`, `3 dec at 12:07` | Wall-clock last-listened day/month + 24-hour local time (`HH:MM`, zero-padded 00–23). Unknown/no recorded timestamp → `never`. |

  "Last listened" is persisted across plugin runs and app restarts via plugin-scoped `sdk.misc.memory_save`/`sdk.misc.memory_retrieve` (existing storage scope, capped, never logged). It updates when Euterpe observes a playing device track (observation time), uses the host's `media.now_playing` `last_played_at_ms` when local playback stops (actual stop time rather than track start), and uses the Last.fm feed `<pubDate>` when a recent track is found, else the current time. Unknown/no recorded timestamp renders `never`; text is recomputed on each run so auto-sync updates the Note when the rendered text changes.

  `poll_minutes` (1 / 5 / 10 / 15 / 30 / 60 min dropdown, default **5 min**) controls only the Last.fm fallback network polling interval when live now-playing is unavailable and background auto-sync is opted in. The host reads the persisted setting as the fallback base interval, clamps it to 60–3600 seconds, and preserves adaptive exponential backoff (up to 12× base); the manifest's `background_sync_seconds: 300` stays the default base and consent-signature input. Local now-playing remains event-driven with **zero network polling**.
- `examples/plugins/notes_test.py` — a developer fixture covering the raw Notes parameter
  surface.

### Plugin module shape

A plugin module must expose two top-level callables:

```python
PLUGIN_ID = "my_plugin"              # local dev/compile convenience only
PLUGIN_TITLE = "My Plugin"           # not trusted by the app for display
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
    "no_step": False,               # default false: let the host prepare native steps
}
PLUGIN_CONFIRM_RUN = False           # optional pre-run confirmation dialog
PLUGIN_CONFIRM_TITLE = ""            # optional dialog title
PLUGIN_CONFIRM_MESSAGE = ""          # optional dialog message

def build_ui():
    # Return UIBuilder(...) or a schema dict with the same keys.
    from aetherion.ui import StringField, UIBuilder
    return UIBuilder(
        title="My Plugin",
        description="Example",
        settings={"text": StringField("Text", persistent=True)},
    )

def run(sdk, options, log=None):
    # Return a small JSON-serializable dict with ok/error for the UI.
    return {"ok": True}
```

- `build_ui() -> UIBuilder` (or a schema dict) is called with no arguments to render the form.
  Each key in `settings` is an option name. `persistent=True` asks the host to keep the value
  across runs; non-persistent fields start from their `default`.
- `run(sdk, options, log=None) -> dict` is called with an `AetherionSDK` instance, the current
  option values, and an optional log callback. `options` is a dict keyed by the setting keys
  returned from `build_ui()`; dropdown values arrive as strings, booleans as booleans, and
  numeric text fields as strings unless declared as `IntField`. Missing keys should fall back to
  the field defaults. The `sdk` uses a host-provided transport; plugins must not create
  transports, open sockets, or hardcode account IDs or credentials. Return a small
  JSON-serializable dict, including `ok: false` and `error: "..."` on expected validation or
  action failures.

### Metadata authority, discovery and consent

Python constants such as `PLUGIN_TITLE`, `PLUGIN_VERSION`, `PLUGIN_AUTHOR` and `PLUGIN_ID` are
convenience values for local development and the SDK compile tool. **The app does not trust them
for display, versioning, authorship or verification.** Instead:

- **Reviewed plugins** are described by the authoritative manifest from the public Aetherion
  Hub. Host manifest checks require `source: "hub"`, `hub_reviewed: true`, a matching
  `custom.<id>` module, matching bundle SHA-256 and a unique ID that does not collide with
  Included app plugins. The app ships a metadata snapshot (manifests + READMEs, never `.py`) and
  can sync newer metadata from the Hub into a local cache for the Hub tab; all three v0.0.1
  plugins start not installed / available in Hub. Hub metadata sync never downloads `.py` code;
  a bundle is fetched only when the user opens a Hub plugin page, reads the rendered Markdown
  README, taps Install and completes the 10-second warning/consent, then the host verifies the
  manifest SHA-256 and static permissions before installing. **Signature/allowlist verification
  is not implemented yet**, and Reviewed is a curation label, not a security audit. Hub metadata
  entries show **Reviewed**.
- **Included** is reserved for a future app-owned plugin described by the app-owned manifest
  (`app/src/main/assets/plugins_manifest.json` in Aetherion-app, empty in v0.0.1).
- **Unofficial/custom plugins** imported from a local file show **Unofficial — at your own
  risk**, no publisher/version from Python constants, and the imported file's SHA-256 hash.

Discovery and import inspection are **static**: they list module names from files and parse the
top-level literal `PLUGIN_PERMISSIONS` (and check for top-level `build_ui`/`run`) using Python
AST, without importing or executing plugin code. Dynamic/non-literal `PLUGIN_PERMISSIONS` is
rejected for custom plugins. A plugin is imported only after explicit consent and while it is
enabled; its hash and scope snapshot are re-checked for custom plugins. Disabling a plugin
revokes consent and clears its stored secrets while keeping saved non-secret settings; deleting
a plugin also clears its saved settings and secrets.

### Scopes and host features

Plugins declare their scopes with `PLUGIN_PERMISSIONS` (top-level static literal for custom
plugins):

| Permission | Meaning |
|---|---|
| `actions` | Host action scopes the plugin may call: `profile.read`, `notes.read`, `notes.create`, `notes.delete` (as applicable). |
| `network_domains` | Exact HTTPS hostnames allowed for host-mediated external reads (`sdk.net.get_json` / `sdk.net.get_text`). No wildcard or subdomain matching. |
| `storage` | Whether the plugin may persist non-ephemeral settings. Picker selections are ephemeral by default; only a non-sensitive GIF picker choice explicitly marked `persistent=True` (Euterpe's idle GIF) is stored, sanitized to `gif_media_id`/`is_sticker`. Music/location pickers are never stored. |
| `secrets` | Field names the host may store as Keystore-backed encrypted secrets (AES-GCM) and mask in the UI. |
| `background_work` | Explicit permission for plugin work outside the foreground; default `false`. |
| `no_step` | Default `false`: the host automatically performs the relevant native read-only preparation before SDK actions (composer preloads before `notes.create`, music shelf/filters before `notes.find_music`, profile/notes refreshes before profile/notes reads). Set `true` only if a plugin deliberately opts out; plugins should not script those steps themselves. |

The host shows these scopes in an enable/install consent sheet and enforces the consented
snapshot for actions and network hosts; for Hub plugins the authoritative manifest's scopes
apply. Unofficial/custom plugins never get a persisted "don't ask again" option and re-prompt
if their hash or scopes change. Reviewed plugins may offer an opt-out for that plugin's
unchanged updates only; new Hub installs, expanded scopes and background-sync changes still
prompt.

The host also reads the device's current media session (for plugins with `media.read`) and
triggers background-capable plugins immediately when the playing track changes. That local
media session is live now-playing. A Hub manifest may set `background_sync_seconds` (Euterpe's
manifest default is `300`, i.e. 5 minutes) as a low-frequency fallback interval, with adaptive
exponential backoff in host scheduling; no network poll occurs while local now-playing metadata
is available. `media.now_playing()` returns `media_access` alongside `playing`/`track`; when it
is true and `playing` is false, Euterpe uses the idle Note rather than showing a stale track. The
public `lfm.xiffy.nl` feed only exposes the latest *scrobbled* track, not live now-playing, so
Euterpe's `lastfm_fallback` setting defaults to off and is explicit opt-in when media access is
unavailable. Euterpe's auto mode suppresses duplicate Note writes until the
track/text/theme/username/source changes; its idle GIF is persisted only as
`gif_media_id`/`is_sticker` and flows into automatic idle notes, and an automatic GIF idle run
with no GIF available still falls back to text. Background auto-sync is experimental and
requires separate explicit opt-in consent. After local playback stops, the host waits two
minutes before running an idle check and does not let the fallback feed overwrite the note
during that grace period. Once local media has been observed, the host follows device playback
and suppresses the fallback feed until the idle check (or a process restart); Euterpe ignores
the stale recent scrobble from that fallback until a different track appears. `profile_viewer`
and `set_note` remain foreground-only.

**No sandbox:** in-process Python plugins run with the app process's access, not a sandbox.
Review custom plugin files before importing, use only plugins you trust, and treat all plugins
as code that can affect the app and signed-in account. Disabling a plugin clears its stored
secrets while keeping saved settings; deleting also clears saved settings.

### Logging and errors

The optional `log` argument is a `Callable[[str], None]` that appends to the Plugins activity
panel. The helper `aetherion.plugins.PluginLogger(sdk, log)` is callable and forwards each
message to both the callback and `sdk.misc.log_info`. Plugins should log short status lines and
errors, never secrets. The old `aetherion.scripts.ScriptLogger` name remains as a compatible
alias.

Errors: validate inputs and, on expected validation or SDK errors, log the message and return
`{"ok": False, "error": "..."}` instead of crashing. If a host response has a non-`SUCCESS`
status, report it as `ok: False` with the host error. Unexpected exceptions may propagate to the
app host, which logs and displays them.

### Compiling plugins

Hub plugins are plain `.py` files in `plugins/<id>/<id>.py`; the app ships no plugin `.py`
files in v0.0.1. For distributable bundles, the SDK provides a dev compile command:

```bash
python -m aetherion.plugin_tools compile examples/plugins build/plugins
# or, when the package is installed:
aetherion-plugins compile examples/plugins build/plugins
```

The command compiles each plugin `.py` to a source-less `.pyc` file in the output directory and
writes a local `manifest.json` with each plugin's self-reported metadata (id, title,
description, version, confirmation settings, file name) plus declared permissions. That local
manifest is **dev tooling and not authoritative** for display or trust; the app uses the Hub
manifest for the bundle (or its own manifest for any future Included app plugin). Local **Add
plugin** accepts only `.py` files; compiled `.pyc` bundles require an authoritative Hub manifest.

To validate plugins locally without running them, check metadata, the top-level literal
`PLUGIN_PERMISSIONS` and the `build_ui()` schema:

```bash
python -m aetherion.plugin_tools check examples/plugins
```

---

## Hub structure and trust labels

The public [Aetherion Hub](https://github.com/Animesh-Varma/Aetherion-hub) repository (storefront
<https://animesh-varma.github.io/Aetherion-hub/>, `master` branch) keeps one folder for plugin
entries under `plugins/`:

```
plugins/index.json                   # schema-1 index of id/version/manifest/readme/bundle/hash
plugins/<id>/manifest.json           # authoritative manifest for one plugin
plugins/<id>/README.md               # per-plugin README / usage text
plugins/<id>/<id>.py                 # reviewed bundle (not downloaded by metadata sync)
```

Initial installable entries are **Profile Viewer 0.0.1**, **Set Note 0.0.1** and **Euterpe 0.0.1**
(`custom.<id>` modules, installed from the public Hub on request). Bundle,
manifest and index hashes bind each bundle by SHA-256; this is an integrity check, not a
signature, and signature/allowlist verification remains future work. The app bundles a snapshot
of the current Hub index/manifests/READMEs at build time (`tools/sync_hub_snapshot.py`) and the
Hub tab lists it immediately (cards show short descriptions; the plugin page renders the README
Markdown); **Sync** or pull-to-refresh fetches newer manifests + READMEs only from the public
repository into the local cache. Plugin `.py` bundles are never downloaded by this sync; a bundle
downloads only from a plugin page after Install and the 10-second warning/consent.

Trust labels in the app: **Reviewed** = plugin listed in the authoritative Hub manifest
(metadata cache/snapshot), curation only, not a security audit; **Included** = future app-owned
plugin from the app manifest (none in v0.0.1); **Unofficial — at your own risk** = local custom
`.py` without an authoritative Hub manifest. All plugins run in-process and are not sandboxed.
Hub bundle install is explicit per plugin:
Hub plugin page → Install → 10-second warning/consent → SHA-256-verified `.py` download. The
per-plugin "don't show this again" opt-out only skips repeat consent for that plugin's updates
while scopes and `background_sync_seconds` are unchanged; background auto-updates require a
separate explicit opt-in. There is no live Hub bundle update feed beyond this explicit install
flow.

## Profile API

`profile.get(username)` (READ) returns the host profile-view payload for the profile viewer.
`examples/plugins/profile_viewer.py` uses it and returns the profile data for the app to
display. The host classifies this action as `profile.read`.

---

## External APIs and music lookup

- `sdk.net.get_json(url)` (READ) performs an allowlisted HTTPS JSON GET through the host's
  external network policy. The host does not log URLs, query strings, credentials or response
  bodies.
- `sdk.net.get_text(url)` (READ) performs a similarly allowlisted, size-capped HTTPS
  plain-text/XML GET. Euterpe requests only `lfm.xiffy.nl` (the public community Last.fm RSS
  feed) and declares that scope via `PLUGIN_PERMISSIONS`.
- `sdk.media.now_playing()` (READ, `media.read` scope) returns the host's current device media
  session metadata (`playing`, `media_access`, `track` with title/artist/album/source) captured
  event-driven from notification-listener media sessions; `media_access` reports whether
  notification-listener access is granted so a plugin can distinguish "nothing playing" from
  "no media access". It avoids network polling when music is playing.
- `sdk.notes.find_music(query)` (READ) keeps the legacy first-result query behavior. Passing
  `title` and `artist` lets the host try a few normalized query variants and rank candidates by
  title/artist similarity, rejecting covers by other artists; `album` is forwarded for future
  use but is not used in the current ranking. The result includes `music` (a payload for
  `sdk.notes.create(music=...)`) and `match_score`.
- `sdk.notes.create(color=...)` accepts `"default"`, a numeric style, a named style
  (`"text"`, `"music"`, `"location"`, `"gif"`) or a customization dict. Normal colors use
  `activation_type: "user_led_customization"` with text/background hexes; customization works
  with text, GIF, music and location notes (host supports the combined payloads).

---

## Notes API

Actions: `notes.create` (WRITE), `notes.parse` (READ), `notes.delete` (WRITE). The host
validates all payloads; structured fields are forwarded as JSON objects with their key names
and values preserved. Write actions require explicit per-run approval in the app.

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

- `color` customization: `text_color_hex`, `secondary_text_color_hex`, `font_style`,
  `activation_type`, `customization_id`, `custom_emoji`, `background_color_hex` (extra keys are
  forwarded to the host, which maps the supported fields). `color` also accepts `"default"`, a
  numeric `note_style`, a numeric string, or a named style (`"text"`, `"music"`, `"location"`,
  `"gif"`).
- `music`: `start_time`, `audio_cluster_id`, `selected_lyrics`, `duration`, `audio_asset_id`,
  `audio_apply_source`, `browse_session_id`, `alacorn_session_id`. The SDK never fabricates or
  encodes session IDs; supply values obtained from the host composer/picker flow.
- `gif`: `gif_media_id`, optional `is_sticker`.
- `location`: `location_id`, `location_id_type`, `latitude`, `longitude`.

`visibility` is sent as a named value and mapped by the host to the protocol audience enum
(`ALL`/`FRIENDS` -> Friends, `CLOSE_FRIENDS` -> Close Friends); unknown values are rejected by
the host.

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

`target_username` is passed through for host-side resolution; `target_user_id` supplies a
numeric user id directly. `scope="inbox_tray"` reads the DM inbox tray notes, `"profile"` reads
a profile note (self when no target is given), and `"own"` reads the caller's own note. The
result is a list of notes plus sparse/cache metadata as defined by the host contract.

### `sdk.notes.delete(...)`

```python
sdk.notes.delete(note_id=None, item_id=None)   # item_id is an alias for note_id
```

With no id the host resolves the active own note and refuses ambiguous state. Supplying
`note_id` targets that note id. Deleting an absent note is reported as `already_absent` by the
host, and the host does not blindly retry deletes.

### `sdk.notes.find_music(...)`

```python
sdk.notes.find_music(query="")                                   # legacy first-result query
sdk.notes.find_music(title="Track", artist="Artist", album="")   # fuzzy ranked matching
```

Returns the matching music payload for `notes.create(music=...)` and a `match_score` when using
title/artist matching.

---

## Host contract links

- Action envelope builder and payload shape: `src/aetherion/core/contract.py`
- Transport interface and mock implementation: `src/aetherion/core/transport.py`
- Notes module and payload normalization: `src/aetherion/modules/notes.py`
- External network helpers: `src/aetherion/modules/net.py`
- UI schema builder and fields: `src/aetherion/ui/`
- Android host implementation: <https://github.com/Animesh-Varma/Aetherion-app>

## Modules

`AetherionSDK` exposes module namespaces for `notes`, `net`, `media` (`sdk.media.now_playing`),
`feed`, `posts` (including nested comments), `stories`, `highlights`, `profile`, `dm`, `groups`,
`suggested_users`, `info`, `account`, `data_fetching`, `search`, `live`, `misc`, `events`, and UI
schema registration. See `src/aetherion/modules/` for each module's methods.

## Project status and limits

- Early public PoC (v0.0.1); no production or security claims; no sandbox for in-process plugins.
- The Hub metadata snapshot/sync lists manifests and READMEs only. Hub bundles can be installed
  explicitly from a plugin page after the 10-second warning/consent and manifest SHA-256
  verification; there is no signature/allowlist verification yet.
- The Hub repo is public with v0.0.1 plugin entries under `plugins/<id>/`; the app bundles a
  metadata snapshot at release time (see `tools/sync_hub_snapshot.py` in Aetherion-app).
- Live testing is limited to a test account and rooted physical test device; 2FA is not
  automated and write scope is Notes-focused. Protocol behaviour can change and platform
  enforcement/account risk remains.
- The SDK availability page lists the original 119 items with only live-verified items ticked
  and the remainder marked incoming / planned, at
  <https://animesh-varma.github.io/Aetherion-SDK/>, served from repo-root `index.html`,
  `style.css` and `theme.js`; it may lag this README.

## License

Copyright (C) 2026 Animesh Varma.

Licensed under the **GNU General Public License v3.0 or later (GPL-3.0-or-later)** (see `LICENSE`
and `pyproject.toml`). You may use, study, modify and redistribute the SDK under the terms of
GPL-3.0-or-later. If you distribute the SDK or a derivative (including a modified library or a
bundled application), you must provide the corresponding source under GPL-3.0-or-later, keep
copyright and license notices, and include the license text; the software comes with no
warranty. See <https://www.gnu.org/licenses/gpl-3.0.html>.

Contributions are accepted **inbound=outbound**: by submitting a contribution you license it
under GPL-3.0-or-later, the same terms as the project. No copyright assignment or CLA is
required; contributors retain copyright in their contributions, so any future relicensing would
require contributor permission.
