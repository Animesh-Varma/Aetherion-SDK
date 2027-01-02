from html.parser import HTMLParser
from pathlib import Path

PAGE_PATH = Path(__file__).resolve().parents[1] / "index.html"
VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}
ITEM_SPAN_KEYS = {
    "item-index": "index",
    "item-name": "name",
    "item-api": "api",
}
VERIFIED_INDICES = {"001", "002", "003", "004", "005", "027"}


class AvailabilityParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.errors = []
        self.items = []
        self.current = None
        self.capture = None
        self.capture_buf = []
        self.scripts = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        if tag in VOID_TAGS:
            if tag == "script":
                self.scripts.append(attr_map)
            if tag == "link":
                self.links.append(attr_map)
            return
        self.stack.append(tag)
        if tag == "li" and "item" in attr_map.get("class", "").split():
            self.current = {
                "status": attr_map.get("data-status"),
                "category": attr_map.get("data-category"),
                "index": None,
                "name": None,
                "api": None,
                "badge": None,
            }
            self.items.append(self.current)
        if self.current is not None and tag == "span":
            classes = attr_map.get("class", "").split()
            for key in ("item-index", "item-name", "item-api", "status"):
                if key in classes:
                    self.capture = key
                    self.capture_buf = []
        if tag == "script":
            self.scripts.append(attr_map)
        if tag == "link":
            self.links.append(attr_map)

    def handle_startendtag(self, tag, attrs):
        attr_map = dict(attrs)
        if tag == "script":
            self.scripts.append(attr_map)
        if tag == "link":
            self.links.append(attr_map)

    def handle_data(self, data):
        if self.capture is not None:
            self.capture_buf.append(data)

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        if self.capture is not None and tag == "span":
            value = "".join(self.capture_buf).strip()
            if self.current is not None:
                if self.capture == "status":
                    self.current["badge"] = value
                else:
                    self.current[ITEM_SPAN_KEYS[self.capture]] = value
            self.capture = None
            self.capture_buf = []
        if not self.stack or self.stack[-1] != tag:
            self.errors.append((tag, tuple(self.stack[-3:])))
            return
        self.stack.pop()
        if tag == "li":
            self.current = None


def parse_page():
    parser = AvailabilityParser()
    parser.feed(PAGE_PATH.read_text(encoding="utf-8"))
    parser.close()
    return parser


def test_availability_page_has_balanced_html():
    parser = parse_page()
    assert parser.errors == []
    assert parser.stack == []


def test_availability_page_lists_119_items_with_only_verified_ticked():
    parser = parse_page()
    items = parser.items
    assert len(items) == 119
    indices = [item["index"] for item in items]
    assert len(set(indices)) == 119
    assert sorted(indices) == [f"{number:03d}" for number in range(1, 120)]
    assert all(item["name"] and item["api"] and item["category"] for item in items)

    verified = [item for item in items if item["status"] == "verified"]
    incoming = [item for item in items if item["status"] == "incoming"]
    assert {item["index"] for item in verified} == VERIFIED_INDICES
    assert len(verified) == 6
    assert len(incoming) == 113
    assert all(item["badge"] == "✓ Live-verified" for item in verified)
    assert all(item["badge"] == "Incoming / planned" for item in incoming)

    by_index = {item["index"]: item for item in items}
    assert by_index["001"]["name"] == "Colour"
    assert by_index["002"]["name"] == "Music"
    assert by_index["003"]["name"] == "Visibility"
    assert by_index["004"]["name"] == "GIF"
    assert by_index["005"]["name"] == "Location"
    assert by_index["027"]["name"] == "Post Count"
    # Risk-prone legacy labels use neutral, descriptive names.
    assert by_index["072"]["name"] == "Session pacing"
    assert by_index["072"]["api"] == "misc.session_pacing"
    assert by_index["096"]["name"] == "Set request spacing"
    assert by_index["096"]["api"] == "account.set_request_spacing"
    assert by_index["097"]["name"] == "Configure rate limit"
    assert by_index["097"]["api"] == "account.configure_rate_limit"
    html = PAGE_PATH.read_text(encoding="utf-8")
    for legacy in (
        "Mimic human",
        "misc.mimic_human",
        "Set human jitter",
        "account.set_human_jitter",
        "Suggest rate limit",
        "account.suggest_rate_limit",
    ):
        assert legacy not in html


def test_availability_page_uses_local_assets_and_current_wording():
    html = PAGE_PATH.read_text(encoding="utf-8")
    parser = parse_page()
    assert [script.get("src", "").split("?")[0] for script in parser.scripts] == ["theme.js", "status.js"]
    stylesheets = [link.get("href", "").split("?")[0] for link in parser.links if link.get("rel") == "stylesheet"]
    assert stylesheets == ["style.css"]
    icons = [link.get("href") for link in parser.links if link.get("rel") == "icon"]
    assert icons == ["logo.svg"]
    assert 'src="logo.svg"' in html
    assert (PAGE_PATH.parent / "logo.svg").is_file()
    assert (PAGE_PATH.parent / "status.js").is_file()
    assert all("http://" not in script.get("src", "") and "https://" not in script.get("src", "")
               for script in parser.scripts)
    assert ("in " + "sdk") not in html.lower()
    assert ("upcoming " + "/ planned") not in html.lower()
    lowered = html.lower()
    assert "original 119" not in lowered
    assert "original scope" not in lowered
    assert "live-verified in v0.0.1" not in lowered


