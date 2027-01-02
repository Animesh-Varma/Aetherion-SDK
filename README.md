<img src="logo.svg" width="72" height="72" alt="Aetherion logo">

# AETHERION SDK

**Python SDK, UI schema and plugin framework for Aetherion — an open-source, local-first Instagram client for Android.**

[![Version](https://img.shields.io/badge/Version-v0.0.1%20Preview-blue?style=flat-square)](https://github.com/Animesh-Varma/Aetherion-SDK/releases)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-green.svg?style=flat-square)](https://github.com/Animesh-Varma/Aetherion-SDK/blob/master/LICENSE)

[Aetherion](https://github.com/Animesh-Varma/Aetherion) · [Aetherion-app](https://github.com/Animesh-Varma/Aetherion-app) · [Aetherion-hub](https://github.com/Animesh-Varma/Aetherion-hub) · [SDK availability](https://animesh-varma.github.io/Aetherion-SDK/)

Aetherion SDK is the Python side of Aetherion: helpers and local tooling for building, checking and compiling plugins, plus the UI schema helpers they use. A plugin is a standalone Python module with top-level `build_ui()` and `run()` functions and static declared permissions. The Android app embeds the same source and runs plugins in its restricted Python runtime.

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

The PyPI package is `aetherion-sdk`. You can also install from source as above.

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

## How plugins work

A plugin is a standalone Python module with top-level `build_ui()` and `run()` callables and a static `PLUGIN_PERMISSIONS` declaration:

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
| `actions` | Permission scopes that gate host actions (for example `profile.read`, `media.read`, `notes.read`, `notes.create`, `notes.delete`). The host rejects calls not covered by a granted scope; `misc.log_info`/`misc.log_error` are scope-free local-only sanitized logging actions (still foreground-gated). |
| `network_domains` | Exact lowercase HTTPS hostnames allowed for host-mediated `net.get_json`/`net.get_text` reads, enforced per plugin. No wildcards, schemes, paths, ports, or userinfo; `http` and non-default ports are refused, and redirects are not followed. |
| `storage` | Whether the plugin may keep non-ephemeral settings and `misc.memory_save`/`memory_retrieve` values. |
| `secrets` | Field names the host may store encrypted via Android Keystore and mask in the UI. |
| `background_work` | Explicit permission to run or act outside the foreground; default `false`. |
| `no_step` | Default `false`: the host does automatic read-only native preparation before relevant actions; `true` opts out. |

Plugins run in-process and can only use the host actions and exact network hosts in their
consent snapshot. Notes writes need explicit approval for each run. **Reviewed** means the plugin
was looked over for safety before listing; it is not a guarantee and does not prevent mistakes or
negligence by plugin authors or users — always check the permissions a plugin requests and do your
own diligence. Hub-owned signing and allowlist verification are not implemented yet; bundle
SHA-256 is checked against the manifest.

### Restricted Python sandbox

Plugins run in a restricted in-process Python environment shared by the local plugin tools and the
Android app. All side effects, storage and network calls go through declared host actions and
approved hosts. This is not OS-process isolation and is not a security guarantee; the host's
action, consent and network checks are the enforcement boundary.

---

## UI schema

`UIBuilder(...).to_schema()` returns `plugin_title`, `plugin_description` and `settings` field
dicts. The host renders a fixed set of native field types; arbitrary plugin-defined UI widgets are
not supported yet. Field classes:

- `StringField(label, default="", description="", persistent=False, multiline=False)`
- `BoolField`, `IntField(min_val, max_val)`, `DropdownField(options)`, `OAuthField`
- Native pickers: `MusicPickerField`, `LocationPickerField`, `GifPickerField`,
  `StylePickerField(options)` and `AppPickerField` (`app_picker`, persistent list of selected
  package names populated by the host from installed/observed apps, default `[]`).

All fields accept `persistent=True`: persistent values are stored locally per plugin only when
persistence/storage is allowed, and the host validates stored values before using them. Picker
values follow the same general rule with a few data-dependent limits:

- Music picker values carry short-lived browse/alacorn session IDs that go stale across runs, so
  they are ephemeral only.
- Location picker values carry precise coordinates, so they are ephemeral only.
- GIF picker values can persist a sanitized `gif_media_id` with an optional `is_sticker` flag when
  `persistent=True`.
- App picker values store the selected package names when `persistent=True`.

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
- `euterpe.py` — **Euterpe**: demo plugin that shows your current track as a Note, or an idle Note with when you last listened.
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

The SDK availability page tracks protocol items covered by the SDK; the current live-verified items are re-checked daily by a private device
checker. Sanitized results live in `reports/` (`latest.json`, `history.json` and a dated Markdown
report). Only a real signed-in run with all per-item results is published; a failed sign-in,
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
.github/           daily device dispatch workflow and report/alert scripts
```

---

## Limits

- Early public preview; no production or security guarantees. Plugins run in a restricted
  in-process Python sandbox, not OS-process isolation.
- The host enforces declared action scopes, per-plugin exact network hosts and consent snapshots;
  the UI and write-approval rules live in Aetherion-app.
- Hub-owned signing and allowlist verification are not implemented yet; bundle SHA-256 is checked
  against the manifest. **Reviewed** only means the plugin was looked over for safety before
  listing — it is not a guarantee, so check permissions and do your own diligence.
- Protocol behaviour and platform rules can change. Use test accounts and devices you control.

---

## Reporting vulnerabilities

If you find a security vulnerability, please email **animesh_varma@protonmail.com** privately
instead of opening a public issue, and see [SECURITY.md](SECURITY.md) for the disclosure
guidelines. Please don't include real credentials, session data, or private account details in
your report. This is a volunteer project, so responses are best-effort and there is no bug bounty.

---

## Contact

Have something to say?

Email: `animesh_varma@protonmail.com`

**Note:** I am a high school student building this project in my spare time. This is my first real attempt at a client and plugin ecosystem, so it's an ongoing learning process — there will be mistakes and rough edges. Contributors, pull requests, plugin ideas and general advice are always more than welcome!
