<img src="logo.svg" width="72" height="72" alt="Aetherion logo">

# Aetherion SDK

**Python SDK, UI schema and plugin contract for Aetherion — an early local-first Android Notes and plugin proof of concept.**

Repositories:

- **Aetherion-app** — Android host, Notes API and plugin manager:
  <https://github.com/Animesh-Varma/Aetherion-app>
- **Aetherion-SDK** (this repo) — Python SDK, UI schema, plugin contract and local plugin tooling.
- **Aetherion-hub** — plugin registry and static storefront:
  <https://github.com/Animesh-Varma/Aetherion-hub> ·
  <https://animesh-varma.github.io/Aetherion-hub/>

SDK availability page: <https://animesh-varma.github.io/Aetherion-SDK/> — the six live-verified
items are re-checked daily by a private Realme 7 checker dispatched via ntfy by
`.github/workflows/daily-verify.yml`; the sanitized results live in `reports/` (`latest.json`,
`history.json` and a dated Markdown report). Only a real signed-in run with all six per-item
results is published: a failed sign-in, device/helper error, timeout or malformed/partial result
never replaces the reports or page. The workflow makes three dispatch attempts for transient
device/network/helper failures (root daemon, credential staging, checker instrumentation, network
or generic check errors); a transient sign-in network/5xx failure gets at most one extra attempt,
and challenge/consent/invalid-credential/2FA/rate-limit failures are not retried. If the Realme 7
checker does not respond, or a check/sign-in still fails after the bounded retries, the workflow
fails and sends a clear Gmail API failure alert (the last known good reports/page remain live);
items are only marked `broken` from a real per-item result after a successful sign-in. Network-only
item failures are retried twice inside the harness with short backoff (1.5s, 3s); if network
failures affect most live items (4+ of 6) the run is treated as a transient device check error,
not item breakage. When a real item breaks, a Gmail API alert goes to the `AETHERION_NOTIFY_EMAIL`
secret recipient; an optional `AETHERION_ALERT_SENDER` secret sets the From header (otherwise
Gmail uses the authenticated account). A missing or invalid harness result writes nothing,
commits nothing, and preserves the last good reports; a failure alert is sent for persistent
errors.

Contact: <animesh_varma@protonmail.com>

> **Status:** public v0.0.1 (Hedgehog) preview. Not production-ready. Use a test account and a
> device you control. **Accounts with 2FA are not currently supported.** Plugins run in-process
> in the app's embedded Python runtime (Chaquopy) under a **restricted Python sandbox** (AST
> validation + runtime allowlists). That's an in-process restriction, not OS-process isolation.

Aetherion is an independent proof of concept, not affiliated with or endorsed by Meta Platforms,
Inc. or Instagram. Use it in line with applicable terms, and only with accounts and devices you
control.

## Install and test

The SDK has no runtime dependencies and supports Python 3.8+.

```bash
python -m pip install -e .
python -m pytest
```

The PyPI package is **`aetherion-sdk`**. Releases go out from `.github/workflows/publish.yml`
when a GitHub release is published, using PyPI trusted publishing (environment `release`; no API
token is stored in the repo). The PyPI project `aetherion-sdk` has to match the GitHub claims
exactly (case-sensitive):

| Field | Value |
|---|---|
| PyPI project name | `aetherion-sdk` |
| Owner | `Animesh-Varma` |
| Repository | `Aetherion-SDK` |
| Workflow filename | `publish.yml` |
| Environment | `release` |

If the release isn't on PyPI yet, install from a source checkout as above.

## Quick start

`AetherionSDK` exposes module namespaces (`notes`, `net`, `media`, `profile`, `feed`, `posts`,
`stories`, `highlights`, `dm`, `groups`, `suggested_users`, `info`, `account`, `data_fetching`,
`search`, `live`, `misc`, `events`) plus a mock mode for local development:

```python
from aetherion import AetherionSDK

sdk = AetherionSDK(mock_mode=True)
sdk.notes.create(text="Hello from the SDK")
sdk.notes.parse(scope="inbox_tray")
sdk.notes.delete(note_id="example-note-id")
```

Custom transports implement `aetherion.core.transport.BaseTransport.send(request)` and return
JSON-compatible response dictionaries. Action envelopes are built by
`src/aetherion/core/contract.py`.

## Plugin contract

A plugin is a standalone Python module with top-level `build_ui()` and `run()` callables:

```python
from aetherion.plugins import PluginLogger
from aetherion.ui import StringField, UIBuilder

PLUGIN_PERMISSIONS = {
    "actions": ["notes.create"],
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
        settings={"note": StringField("Note", persistent=True, multiline=True)},
    )

def run(sdk, options, log=None):
    logger = PluginLogger(sdk, log)
    logger("Updating your note…")
    response = sdk.notes.create(text=str(options.get("note") or "").strip())
    return {"ok": response.get("status") == "SUCCESS"}
```

- `build_ui()` returns a `UIBuilder` (or compatible schema dict). The host only renders fields
  the plugin declares.
