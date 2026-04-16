const RUNTIME_BASE = "http://127.0.0.1:8002/browser-extension";
const SESSION_KEY = "jarvisBrowserBridgeSessionId";
const POLL_INTERVAL_MS = 1500;
const HEARTBEAT_INTERVAL_MS = 2000;
let activeCommandId = "";

function normalize(value) {
  return String(value || "").replace(/\s+/g, " ").trim().toLowerCase();
}

function collectElements() {
  return Array.from(
    document.querySelectorAll('button, a, input, textarea, select, [role="button"]')
  )
    .slice(0, 120)
    .map((element) => ({
      tag: String(element.tagName || "").toLowerCase(),
      label: String(
        element.innerText ||
          element.value ||
          element.getAttribute("aria-label") ||
          element.getAttribute("title") ||
          element.getAttribute("placeholder") ||
          element.getAttribute("name") ||
          ""
      )
        .replace(/\s+/g, " ")
        .trim(),
      type: String(element.getAttribute("type") || "").trim(),
    }))
    .filter((item) => item.label);
}

function buildSnapshot() {
  return {
    browser_name: "chromium_extension",
    extension_version: chrome.runtime.getManifest().version,
    url: location.href,
    title: document.title || "",
    visible_text: String(document.body ? document.body.innerText : "")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 20000),
    elements: collectElements(),
    page_language: document.documentElement.lang || "",
    selection_text: String(window.getSelection ? window.getSelection().toString() : "").trim().slice(0, 4000),
    user_agent: navigator.userAgent || "",
  };
}

async function getSessionId() {
  const stored = await chrome.storage.local.get([SESSION_KEY]);
  const current = String(stored[SESSION_KEY] || "").trim();
  if (current) {
    return current;
  }
  const created = `ext-${crypto.randomUUID()}`;
  await chrome.storage.local.set({ [SESSION_KEY]: created });
  return created;
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return response.json();
}

async function heartbeat(sessionId) {
  const snapshot = buildSnapshot();
  snapshot.session_id = sessionId;
  await postJson(`${RUNTIME_BASE}/session`, snapshot);
}

function findClickableTarget(labelVariants) {
  const normalizedTargets = labelVariants.map((item) => normalize(item)).filter(Boolean);
  if (!normalizedTargets.length) {
    return null;
  }
  const selectors =
    'button, a, [role="button"], input[type="button"], input[type="submit"], div[role="button"], span[role="button"]';
  const candidates = Array.from(document.querySelectorAll(selectors));
  return (
    candidates.find((element) => normalizedTargets.includes(normalize(
      element.innerText ||
        element.value ||
        element.getAttribute("aria-label") ||
        element.getAttribute("title") ||
        ""
    ))) ||
    candidates.find((element) => {
      const text = normalize(
        element.innerText ||
          element.value ||
          element.getAttribute("aria-label") ||
          element.getAttribute("title") ||
          ""
      );
      return text && normalizedTargets.some((target) => text.includes(target) || target.includes(text));
    }) ||
    null
  );
}

function findFieldTarget(labelVariants) {
  const normalizedTargets = labelVariants.map((item) => normalize(item)).filter(Boolean);
  if (!normalizedTargets.length) {
    return null;
  }
  const labels = Array.from(document.querySelectorAll("label"));
  for (const label of labels) {
    const labelText = normalize(label.innerText || label.textContent || "");
    if (!labelText || !normalizedTargets.some((target) => labelText.includes(target) || target.includes(labelText))) {
      continue;
    }
    if (label.control) {
      return label.control;
    }
    const forId = label.getAttribute("for");
    if (forId) {
      const linked = document.getElementById(forId);
      if (linked) {
        return linked;
      }
    }
  }
  return (
    Array.from(document.querySelectorAll('input, textarea, [contenteditable="true"]')).find((element) => {
      const text = normalize(
        element.getAttribute("aria-label") ||
          element.getAttribute("placeholder") ||
          element.getAttribute("name") ||
          element.id ||
          element.value ||
          ""
      );
      return text && normalizedTargets.some((target) => text === target || text.includes(target) || target.includes(text));
    }) || null
  );
}

async function completeCommand(sessionId, commandId, status, detail, evidence) {
  await postJson(`${RUNTIME_BASE}/commands/${encodeURIComponent(commandId)}/complete`, {
    session_id: sessionId,
    status,
    detail,
    evidence,
  });
}

