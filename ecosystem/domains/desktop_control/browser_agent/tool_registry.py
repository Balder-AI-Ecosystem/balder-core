from __future__ import annotations

from typing import Any

from .schemas.session_schema import BrowserToolDescriptor

BROWSER_AGENT_ACTIONS: tuple[str, ...] = (
    "search",
    "navigate",
    "go_back",
    "wait",
    "click",
    "input",
    "upload_file",
    "scroll",
    "find_text",
    "send_keys",
    "evaluate_js",
    "switch_tab",
    "close_tab",
    "extract",
    "screenshot",
    "dropdown_options",
    "select_dropdown",
    "done",
)

READ_ONLY_BROWSER_ACTIONS = {
    "search",
    "go_back",
    "wait",
    "scroll",
    "find_text",
    "extract",
    "screenshot",
    "dropdown_options",
    "switch_tab",
    "done",
}

LOCAL_WRITE_BROWSER_ACTIONS = {"input", "send_keys", "select_dropdown"}

EXTERNAL_SIDE_EFFECT_BROWSER_ACTIONS = {"navigate", "click", "close_tab", "upload_file", "evaluate_js"}

SENSITIVE_BROWSER_ACTIONS = {"input", "upload_file", "send_keys"}


def browser_action_risk_class(action: str) -> str:
    normalized = str(action or "").strip()
    if normalized in READ_ONLY_BROWSER_ACTIONS:
        return "read_only"
    if normalized in LOCAL_WRITE_BROWSER_ACTIONS:
        return "local_write"
    return "external_side_effect"


def browser_action_descriptor(action: str) -> BrowserToolDescriptor:
    normalized = str(action or "").strip()
    if normalized not in BROWSER_AGENT_ACTIONS:
        raise ValueError(f"unsupported browser agent action: {action}")
    return BrowserToolDescriptor(
        name=f"browser_agent.{normalized}",
        description=_description_for_action(normalized),
        action_schema=_schema_for_action(normalized),
        allowed_domains=[],
        risk_class=browser_action_risk_class(normalized),
        has_sensitive_data=normalized in SENSITIVE_BROWSER_ACTIONS,
    )


def browser_tool_descriptors() -> list[BrowserToolDescriptor]:
    return [browser_action_descriptor(action) for action in BROWSER_AGENT_ACTIONS]


def browser_tool_registry_snapshot() -> dict[str, Any]:
    descriptors = browser_tool_descriptors()
    return {
        "tool_count": len(descriptors),
        "actions": list(BROWSER_AGENT_ACTIONS),
        "items": [descriptor.model_dump() for descriptor in descriptors],
    }


def _schema_for_action(action: str) -> dict[str, Any]:
    base: dict[str, Any] = {
        "action": action,
        "goal": "string",
        "allowed_domains": "list[string]",
    }
    if action in {"navigate", "search"}:
        base["url_or_query"] = "string"
    if action in {"click", "find_text"}:
        base["target"] = "string"
        base["semantic_target"] = "object"
    if action in {"input", "send_keys"}:
        base["target"] = "string"
        base["text"] = "string"
        base["sensitive"] = "boolean"
    if action == "upload_file":
        base["target"] = "string"
        base["path"] = "string"
        base["allowed_roots"] = "list[string]"
        base["allowed_extensions"] = "list[string]"
        base["max_bytes"] = "integer"
        base["confirmed"] = "boolean"
    if action in {"scroll", "wait"}:
        base["amount_or_seconds"] = "integer"
    if action == "evaluate_js":
        base["expression"] = "string"
    if action in {"switch_tab", "close_tab"}:
        base["tab_index"] = "integer"
    if action == "select_dropdown":
        base["target"] = "string"
        base["value"] = "string"
    if action == "done":
        base["success"] = "boolean"
        base["final_result"] = "string"
    return base


def _description_for_action(action: str) -> str:
    descriptions = {
        "search": "Search the web or current site for a query.",
        "navigate": "Open or navigate to a URL under domain policy.",
        "go_back": "Navigate the current page back.",
        "wait": "Wait for page load, network, or a fixed duration.",
        "click": "Click a structured or visible browser target.",
        "input": "Input text into a browser field.",
        "upload_file": "Upload a local file through a browser file control.",
        "scroll": "Scroll the current page.",
        "find_text": "Find text or a semantic target on the current page.",
        "send_keys": "Send keyboard input to the browser.",
        "evaluate_js": "Evaluate JavaScript through the browser execution context.",
        "switch_tab": "Switch active tab by index or matching URL/title.",
        "close_tab": "Close a browser tab.",
        "extract": "Extract structured content from the current page.",
        "screenshot": "Capture a browser screenshot.",
        "dropdown_options": "Read dropdown options for a target control.",
        "select_dropdown": "Select an option in a dropdown control.",
        "done": "Finalize the browser task with success/failure state.",
    }
    return descriptions.get(action, action)
