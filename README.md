<img src="logo.svg" width="72" height="72" alt="Aetherion logo">

# AETHERION SDK

**Python SDK, UI schema and plugin contract for Aetherion — an open-source, local-first Instagram client for Android.**

![Version](https://img.shields.io/badge/Version-v0.0.1%20Preview-blue?style=flat-square)
![License: GPL v3](https://img.shields.io/badge/License-GPLv3-green.svg?style=flat-square)

[Aetherion](https://github.com/Animesh-Varma/Aetherion) · [Aetherion-app](https://github.com/Animesh-Varma/Aetherion-app) · [Aetherion-hub](https://github.com/Animesh-Varma/Aetherion-hub) · [SDK availability](https://animesh-varma.github.io/Aetherion-SDK/)

Aetherion SDK is the Python side of Aetherion: the plugin contract, UI schema and local tooling for checking and compiling plugin bundles. The Android app embeds the same source and runs plugins in its restricted Python runtime.

> [!NOTE]
> **Status:** public v0.0.1 (Hedgehog) preview. Not production-ready. Use a test account and a device you control. **Accounts with 2FA are not currently supported.** Plugins run in-process in the app's embedded Python runtime (Chaquopy) under a **restricted Python sandbox** (AST validation + runtime allowlists). That's an in-process restriction, not OS-process isolation.
>
> Aetherion is an independent project, not affiliated with, authorized by, or endorsed by Meta Platforms, Inc. or Instagram. This is an unofficial client and SDK for personal use, provided as-is and at your own risk.

---

## Install and test

The SDK has no runtime dependencies and supports Python 3.10+.

```bash
python -m pip install aetherion-sdk
# or from a source checkout:
python -m pip install -e .
python -m pytest
```

The PyPI package is `aetherion-sdk`. If it isn't there yet, install from source as above.

---

## Quick start

`AetherionSDK` exposes module namespaces (`notes`, `profile`, `media`, `net`, `feed`, `posts`,
`stories`, `highlights`, `dm`, `groups`, `suggested_users`, `info`, `account`, `data`,
`search`, `live`, `misc`, `events`) plus a mock mode for local development:

```python
from aetherion import AetherionSDK

sdk = AetherionSDK(mock_mode=True)
sdk.profile.get_profile(username="example")
sdk.profile.get_post_count(username="example")
sdk.profile.parse_description(username="example")
```

Custom transports implement `aetherion.core.transport.BaseTransport.send(request)` and return
JSON-compatible response dictionaries. Action envelopes are built by
`src/aetherion/core/contract.py`.

---

## Plugin contract

A plugin is a standalone Python module with top-level `build_ui()` and `run()` callables:

```python
from aetherion.plugins import PluginLogger
from aetherion.ui import StringField, UIBuilder

PLUGIN_PERMISSIONS = {
    "actions": ["profile.read"],
    "network_domains": [],
    "storage": True,
    "secrets": [],
    "background_work": False,
    "no_step": False,
}

def build_ui():
    return UIBuilder(
        title="My Plugin",
        description="Example plugin.",
        settings={"username": StringField("Username", persistent=True)},
    )

def run(sdk, options, log=None):
    logger = PluginLogger(sdk, log)
    logger("Looking up profile...")
    response = sdk.profile.get_profile(username=str(options.get("username") or "").strip())
    return {"ok": response.get("status") == "SUCCESS"}
```

- `build_ui()` returns a `UIBuilder` (or compatible schema dict). The host only renders fields
  the plugin declares.
- `run(sdk, options, log=None)` gets the SDK, option values keyed by field key, and an optional
  log callback. Return a JSON-serializable dict, with `ok: false` and an `error` message
  for expected failures. Don't log secrets or personal data.
- `PLUGIN_PERMISSIONS` must be a top-level literal. The host reads plugin permissions statically
  (AST) before import, so dynamic values are rejected. `PLUGIN_TITLE`, `PLUGIN_VERSION` and
  `PLUGIN_AUTHOR` are only local development conveniences; the app uses the Hub or app manifest
  as the authoritative source for display and trust.

### Scopes and host behaviour

| Permission | Meaning |
|---|---|
| `actions` | Host actions a plugin may call (for example `profile.read`, `media.read`). |
| `network_domains` | Exact HTTPS hosts allowed for host-mediated text/JSON reads (no wildcards). |
| `storage` | Whether the plugin may keep non-ephemeral settings and `misc.memory_save`/`memory_retrieve` values. |
| `secrets` | Field names the host may store encrypted via Android Keystore and mask in the UI. |
| `background_work` | Explicit permission to run or act outside the foreground; default `false`. |
| `no_step` | Default `false`: the host does automatic read-only native preparation before relevant actions; `true` opts out. |

Plugins run in-process and can only use the host actions and exact network hosts in their
consent snapshot. Notes writes need explicit approval for each run. **Reviewed** means the plugin
was looked over for safety before listing; it is not a guarantee and does not prevent mistakes or
negligence by plugin authors or users — always check the permissions a plugin requests and do your
own diligence. Hub signature/allowlist verification isn't implemented yet.

### Restricted Python sandbox

`aetherion.sandbox` is shared by `plugin_tools` (check/compile) and the app host at install,
static discovery, load and run:

- **AST validation** allowlists imports (`aetherion.plugins`, `aetherion.ui`, and safe pure
  stdlib modules such as `json`, `re`, `math`, `time`, `datetime`, `hashlib`, `hmac`,
  `base64`, `urllib.parse`, `email.utils`, `xml.etree.ElementTree`, `typing`, `collections`,
  `itertools`, `functools`, `string`, `unicodedata`, `statistics`). It rejects `os`, `sys`,
  `subprocess`, `socket`, `ssl`, `http`, `urllib.request`, `pathlib`, `io`, `shutil`,
  `tempfile`, `ctypes`, `importlib`, `builtins`, `pickle`, `marshal`, class definitions,
  relative imports and wildcard imports.
- **Restricted names/attributes** reject `eval`, `exec`, `compile`, `open`, `input`,
  `__import__`, `globals`, `locals`, `vars`, `getattr`, `setattr`, `delattr`, `breakpoint`,
  `memoryview`, dunder/private attribute access (`_`-prefixed) and format-string attribute
  traversal (`str.format`/`format_map`).
- **Runtime allowlist** runs plugins with restricted builtins and a module proxy that exposes
  only allowlisted public attributes (for example `xml.etree.ElementTree.fromstring` is allowed
  while the file-reading `parse`/`iterparse` are not). All side effects, storage and network
  calls have to go through declared SDK/host actions and their scopes.

This raises the bar for plugin code and rejects unsafe files with a clear error, but it's
in-process Python restriction — **not OS-process isolation**, and not a security guarantee
beyond the host's declared-action and consent enforcement.

---

## UI schema

`UIBuilder(...).to_schema()` returns `plugin_title`, `plugin_description` and `settings` field
dicts. Field classes:

- `StringField(label, default="", description="", persistent=False, multiline=False)`
- `BoolField`, `IntField(min_val, max_val)`, `DropdownField(options)`, `OAuthField`
- Native pickers: `MusicPickerField`, `LocationPickerField`, `GifPickerField`,
  `StylePickerField(options)` and `AppPickerField` (`app_picker`, persistent list of selected
  package names populated by the host from installed/observed apps, default `[]`).
- Any field accepts `persistent=True` to keep the user's value across runs; `multiline=True` on
  `StringField` keeps line breaks in a multi-line editor. Picker selections are ephemeral by
  default; a non-sensitive GIF idle choice may opt in to persistence as `gif_media_id`/optional
  `is_sticker` only. Music and location pickers are never persisted.

```python
from aetherion.ui import StringField, UIBuilder

schema = UIBuilder(
    title="Example",
    description="Demo",
    settings={
        "text": StringField("Label", description="Line breaks are kept.", multiline=True),
        "name": StringField("Name", persistent=True),
    },
).to_schema()
assert schema["settings"]["text"]["multiline"] is True
```

---

## Example plugins

Example bundles live in `examples/plugins/`; the three user plugins and their READMEs are also
listed in the Aetherion Hub:

- `profile_viewer.py` — **Profile Viewer**: open an Instagram profile you can view inside the app.
- `set_note.py` — **Set Note**: compose a Note with text, music, location, GIF, style,
  audience and comments. Note text supports newlines.
- `euterpe.py` — **Euterpe**: share the currently playing track as a Note, or an idle Note
  with when you last listened, with optional matched music. Local now-playing is limited to
  **user-selected music apps** (`music_apps` app picker; default none) and uses the device media
  session event-driven with no network wait, gated on audible music playback. If no selected app
  is playing, the **on-by-default** username-only Last.fm fallback reads `lfm.xiffy.nl`: a live
  now-playing row (no `pubDate`) counts as playing. A recent scrobble (with `pubDate`) is not a
  playing track — it only updates the stored last-listened time for the idle Note and never
  updates `playing_text` or attaches music. Lookups are throttled (minimum 8 seconds between
  requests). When a track is found,
  `attach_music` (default on) calls `notes.find_music` and attaches the closest match to
  `notes.create(music=...)`; matching is approximate and may attach an unintended or close match,
  so it can be disabled for text-only Notes. Idle Notes never attach music. `playing_text`
  supports `{title}`, `{artist}` and `{album}` (default `Currently listening to {title} — {artist}`).
  `idle_text` defaults to two lines, `Not listening to anything right now` followed by
  `Last listened at {last_listened_at}`, and supports `{last_listened_hm}` (`2 hours 15 mins`,
  `45 mins`), `{last_listened_mins}` (`135 mins`), `{last_listened_at}` (`3 dec 4:54 AM`) and
  `{last_listened_at_24}` (`3 dec 16:54`); unknown timestamps render `never`. Newlines are
  preserved. Plugin logs include the track title/artist when a track is found and the selected
  app package for local now-playing (never usernames or IDs). A cold auto-sync tick with music
  apps selected does not write an idle Note until playback has been observed or the user runs
  Update note. Permissions are `media.read`, `notes.create`, `notes.read` (music lookup),
  `lfm.xiffy.nl`, storage and `background_work: true`.
- `notes_test.py` — developer fixture covering Notes parameters.

### Local plugin tooling

```bash
# Validate sandbox policy, metadata, literal PLUGIN_PERMISSIONS and build_ui() schemas
PYTHONPATH=src python -m aetherion.plugin_tools check examples/plugins

# Compile local .py plugins to .pyc + dev manifest.json
PYTHONPATH=src python -m aetherion.plugin_tools compile examples/plugins build/plugins
```

The compile command's `manifest.json` is local development output and isn't authoritative for
display or trust. The app's **Add plugin** takes local `.py` sources; compiled `.pyc` bundles
need an authoritative Hub manifest.

To list a plugin on the Aetherion Hub, open a pull request to [Aetherion-hub](https://github.com/Animesh-Varma/Aetherion-hub) (preferred — see the [PR template](https://github.com/Animesh-Varma/Aetherion-hub/blob/master/.github/PULL_REQUEST_TEMPLATE.md); contributors are credited on the Hub repository) or use the [Submit a plugin](https://forms.gle/kAtqbz25WWVU88Vt9) form. To report a listed plugin, use [Report a plugin](https://forms.gle/ciwifu6R62FmUgBB7).

---

## Daily availability

The SDK availability page tracks protocol items covered by the SDK; the six live-verified items are re-checked daily by a private Realme 7
checker. Sanitized results live in `reports/` (`latest.json`, `history.json` and a dated Markdown
report). Only a real signed-in run with all six per-item results is published; a failed sign-in,
device/helper error or missing result never replaces the reports or page, and items are marked
broken only from a real per-item failure after a successful sign-in.

---

## Repository layout

```
src/aetherion/
├─ core/        action contract, transport, events, SDK entry point
├─ modules/     notes, media, profile, net, feed, posts, stories, dm, ...
├─ ui/          UIBuilder and field types
├─ plugins/     PluginLogger
├─ sandbox.py   restricted AST/runtime sandbox policy
└─ plugin_tools.py  check/compile plugin CLI
examples/plugins/  example plugins and developer fixture
tests/             pytest suite
index.html, style.css, theme.js, status.js  static SDK availability page
reports/           daily availability reports (latest, 31-day history, dated Markdown)
.github/           daily Realme 7 dispatch workflow and report/alert scripts
```

---

## Limits

- Early public preview; no production or security guarantees. Plugins run in a restricted
  in-process Python sandbox, not OS-process isolation.
- The host enforces declared actions, exact network hosts and consent snapshots; the UI and
  write-approval rules live in Aetherion-app.
- No Hub signature or allowlist verification yet; **Reviewed** only means the plugin was looked over for safety before listing — it is not a guarantee, so check permissions and do your own diligence.
- Protocol behaviour and platform rules can change. Use test accounts and devices you control.

---

## Contact

Have something to say!

Email: `animesh_varma@protonmail.com`

**Note:** I am a high school student building this project in my spare time. This is my first real attempt at a client and plugin ecosystem, so it's an ongoing learning process — there will be mistakes and rough edges. Contributors, pull requests, plugin ideas and general advice are always more than welcome!