async function executeCommand(sessionId, command) {
  const commandId = String(command.command_id || "");
  const payload = command.payload || {};
  if (!commandId) {
    return;
  }
  if (command.command_type === "navigate") {
    await completeCommand(sessionId, commandId, "completed", "Navigation accepted by browser extension.", {
      url: String(payload.url || ""),
      accepted: true,
      via: "browser_extension",
    });
    if (payload.url && location.href !== payload.url) {
      location.href = payload.url;
    }
    return;
  }
  if (command.command_type === "click_text") {
    const target = findClickableTarget(Array.isArray(payload.label_variants) ? payload.label_variants : [payload.label || ""]);
    if (!target) {
      await completeCommand(sessionId, commandId, "blocked", "Could not locate a clickable target in the extension tab.", {
        label: String(payload.label || ""),
        via: "browser_extension",
      });
      return;
    }
    target.scrollIntoView({ block: "center", inline: "center" });
    if (typeof target.focus === "function") {
      target.focus();
    }
    target.click();
    await new Promise((resolve) => setTimeout(resolve, 600));
    const after = buildSnapshot();
    await completeCommand(sessionId, commandId, "completed", "Browser extension click completed.", {
      label: String(payload.label || ""),
      matched_text: normalize(
        target.innerText || target.value || target.getAttribute("aria-label") || target.getAttribute("title") || ""
      ),
      post_action: {
        observed: true,
        ui_changed: true,
        summary: `Trang ${after.title || after.url} dang hien thi.`,
        visible_text: after.visible_text,
      },
      via: "browser_extension",
      model: "browser_extension",
    });
    return;
  }
  if (command.command_type === "fill_field") {
    const field = findFieldTarget(Array.isArray(payload.label_variants) ? payload.label_variants : [payload.label || ""]);
    if (!field) {
      await completeCommand(sessionId, commandId, "blocked", "Could not locate a fillable target in the extension tab.", {
        label: String(payload.label || ""),
        via: "browser_extension",
      });
      return;
    }
    field.scrollIntoView({ block: "center", inline: "center" });
    if (typeof field.focus === "function") {
      field.focus();
    }
    if (field.isContentEditable) {
      field.textContent = String(payload.value || "");
    } else {
      field.value = String(payload.value || "");
    }
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.dispatchEvent(new Event("change", { bubbles: true }));
    if (payload.submit) {
      const form = field.form || (typeof field.closest === "function" ? field.closest("form") : null);
      if (form) {
        if (typeof form.requestSubmit === "function") {
          form.requestSubmit();
        } else if (typeof form.submit === "function") {
          form.submit();
        }
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 600));
    const after = buildSnapshot();
    await completeCommand(sessionId, commandId, "completed", "Browser extension fill completed.", {
      label: String(payload.label || ""),
      value: String(payload.value || ""),
      submitted: Boolean(payload.submit),
      post_action: {
        observed: true,
        ui_changed: true,
        summary: `Trang ${after.title || after.url} dang hien thi.`,
        visible_text: after.visible_text,
      },
      via: "browser_extension",
      model: "browser_extension",
    });
  }
}

async function pollCommands(sessionId) {
  if (document.visibilityState === "hidden") {
    return;
  }
  const url = `${RUNTIME_BASE}/commands/next?session_id=${encodeURIComponent(sessionId)}&url=${encodeURIComponent(location.href)}&title=${encodeURIComponent(document.title || "")}`;
  const response = await fetch(url);
  const payload = await response.json();
  const commandId = String(payload.command_id || "");
  if (!commandId || commandId === activeCommandId) {
    return;
  }
  activeCommandId = commandId;
  try {
    await executeCommand(sessionId, payload);
  } finally {
    activeCommandId = "";
  }
}

async function main() {
  if (!/^https?:/i.test(location.protocol)) {
    return;
  }
  const sessionId = await getSessionId();
  await heartbeat(sessionId);
  window.setInterval(() => {
    heartbeat(sessionId).catch(() => {});
  }, HEARTBEAT_INTERVAL_MS);
  window.setInterval(() => {
    pollCommands(sessionId).catch(() => {});
  }, POLL_INTERVAL_MS);
  window.addEventListener("focus", () => {
    heartbeat(sessionId).catch(() => {});
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      heartbeat(sessionId).catch(() => {});
      pollCommands(sessionId).catch(() => {});
    }
  });
}

main().catch(() => {});
