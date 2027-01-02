(function () {
  "use strict";

  var LIVE_INDICES = ["001", "002", "003", "004", "005", "027"];
  var LIVE_NAMES = {
    "001": "Colour",
    "002": "Music",
    "003": "Visibility",
    "004": "GIF",
    "005": "Location",
    "027": "Post Count"
  };
  var LIVE_CATEGORIES = {
    notes: {
      indices: ["001", "002", "003", "004", "005"],
      planned: 0,
      total: 5
    },
    profile: {
      indices: ["027"],
      planned: 9,
      total: 10
    }
  };
  var TOTAL_ITEMS = 119;
  var PLANNED_ITEMS = 113;
  var LATEST_URL = "reports/latest.json";
  var HISTORY_URL = "reports/history.json";
  var SCHEDULE_TITLE = "Daily check schedule: 06:30 UTC (12:00 IST)";

  var latestData = null;
  var historyData = null;
  var lastFocused = null;

  function byId(id) {
    return document.getElementById(id);
  }

  function pad2(value) {
    return value < 10 ? "0" + value : String(value);
  }

  function formatUtc(raw) {
    if (typeof raw !== "string" || !raw) return "";
    var parsed = new Date(raw);
    if (isNaN(parsed.getTime())) return "";
    return (
      parsed.getUTCFullYear() +
      "-" +
      pad2(parsed.getUTCMonth() + 1) +
      "-" +
      pad2(parsed.getUTCDate()) +
      " " +
      pad2(parsed.getUTCHours()) +
      ":" +
      pad2(parsed.getUTCMinutes()) +
      " UTC"
    );
  }

  function formatDate(date) {
    var parts = date.split("-");
    return parts[0] + "-" + parts[1] + "-" + parts[2];
  }

  function isPlural(count, word) {
    return count + " " + word + (count === 1 ? "" : "s");
  }

  function isLatestReport(data) {
    return Boolean(
      data &&
        typeof data === "object" &&
        typeof data.checked_at === "string" &&
        Array.isArray(data.items)
    );
  }

  function buildStatusMap(latest) {
    var map = {};
    LIVE_INDICES.forEach(function (index) {
      map[index] = {
        status: "broken",
        detail: "Missing from latest daily report."
      };
    });
    if (!latest || !Array.isArray(latest.items)) return map;
    latest.items.forEach(function (entry) {
      if (!entry || typeof entry !== "object") return;
      var index = String(entry.index || "");
      if (LIVE_INDICES.indexOf(index) === -1) return;
      var passed = String(entry.status || "").toLowerCase() === "passed";
      map[index] = {
        status: passed ? "passed" : "broken",
        detail:
          typeof entry.detail === "string" && entry.detail
            ? entry.detail
            : passed
              ? "Verified and cleaned up"
              : "Verification failed"
      };
    });
    return map;
  }

  function countsFor(statusMap, indices) {
    var passed = 0;
    var broken = 0;
    indices.forEach(function (index) {
      if (statusMap[index] && statusMap[index].status === "passed") {
        passed += 1;
      } else {
        broken += 1;
      }
    });
    return { passed: passed, broken: broken };
  }

  function setText(id, value) {
    var el = byId(id);
    if (el) el.textContent = String(value);
  }

  function cleanVersion(value, stableOnly) {
    if (typeof value !== "string") return "";
    var text = value.trim();
    if (!/^\d{1,4}(?:\.\d{1,4}){4}$/.test(text)) return "";
    if (stableOnly && Number(text.split(".")[3]) === 0) return "";
    return text;
  }

  function formatCheckedDate(raw) {
    if (typeof raw !== "string") return "";
    var match = /^(\d{4}-\d{2}-\d{2})/.exec(raw.trim());
    return match ? match[1] : "";
  }

  function applyVersions(latest, checkError) {
    var card = byId("ig-versions");
    var refEl = byId("ig-reference-version");
    var latestEl = byId("ig-latest-version");
    var checkedEl = byId("ig-latest-checked");
    var indicatorEl = byId("ig-version-indicator");
    if (!card || !refEl || !latestEl || !checkedEl || !indicatorEl) return;
    if (!latest || typeof latest !== "object") {
      card.setAttribute("data-state", "pending");
      refEl.textContent = "awaiting daily report";
      latestEl.textContent = "awaiting daily report";
      checkedEl.textContent = "";
      indicatorEl.hidden = true;
      indicatorEl.textContent = "";
      return;
    }
    var reference = cleanVersion(latest.instagram_reference_version, false);
    var latestVersion = cleanVersion(latest.instagram_latest_version, true);
    var checked = formatCheckedDate(latest.instagram_latest_checked_at);
    var status = latest.instagram_latest_status === "ok" ? "ok" : "unavailable";
    refEl.textContent = reference || "unknown";
    latestEl.textContent = latestVersion || "unknown";
    if (checkError) {
      checkedEl.textContent =
        latestVersion && checked ? "(last verified " + checked + ")" : "";
      indicatorEl.textContent = "awaiting successful check";
      indicatorEl.className = "ig-version-indicator";
      indicatorEl.setAttribute(
        "title",
        "Version details are shown after the next successful daily check."
      );
      indicatorEl.hidden = false;
      card.setAttribute("data-state", "check-error");
      return;
    }
    if (!latestVersion) {
      checkedEl.textContent = "(source unavailable)";
    } else if (status !== "ok") {
      checkedEl.textContent = checked
        ? "(last verified " + checked + ")"
        : "(latest check unavailable)";
    } else {
      checkedEl.textContent = checked ? "(checked " + checked + ")" : "";
    }
    var label = "";
    var kind = "";
    if (status !== "ok") {
      label = "latest check unavailable";
    } else if (reference && latestVersion && reference !== latestVersion) {
      label = "update planned";
      kind = "ig-version-indicator-planned";
    }
    if (label) {
      indicatorEl.textContent = label;
      indicatorEl.className = "ig-version-indicator" + (kind ? " " + kind : "");
      indicatorEl.hidden = false;
      indicatorEl.setAttribute(
        "title",
        status !== "ok"
          ? "The latest-version source was unavailable; showing the last verified value."
          : "The app's Instagram reference differs from the latest stable version; an update is planned."
      );
    } else {
      indicatorEl.hidden = true;
      indicatorEl.textContent = "";
      indicatorEl.className = "ig-version-indicator";
    }
    card.setAttribute(
      "data-state",
      status !== "ok"
        ? "stale"
        : reference && latestVersion && reference === latestVersion
          ? "matched"
          : "known"
    );
  }

  function renderVerifiedCell(cell, counts) {
    if (!cell) return;
    while (cell.firstChild) cell.removeChild(cell.firstChild);
    cell.appendChild(document.createTextNode(String(counts.passed)));
    if (counts.broken > 0) {
      var broken = document.createElement("span");
      broken.className = "summary-broken";
      broken.textContent = counts.broken + " broken";
      cell.appendChild(broken);
    }
  }

  function renderNotCheckedCell(cell) {
    if (!cell) return;
    while (cell.firstChild) cell.removeChild(cell.firstChild);
    cell.appendChild(document.createTextNode("—"));
    var label = document.createElement("span");
    label.className = "summary-not-checked";
    label.textContent = "not checked";
    cell.appendChild(label);
  }

  function updateLiveItems(statusMap) {
    var items = document.querySelectorAll(".item");
    Array.prototype.forEach.call(items, function (item) {
      var indexEl = item.querySelector(".item-index");
      var body = item.querySelector(".item-body");
      var badge = item.querySelector(".status");
      if (!indexEl || !body || !badge) return;
      var index = indexEl.textContent.trim();
      var result = statusMap[index];
      if (!result) return;

      var state = result.status;
      var passed = state === "passed";
      var notChecked = state === "not_checked";
      item.setAttribute(
        "data-live-status",
        passed ? "passed" : notChecked ? "not-checked" : "broken"
      );
      item.setAttribute(
        "data-status",
        passed ? "verified" : notChecked ? "not-checked" : "broken"
      );
      badge.className =
        "status " +
        (passed ? "status-verified" : notChecked ? "status-not-checked" : "status-broken");
      badge.textContent = passed ? "✓ Live-verified" : notChecked ? "Not checked" : "Broken";
      badge.setAttribute("title", result.detail);

      var detail = body.querySelector(".item-detail");
      if (passed) {
        if (detail) detail.parentNode.removeChild(detail);
      } else {
        if (!detail) {
          detail = document.createElement("span");
          detail.className = "item-detail";
          body.appendChild(detail);
        }
        detail.className = "item-detail" + (notChecked ? " item-detail-neutral" : "");
        detail.textContent = notChecked ? "Not checked this run" : result.detail;
      }
    });
  }

  function setBrokenState(broken) {
    var trigger = byId("broken-trigger");
    if (trigger) {
      trigger.setAttribute("data-state", broken > 0 ? "broken" : "clear");
    }
  }

  function updatePill(latest, passed, broken) {
    var pill = byId("last-checked");
    var label = byId("last-checked-text");
    if (!pill || !label) return;
    var stamp = formatUtc(latest.checked_at);
    var text = "Last checked: " + (stamp || "unknown time");
    text += " · " + passed + "/" + LIVE_INDICES.length + " passed";
    if (broken > 0) {
      text += " · " + isPlural(broken, "item") + " broken";
    }
    pill.setAttribute("data-state", broken === 0 ? "green" : "broken");
    label.textContent = text;
    pill.setAttribute("title", SCHEDULE_TITLE);
  }

  function setWarning(message) {
    var warning = byId("check-warning");
    if (!warning) return;
    if (message) {
      warning.textContent = message;
      warning.hidden = false;
    } else {
      warning.textContent = "";
      warning.hidden = true;
    }
  }

  function checkErrorDetail(latest) {
    if (latest && typeof latest.check_detail === "string" && latest.check_detail) {
      return latest.check_detail;
    }
    if (latest && latest.login && typeof latest.login.detail === "string" && latest.login.detail) {
      return latest.login.detail;
    }
    return "sign-in failed";
  }

  function applyCheckError(latest) {
    var detail = checkErrorDetail(latest);
    applyVersions(latest, true);
    var notCheckedMap = {};
    LIVE_INDICES.forEach(function (index) {
      notCheckedMap[index] = { status: "not_checked", detail: detail };
    });
    updateLiveItems(notCheckedMap);

    setText("stat-total", TOTAL_ITEMS);
    setText("stat-passed", "—");
    setText("stat-broken", "0");
    setText("stat-planned", PLANNED_ITEMS);
    setBrokenState(0);

    var trigger = byId("broken-trigger");
    if (trigger) {
      trigger.setAttribute(
        "aria-label",
        "Show last 31 days of verification history. Latest check failed; 0 broken live items."
      );
    }

    var pill = byId("last-checked");
    var label = byId("last-checked-text");
    if (pill && label) {
      pill.setAttribute("data-state", "error");
      pill.setAttribute("title", detail);
      label.textContent = "Last check failed: " + detail + " · items not checked";
    }
    setWarning(
      "Daily check failed: " +
        detail +
        ". The six live-verified items were not checked; no item breakage is implied."
    );

    renderNotCheckedCell(document.querySelector('[data-summary-verified="all"]'));
    Object.keys(LIVE_CATEGORIES).forEach(function (category) {
      var config = LIVE_CATEGORIES[category];
      renderNotCheckedCell(
        document.querySelector('[data-summary-verified="' + category + '"]')
      );
      var heading = document.querySelector(
        '[data-category-summary="' + category + '"]'
      );
      if (heading) {
        heading.textContent = [
          config.indices.length + " not checked",
          config.planned + " incoming / planned",
          config.total + " in category"
        ].join(" · ");
      }
    });
  }

  function applyNoReport() {
    applyVersions(null, false);
    var pill = byId("last-checked");
    var label = byId("last-checked-text");
    if (pill) {
      pill.setAttribute("data-state", "pending");
      pill.setAttribute("title", SCHEDULE_TITLE);
    }
    if (label) label.textContent = "Last checked: awaiting daily report";
    setWarning(null);
    setBrokenState(0);
    var trigger = byId("broken-trigger");
    if (trigger) {
      trigger.setAttribute(
        "aria-label",
        "Show last 31 days of verification history. No daily report yet."
      );
    }
  }

  function applyReport(latest) {
    var checkError =
      latest.check_status === "error" ||
      Boolean(latest.login && latest.login.status !== "ok");
    if (checkError) {
      applyCheckError(latest);
      return;
    }
    setWarning(null);
    applyVersions(latest, false);
    var statusMap = buildStatusMap(latest);
    var overall = countsFor(statusMap, LIVE_INDICES);
    updateLiveItems(statusMap);

    setText("stat-total", TOTAL_ITEMS);
    setText("stat-passed", overall.passed);
    setText("stat-broken", overall.broken);
    setText("stat-planned", PLANNED_ITEMS);
    setBrokenState(overall.broken);

    var trigger = byId("broken-trigger");
    if (trigger) {
      trigger.setAttribute(
        "aria-label",
        "Show last 31 days of verification history. " +
          isPlural(overall.broken, "broken live item") +
          "."
      );
    }

    updatePill(latest, overall.passed, overall.broken);

    renderVerifiedCell(
      document.querySelector('[data-summary-verified="all"]'),
      overall
    );
    Object.keys(LIVE_CATEGORIES).forEach(function (category) {
      var config = LIVE_CATEGORIES[category];
      var counts = countsFor(statusMap, config.indices);
      renderVerifiedCell(
        document.querySelector('[data-summary-verified="' + category + '"]'),
        counts
      );
      var heading = document.querySelector(
        '[data-category-summary="' + category + '"]'
      );
      if (heading) {
        var parts = [
          counts.passed + " live-verified"
        ];
        if (counts.broken > 0) {
          parts.push(counts.broken + " broken");
        }
        parts.push(config.planned + " incoming / planned");
        parts.push(config.total + " in category");
        heading.textContent = parts.join(" · ");
      }
    });
  }

  function normalizeDays(data) {
    if (!data || !Array.isArray(data.days)) return [];
    var days = [];
    data.days.forEach(function (day) {
      if (!day || typeof day !== "object") return;
      if (typeof day.date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(day.date)) {
        return;
      }
      var count = Number(day.broken_count);
      if (!isFinite(count) || count < 0) count = 0;
      count = Math.floor(count);
      var indices = [];
      if (Array.isArray(day.broken_indices)) {
        indices = day.broken_indices.map(function (index) {
          return String(index);
        });
      }
      var referenceVersion = cleanVersion(day.instagram_reference_version, false);
      var latestVersion = cleanVersion(day.instagram_latest_version, true);
      var latestChecked = formatCheckedDate(day.instagram_latest_checked_at);
      var latestStatus = "";
      if (latestVersion) {
        latestStatus =
          day.instagram_latest_status === "unavailable" ? "unavailable" : "ok";
      }
      days.push({
        date: day.date,
        checkStatus: day.check_status === "error" ? "error" : "ok",
        detail:
          typeof day.detail === "string" && day.detail ? day.detail : "",
        brokenCount: count,
        brokenIndices: indices,
        referenceVersion: referenceVersion,
        latestVersion: latestVersion,
        latestChecked: latestChecked,
        latestStatus: latestStatus
      });
    });
    days.sort(function (a, b) {
      return a.date < b.date ? -1 : a.date > b.date ? 1 : 0;
    });
    return days;
  }

  function renderHistory() {
    var body = byId("history-body");
    var desc = byId("history-desc");
    if (!body) return;
    while (body.firstChild) body.removeChild(body.firstChild);

    var days = normalizeDays(historyData).reverse();
    if (days.length === 0) {
      if (desc) desc.textContent = "Daily checks of the six live-verified items.";
      var empty = document.createElement("p");
      empty.className = "history-empty";
      empty.textContent =
        "No daily history yet. The first daily check will appear here.";
      body.appendChild(empty);
      return;
    }

    var brokenDays = days.filter(function (day) {
      return day.checkStatus !== "error" && day.brokenCount > 0;
    }).length;
    var errorDays = days.filter(function (day) {
      return day.checkStatus === "error";
    }).length;
    if (desc) {
      desc.textContent =
        "Daily checks of the six live-verified items · " +
        isPlural(days.length, "day") +
        " recorded" +
        (brokenDays > 0
          ? " · " + isPlural(brokenDays, "day") + " with breaks"
          : "") +
        (errorDays > 0
          ? " · " + isPlural(errorDays, "check") + " failed"
          : brokenDays > 0
            ? ""
            : " · no breaks");
    }

    var list = document.createElement("ul");
    list.className = "history-list";
    days.forEach(function (day) {
      var item = document.createElement("li");
      item.className = "history-day";
      item.setAttribute("data-date", day.date);
      item.setAttribute("data-check-status", day.checkStatus);
      item.setAttribute("data-broken-count", String(day.brokenCount));

      var date = document.createElement("span");
      date.className = "history-date";
      date.textContent = formatDate(day.date);
      item.appendChild(date);

      var badge = document.createElement("span");
      if (day.checkStatus === "error") {
        badge.className = "history-badge history-badge-error";
        badge.textContent = "Check failed";
        item.appendChild(badge);
        if (day.detail) {
          var detail = document.createElement("span");
          detail.className = "history-indices";
          detail.textContent = day.detail;
          item.appendChild(detail);
        }
      } else {
        var broken = day.brokenCount > 0;
        badge.className = "history-badge " + (broken ? "history-badge-broken" : "history-badge-ok");
        badge.textContent = broken ? day.brokenCount + " broken" : "No breaks";
        item.appendChild(badge);
        if (broken && day.brokenIndices.length > 0) {
          var indices = document.createElement("span");
          indices.className = "history-indices";
          indices.textContent =
            "Broken: " +
            day.brokenIndices
              .map(function (index) {
                return LIVE_NAMES[index] ? index + " " + LIVE_NAMES[index] : index;
              })
              .join(", ");
          item.appendChild(indices);
        }
      }
      list.appendChild(item);
    });
    if (days.length > 5) {
      list.className = "history-list has-overflow";
      list.setAttribute("tabindex", "0");
      list.setAttribute("aria-label", "Scrollable broken live item history");
    }
    body.appendChild(list);
  }

  function classifyVersionDay(day) {
    if (day.checkStatus === "error") {
      return { key: "error", label: "Check failed" };
    }
    if (!day.referenceVersion || (!day.latestVersion && !day.referenceVersion)) {
      return { key: "unrecorded", label: "Not recorded" };
    }
    if (!day.latestVersion || day.latestStatus !== "ok") {
      return { key: "unavailable", label: "Check unavailable" };
    }
    if (day.referenceVersion === day.latestVersion) {
      return { key: "uptodate", label: "Up to date" };
    }
    return { key: "update", label: "Update available" };
  }

  function versionDaySummary(day) {
    var parts = [];
    if (day.referenceVersion) {
      parts.push("Reference " + day.referenceVersion);
    }
    if (day.latestVersion) {
      var latest = "Latest stable " + day.latestVersion;
      if (day.latestStatus === "ok" && day.latestChecked) {
        latest += " (checked " + day.latestChecked + ")";
      } else if (day.latestStatus === "unavailable") {
        latest += " (check unavailable)";
      }
      parts.push(latest);
    }
    return parts.join(" · ");
  }

  function appendVersionDetail(item, text) {
    var detail = document.createElement("span");
    detail.className = "history-indices version-day-detail";
    detail.textContent = text;
    item.appendChild(detail);
  }

  function renderVersionHistory() {
    var body = byId("version-history-body");
    var desc = byId("version-history-desc");
    if (!body) return;
    while (body.firstChild) body.removeChild(body.firstChild);

    var days = normalizeDays(historyData).reverse();
    if (days.length === 0) {
      if (desc) {
        desc.textContent =
          "Daily checks of the Instagram reference version against the latest stable version.";
      }
      var empty = document.createElement("p");
      empty.className = "history-empty";
      empty.textContent =
        "No version history yet. It will appear after the first daily check.";
      body.appendChild(empty);
      return;
    }

    var rows = days.map(function (day) {
      return { day: day, state: classifyVersionDay(day) };
    });
    var updateDays = 0;
    var upToDateDays = 0;
    rows.forEach(function (row) {
      if (row.state.key === "update") updateDays += 1;
      else if (row.state.key === "uptodate") upToDateDays += 1;
    });
    if (desc) {
      desc.textContent =
        "Daily checks of the Instagram reference version against the latest stable version · " +
        isPlural(days.length, "day") +
        " recorded · " +
        isPlural(updateDays, "day") +
        " update available · " +
        isPlural(upToDateDays, "day") +
        " up to date";
    }

    var list = document.createElement("ul");
    list.className = "history-list version-history-list";
    rows.forEach(function (row) {
      var day = row.day;
      var state = row.state;
      var item = document.createElement("li");
      item.className = "history-day version-day";
      item.setAttribute("data-date", day.date);
      item.setAttribute("data-version-status", state.key);

      var date = document.createElement("span");
      date.className = "history-date";
      date.textContent = formatDate(day.date);
      item.appendChild(date);

      var badge = document.createElement("span");
      badge.className = "history-badge history-badge-" + state.key;
      badge.textContent = state.label;
      item.appendChild(badge);

      if (state.key === "error") {
        var summary = versionDaySummary(day);
        appendVersionDetail(
          item,
          (day.detail || "Daily check failed; version update not evaluated.") +
            (summary ? " · " + summary : "")
        );
      } else if (state.key === "unrecorded") {
        var partial = versionDaySummary(day);
        appendVersionDetail(
          item,
          partial
            ? "Version reference not recorded · " + partial
            : "Version data not recorded for this day."
        );
      } else if (state.key === "unavailable") {
        var unavailable =
          "Reference " + day.referenceVersion + " · Latest stable check unavailable";
        if (day.latestVersion) {
          unavailable += " (last verified " + day.latestVersion + ")";
        }
        appendVersionDetail(item, unavailable);
      } else {
        var detailText = versionDaySummary(day);
        if (state.key === "update") {
          detailText += " · reference update planned";
        }
        appendVersionDetail(item, detailText);
      }
      list.appendChild(item);
    });
    if (rows.length > 5) {
      list.className = "history-list version-history-list has-overflow";
      list.setAttribute("tabindex", "0");
      list.setAttribute("aria-label", "Scrollable Instagram version history");
    }
    body.appendChild(list);
  }

  function focusableIn(panel) {
    if (!panel) return [];
    var nodes = panel.querySelectorAll(
      'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
    );
    return Array.prototype.filter.call(nodes, function (node) {
      return !node.disabled && node.offsetParent !== null;
    });
  }

  var activeDialog = null;
  var HISTORY_DIALOG = {
    overlayId: "history-overlay",
    panelId: "history-panel",
    triggerId: "broken-trigger",
    closeId: "history-close",
    render: renderHistory
  };
  var VERSION_HISTORY_DIALOG = {
    overlayId: "version-history-overlay",
    panelId: "version-history-panel",
    triggerId: "ig-versions",
    closeId: "version-history-close",
    render: renderVersionHistory
  };

  function dialogParts(config) {
    return {
      overlay: byId(config.overlayId),
      panel: byId(config.panelId),
      trigger: byId(config.triggerId),
      closeButton: byId(config.closeId)
    };
  }

  function closeDialog(config, restoreFocus) {
    var parts = dialogParts(config);
    if (!parts.overlay || parts.overlay.hidden) return;
    parts.overlay.hidden = true;
    if (parts.trigger) parts.trigger.setAttribute("aria-expanded", "false");
    if (activeDialog === config) activeDialog = null;
    var anyOpen = false;
    [HISTORY_DIALOG, VERSION_HISTORY_DIALOG].forEach(function (candidate) {
      var overlay = byId(candidate.overlayId);
      if (overlay && !overlay.hidden) anyOpen = true;
    });
    if (!anyOpen) document.documentElement.classList.remove("history-open");
    if (restoreFocus) {
      if (lastFocused && typeof lastFocused.focus === "function") {
        lastFocused.focus();
      } else if (parts.trigger) {
        parts.trigger.focus();
      }
      lastFocused = null;
    }
  }

  function openDialog(config) {
    var parts = dialogParts(config);
    if (!parts.overlay || !parts.panel) return;
    if (activeDialog && activeDialog !== config) {
      closeDialog(activeDialog, false);
    }
    lastFocused = document.activeElement;
    config.render();
    parts.overlay.hidden = false;
    document.documentElement.classList.add("history-open");
    if (parts.trigger) parts.trigger.setAttribute("aria-expanded", "true");
    activeDialog = config;
    if (parts.closeButton) {
      parts.closeButton.focus();
    } else {
      parts.panel.focus();
    }
  }

  function closeHistory() {
    closeDialog(HISTORY_DIALOG, true);
  }

  function openHistory() {
    openDialog(HISTORY_DIALOG);
  }

  function closeVersionHistory() {
    closeDialog(VERSION_HISTORY_DIALOG, true);
  }

  function openVersionHistory() {
    openDialog(VERSION_HISTORY_DIALOG);
  }

  function wireDialog(config) {
    var parts = dialogParts(config);
    if (!parts.overlay || !parts.panel || !parts.trigger) return;
    parts.trigger.addEventListener("click", function () {
      if (parts.overlay.hidden) {
        openDialog(config);
      } else {
        closeDialog(config, true);
      }
    });
    if (parts.trigger.tagName !== "BUTTON") {
      parts.trigger.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          if (parts.overlay.hidden) openDialog(config);
          else closeDialog(config, true);
        }
      });
    }
    if (parts.closeButton) {
      parts.closeButton.addEventListener("click", function () {
        closeDialog(config, true);
      });
    }
    parts.overlay.addEventListener("click", function (event) {
      if (event.target === parts.overlay) closeDialog(config, true);
    });
  }

  function wireDialogs() {
    wireDialog(HISTORY_DIALOG);
    wireDialog(VERSION_HISTORY_DIALOG);
    document.addEventListener("keydown", function (event) {
      if (!activeDialog) return;
      var parts = dialogParts(activeDialog);
      if (!parts.overlay || parts.overlay.hidden) return;
      if (event.key === "Escape" || event.key === "Esc") {
        event.preventDefault();
        closeDialog(activeDialog, true);
        return;
      }
      if (event.key === "Tab") {
        var focusable = focusableIn(parts.panel);
        if (focusable.length === 0) {
          event.preventDefault();
          parts.panel.focus();
          return;
        }
        var first = focusable[0];
        var last = focusable[focusable.length - 1];
        var active = document.activeElement;
        if (event.shiftKey && (active === first || active === parts.panel)) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && active === last) {
          event.preventDefault();
          first.focus();
        }
      }
    });
  }

  function fetchJson(url) {
    if (typeof window.fetch !== "function") {
      return Promise.resolve(null);
    }
    return window
      .fetch(url, { cache: "no-store" })
      .then(function (response) {
        if (!response || !response.ok) return null;
        return response.json();
      })
      .catch(function () {
        return null;
      });
  }

  function init() {
    wireDialogs();
    var latestPromise = fetchJson(LATEST_URL);
    var historyPromise = fetchJson(HISTORY_URL);
    Promise.all([latestPromise, historyPromise]).then(function (results) {
      var latest = results[0];
      var history = results[1];
      historyData = history;
      if (isLatestReport(latest)) {
        latestData = latest;
        applyReport(latest);
      } else {
        latestData = null;
        applyNoReport();
      }
      var overlay = byId("history-overlay");
      if (overlay && !overlay.hidden) renderHistory();
      var versionOverlay = byId("version-history-overlay");
      if (versionOverlay && !versionOverlay.hidden) renderVersionHistory();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
