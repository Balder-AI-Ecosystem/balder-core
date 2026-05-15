const API_KEY_STORAGE_KEY = "jarvisBrowserBridgeApiKey";
const RUNTIME_BASE_STORAGE_KEY = "jarvisBrowserBridgeRuntimeBase";
const DEFAULT_RUNTIME_BASE = "http://127.0.0.1:8002/browser-extension";

function normalizeRuntimeBase(value) {
  const candidate = String(value || "").trim() || DEFAULT_RUNTIME_BASE;
  let parsed;
  try {
    parsed = new URL(candidate);
  } catch {
    throw new Error("Runtime base must be a valid URL.");
  }
  if (parsed.protocol !== "http:") {
    throw new Error("Runtime base must use http.");
  }
  const hostname = String(parsed.hostname || "").toLowerCase();
  if (hostname !== "127.0.0.1") {
    throw new Error("Runtime base must use 127.0.0.1 on this machine.");
  }
  if (String(parsed.port || "8002") !== "8002") {
    throw new Error("Runtime base must use port 8002 with the current extension permissions.");
  }
  const path = parsed.pathname.replace(/\/+$/, "") || "/browser-extension";
  if (path !== "/browser-extension") {
    throw new Error("Runtime base must end with /browser-extension.");
  }
  parsed.pathname = "/browser-extension";
  parsed.search = "";
  parsed.hash = "";
  return parsed.toString().replace(/\/$/, "");
}

function setStatus(message, isError = false) {
  const status = document.getElementById("status");
  status.textContent = message;
  status.classList.toggle("error", isError);
}

async function loadSettings() {
  const stored = await chrome.storage.local.get([API_KEY_STORAGE_KEY, RUNTIME_BASE_STORAGE_KEY]);
  const apiKeyInput = document.getElementById("api-key");
  const runtimeBaseInput = document.getElementById("runtime-base");
  apiKeyInput.value = String(stored[API_KEY_STORAGE_KEY] || "");
  runtimeBaseInput.value = normalizeRuntimeBase(stored[RUNTIME_BASE_STORAGE_KEY]);
}

async function saveSettings() {
  const apiKeyInput = document.getElementById("api-key");
  const runtimeBaseInput = document.getElementById("runtime-base");
  const apiKey = String(apiKeyInput.value || "").trim();
  const runtimeBase = normalizeRuntimeBase(runtimeBaseInput.value);
  runtimeBaseInput.value = runtimeBase;
  await chrome.storage.local.set({
    [API_KEY_STORAGE_KEY]: apiKey,
    [RUNTIME_BASE_STORAGE_KEY]: runtimeBase,
  });
  setStatus(apiKey ? "Saved runtime base and API key." : "Saved runtime base. Bridge auth is disabled until you add a key.");
}

async function clearApiKey() {
  const input = document.getElementById("api-key");
  input.value = "";
  await chrome.storage.local.remove(API_KEY_STORAGE_KEY);
  setStatus("Cleared runtime API key.");
}

async function resetRuntimeBase() {
  const runtimeBaseInput = document.getElementById("runtime-base");
  runtimeBaseInput.value = DEFAULT_RUNTIME_BASE;
  await chrome.storage.local.set({ [RUNTIME_BASE_STORAGE_KEY]: DEFAULT_RUNTIME_BASE });
  setStatus("Reset runtime base to the default local endpoint.");
}

async function initialize() {
  const saveButton = document.getElementById("save");
  const clearButton = document.getElementById("clear");
  const resetBaseButton = document.getElementById("reset-base");

  saveButton.addEventListener("click", () => {
    saveSettings().catch((error) => {
      setStatus(`Could not save settings: ${error && error.message ? error.message : error}`, true);
    });
  });

  clearButton.addEventListener("click", () => {
    clearApiKey().catch((error) => {
      setStatus(`Could not clear key: ${error && error.message ? error.message : error}`, true);
    });
  });

  resetBaseButton.addEventListener("click", () => {
    resetRuntimeBase().catch((error) => {
      setStatus(`Could not reset runtime base: ${error && error.message ? error.message : error}`, true);
    });
  });

  await loadSettings();
  setStatus("Ready.");
}

document.addEventListener("DOMContentLoaded", () => {
  initialize().catch((error) => {
    setStatus(`Could not initialize settings: ${error && error.message ? error.message : error}`, true);
  });
});