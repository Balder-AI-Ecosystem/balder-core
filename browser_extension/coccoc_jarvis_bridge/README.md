# JARVIS Browser Bridge

Load this folder as an unpacked extension in Cốc Cốc or any Chromium browser.

## Install

1. Open `coccoc://extensions/` in Cốc Cốc.
2. Enable developer mode.
3. Choose `Load unpacked`.
4. Select this folder:
   `D:\Autobot\Local Autonomous AI Ecosystem\browser_extension\coccoc_jarvis_bridge`
5. Open the extension details page and choose `Extension options`.

## Runtime

By default the extension talks to the local runtime API at:

- `http://127.0.0.1:8002/browser-extension/status`
- `http://127.0.0.1:8002/browser-extension/session`
- `http://127.0.0.1:8002/browser-extension/commands/next`
- `http://127.0.0.1:8002/browser-extension/commands/{id}/complete`

The options page keeps the runtime base aligned to `http://127.0.0.1:8002/browser-extension`, which matches the current local loopback setup on this machine and the shipped extension permissions.

## Notes

- Keep the runtime API running on port `8002`.
- If the runtime sets `AUTOBOT_API_KEY`, open `Extension options` and store the same key there before using the bridge.
- The options page saves values into `chrome.storage.local` under `jarvisBrowserBridgeApiKey` and `jarvisBrowserBridgeRuntimeBase`.
- Advanced/manual alternative from the DevTools console:

```javascript
await chrome.storage.local.set({
   jarvisBrowserBridgeRuntimeBase: "http://127.0.0.1:8002/browser-extension",
   jarvisBrowserBridgeApiKey: "<same value as AUTOBOT_API_KEY>",
});
```

- To clear the key later from code:

```javascript
await chrome.storage.local.remove("jarvisBrowserBridgeApiKey");
```

- The extension only injects on `http` and `https` pages.
- Current V1 scope:
  - heartbeat page snapshot
  - observe visible text and actionable elements
  - click text
  - fill field
  - accept navigate commands
