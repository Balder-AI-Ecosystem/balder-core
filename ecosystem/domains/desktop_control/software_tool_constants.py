"""Action/status tags shared by ``software_tools`` routing (split from the main module, G5)."""

TOOL_STATUSES = {"preview", "awaiting_confirmation", "completed", "blocked", "failed"}
GUI_ACTIONS = {
    "open_path",
    "launch_process",
    "list_windows",
    "capture_screen",
    "send_keys",
    "activate_window",
    "click_point",
    "ocr_image",
    "terminate_process",
}
BROWSER_ACTIONS = {"fetch", "open_url"}
BROWSER_SESSION_ACTIONS = {"observe_page", "type_text", "click_text", "fill_field", "fill_form", "follow_link"}
SEARCH_ACTIONS = {"search_news", "search_web", "search_source"}
CRAWLER_ACTIONS = {"crawl_url", "crawl_for_news", "extract_content"}
GOOGLE_DRIVE_ACTIONS = {"list_files", "get_file", "create_text_file"}
GMAIL_ACTIONS = {"list_labels", "list_messages", "get_message"}
WINDOWED_BROWSER_EXECUTABLES = {"msedge", "chrome", "firefox", "brave", "browser", "opera", "coccoc"}
DESKTOP_SAFETY_EVENTS = {
    "desktop_confirmation_expired",
    "desktop_session_detached",
    "foreground_window_mismatch",
    "ambiguous_target",
    "target_not_visible",
    "registration_safety_block",
    "registration_terms_policy_required",
}
FORM_TEXT_FIELD_TYPES = {"text", "email", "password", "tel", "phone", "number", "search", "url", "date"}
FORM_SELECT_FIELD_TYPES = {"select", "dropdown"}
FORM_CHECKBOX_FIELD_TYPES = {"checkbox", "terms_checkbox", "marketing_checkbox"}
FORM_BLOCKED_FIELD_TYPES = {"captcha", "otp", "payment", "payment_card", "card", "credit_card"}