- `run(sdk, options, log=None)` gets the SDK, option values keyed by field key, and an optional
  log callback. Return a small JSON-serializable dict, with `ok: false` and an `error` message
  for expected failures. Don't log secrets or personal data.
- `PLUGIN_PERMISSIONS` must be a top-level literal. The host reads plugin permissions statically
  (AST) before import, so dynamic values are rejected. `PLUGIN_TITLE`, `PLUGIN_VERSION` and
  `PLUGIN_AUTHOR` are only local development conveniences; the app uses the Hub or app manifest
  as the authoritative source for display and trust.

### Scopes and host behaviour

| Permission | Meaning |
|---|---|
| `actions` | Host actions a plugin may call (`notes.read`, `notes.create`, `notes.delete`, `profile.read`, `media.read`). |
| `network_domains` | Exact HTTPS hosts allowed for host-mediated text/JSON reads (no wildcards). |
| `storage` | Whether the plugin may keep non-ephemeral settings and `misc.memory_save`/`memory_retrieve` values. |
| `secrets` | Field names the host may store encrypted via Android Keystore and mask in the UI. |
| `background_work` | Explicit permission to run or act outside the foreground; default `false`. |
| `no_step` | Default `false`: the host does automatic read-only native preparation before relevant actions; `true` opts out. |

Plugins run in-process and can only use the host actions and exact network hosts in their
consent snapshot. Notes writes need explicit approval for each run. **Reviewed** means the plugin
is listed in the Aetherion Hub and looked over by Aetherion's maintainer; it isn't a security
audit. Hub signature/allowlist verification isn't implemented yet.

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
        "note": StringField("Note", description="Line breaks are kept.", multiline=True),
        "text": StringField("Label", persistent=True),
    },
).to_schema()
assert schema["settings"]["note"]["multiline"] is True
```

## Example plugins

Example bundles live in `examples/plugins/`; the three user plugins and their READMEs are also
listed in the [Aetherion Hub](https://github.com/Animesh-Varma/Aetherion-hub):

- `profile_viewer.py` — **Profile Viewer**: open a profile you can view inside the app.
- `set_note.py` — **Set Note**: compose a Note with text, music, location, GIF, style,
  audience and comments. Note text supports newlines.
- `euterpe.py` — **Euterpe**: share the currently playing or latest track as a Note, with
  optional matched music. Local now-playing is limited to **user-selected music apps**
  (`music_apps` app picker; default none) and uses the device media session event-driven with
  no network wait. If no selected app is playing, the **on-by-default** username-only Last.fm
  fallback reads `lfm.xiffy.nl`: best-effort live now-playing row first (first item without
  `pubDate`), otherwise the latest scrobbled track; lookups are throttled (minimum 8 seconds
  between requests). When a track is found, `attach_music` (default on) calls
  `notes.find_music` and attaches the closest match to `notes.create(music=...)`; matching is
  approximate and may attach an unintended or close match, so it can be disabled for text-only
  Notes. Idle notes never attach music. `playing_text` supports `{title}`, `{artist}` and
  `{album}` (default `Currently listening to {title} — {artist}`). `idle_text` defaults to two
  lines, `Not listening to anything right now` followed by `Last listened at {last_listened_at}`,
  and supports `{last_listened_hm}` (`2 hours 15 mins`, `45 mins`), `{last_listened_mins}`
  (`135 mins`), `{last_listened_at}` (`3 dec 4:54 AM`) and `{last_listened_at_24}`
  (`3 dec 16:54`); unknown timestamps render `never`. Newlines are preserved. Plugin logs
  include the track title/artist when a track is found and the selected app package for local
  now-playing (never usernames or IDs).
  A cold auto-sync tick with music apps selected does not write an idle note until playback has
  been observed or the user runs Update note. Permissions are `media.read`, `notes.create`,
  `notes.read` (music lookup), `lfm.xiffy.nl`, storage and `background_work: true`.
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

## Limits

- Early public preview; no production or security guarantees. Plugins run in a restricted
  in-process Python sandbox, not OS-process isolation.
- The host enforces declared actions, exact network hosts and consent snapshots; the UI and
  write-approval rules live in Aetherion-app.
- No Hub signature or allowlist verification yet; Reviewed just means listed in the Hub.
- Protocol behaviour and platform rules can change. Use test accounts and devices you control.

## License

Copyright (C) 2026 Animesh Varma.

Licensed under **GPL-3.0-or-later** (see `LICENSE` and `pyproject.toml`). You may use, study,
modify and redistribute under the GNU General Public License v3.0 or later; distributed copies
or derivatives must provide corresponding source under the same license and keep notices. The
software comes with no warranty. See <https://www.gnu.org/licenses/gpl-3.0.html>.

Contributions are accepted **inbound=outbound** under GPL-3.0-or-later (no CLA or copyright
assignment; contributors keep their copyright). Contact:
<animesh_varma@protonmail.com>.
