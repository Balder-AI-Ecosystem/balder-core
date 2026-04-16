# JARVIS Browser Bridge

Load this folder as an unpacked extension in Cốc Cốc or any Chromium browser.

## Install

1. Open `coccoc://extensions/` in Cốc Cốc.
2. Enable developer mode.
3. Choose `Load unpacked`.
4. Select this folder:
   `D:\Autobot\Local Autonomous AI Ecosystem\browser_extension\coccoc_jarvis_bridge`

## Runtime

The extension talks to the local runtime API at:

- `http://127.0.0.1:8002/browser-extension/status`
- `http://127.0.0.1:8002/browser-extension/session`
- `http://127.0.0.1:8002/browser-extension/commands/next`
- `http://127.0.0.1:8002/browser-extension/commands/{id}/complete`

## Notes

- Keep the runtime API running on port `8002`.
- The extension only injects on `http` and `https` pages.
- Current V1 scope:
  - heartbeat page snapshot
  - observe visible text and actionable elements
  - click text
  - fill field
  - accept navigate commands