def test_availability_page_has_dynamic_status_and_history_ui():
    html = PAGE_PATH.read_text(encoding="utf-8")
    assert 'id="last-checked"' in html
    assert "Last checked: awaiting daily report" in html
    assert 'id="stat-total"' in html
    assert 'id="stat-passed"' in html
    assert 'id="stat-broken"' in html
    assert 'id="stat-planned"' in html
    assert 'id="broken-trigger"' in html
    assert 'aria-haspopup="dialog"' in html
    assert 'aria-controls="history-panel"' in html
    assert 'id="history-panel"' in html
    assert 'role="dialog"' in html
    assert 'aria-modal="true"' in html
    assert 'id="history-overlay" hidden' in html
    assert 'id="history-close"' in html
    assert 'id="check-warning"' in html
    assert 'role="alert"' in html
    assert 'id="ig-versions"' in html
    assert '<button type="button" class="ig-versions" id="ig-versions"' in html
    assert 'aria-haspopup="dialog"' in html
    assert 'aria-controls="version-history-panel"' in html
    assert 'aria-expanded="false"' in html
    assert 'title="View Instagram version history"' in html
    assert "View Instagram version history" in html
    assert 'id="ig-reference-version"' in html
    assert 'id="ig-latest-version"' in html
    assert 'id="ig-latest-checked"' in html
    assert 'id="ig-version-indicator"' in html
    assert 'id="version-history-overlay" hidden' in html
    assert 'id="version-history-panel"' in html
    assert 'id="version-history-close"' in html
    assert 'id="version-history-body"' in html
    assert 'id="version-history-title"' in html
    assert 'id="version-history-desc"' in html
    assert html.count('aria-modal="true"') >= 2
    assert "Instagram reference" in html
    assert "Latest stable verified" in html
    assert 'data-summary-verified="notes"' in html
    assert 'data-summary-verified="profile"' in html
    assert 'data-summary-verified="all"' in html
    assert 'data-category-summary="notes"' in html
    assert 'data-category-summary="profile"' in html

    script = (PAGE_PATH.parent / "status.js").read_text(encoding="utf-8")
    assert "reports/latest.json" in script
    assert "reports/history.json" in script
    assert "not_checked" in script
    assert "check_status" in script
    assert "Check failed" in script
    assert "applyCheckError" in script
    assert "applyVersions" in script
    assert "instagram_reference_version" in script
    assert "instagram_latest_version" in script
    assert "instagram_latest_checked_at" in script
    assert "instagram_latest_status" in script
    assert "update planned" in script
    assert "latest check unavailable" in script
    assert "awaiting daily report" in script
    assert "no item breakage is implied" in script
    assert "renderVersionHistory" in script
    assert "classifyVersionDay" in script
    assert "version-history-overlay" in script
    assert "version-history-panel" in script
    assert "version-history-close" in script
    assert "Update available" in script
    assert "Up to date" in script
    assert "Not recorded" in script
    assert "Check unavailable" in script
    assert "reference update planned" in script
    assert "has-overflow" in script
    assert "aria-expanded" in script
    assert "tagName !== \"BUTTON\"" in script
    assert "no-store" in script
    assert "Data Fetching" not in script
    assert "http://" not in script and "https://" not in script
    assert "innerHTML" not in script

    assert 'isPlural(counts.broken, "broken")' not in script
    assert 'isPlural(day.brokenCount, "broken")' not in script
    assert 'counts.broken + " broken"' in script
    assert 'day.brokenCount + " broken"' in script
    assert "brokens" not in script

    css = (PAGE_PATH.parent / "style.css").read_text(encoding="utf-8")
    assert ".stat-broken" in css
    assert '.stat-broken[data-state="broken"]' in css
    assert 'data-state="clear"' in html
    assert "setBrokenState" in script
    assert "re-checked daily on a real Android test device" in html
    assert "scheduled Android emulator check" not in html
    assert ".status-broken" in css
    assert ".status-not-checked" in css
    assert ".check-warning" in css
    assert ".summary-not-checked" in css
    assert ".history-badge-error" in css
    assert ".last-checked" in css
    assert ".history-panel" in css
    assert ".ig-versions" in css
    assert ".ig-versions:hover" in css
    assert ".ig-versions:focus-visible" in css
    assert ".ig-version-indicator" in css
    assert ".ig-version-indicator-planned" in css
    assert ".sr-only" in css
    assert ".history-list.has-overflow" in css
    assert "max-height: 205px" in css
    assert ".history-list.version-history-list.has-overflow" in css
    assert "max-height: 320px" in css
    assert "overflow-y: auto" in css
    assert ".history-badge-update" in css
    assert ".history-badge-uptodate" in css
    assert ".history-badge-unrecorded" in css
    assert ".history-badge-unavailable" in css
    assert ".version-day-detail" in css
    assert "--broken" in css
