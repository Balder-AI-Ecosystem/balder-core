# Office, Chat, Desktop Control Status

Updated: 2026-04-16

## Summary

| Area | Current status | Readiness | Notes |
| --- | --- | --- | --- |
| Office assistant | MVP core plus several phase-2 flows | Good | Email, calendar, Drive/report summary, reminders, meeting notes, document draft composer, audit/evidence, regression pack are in place. |
| Chat orchestration | Stable for office/chat/desktop routing | Good | Office short-circuit runs before general chat; navigation and desktop control are integrated after office handling. |
| Desktop control | Safety-first MVP | Good, still bounded | Supports GUI/browser actions with confirmation, refocus/reacquire, evidence, and safety blocks. Not a full human-equivalent browser operator yet. |

## Office Assistant

### Implemented Capabilities

| Capability | Workflow / action | Risk | Confirmation | Status |
| --- | --- | --- | --- | --- |
| Status / health | `office_assistant.status` | read-only | No | Ready |
| Email triage / inbox summary | `office_assistant.email_triage` | read-only | No | Ready |
| Email stats today | `office_assistant.email_stats_today` | read-only | No | Ready |
| Draft email reply | `office_assistant.draft_reply` | read-only | No | Ready |
| Send email preview / confirm | `office_assistant.send_email` | external write | Yes | Ready |
| Send test email | `office_assistant.send_test_email` | external write | Yes | Ready |
| Drive/report summary | `office_assistant.drive_summary` | read-only | No | Ready |
| Calendar agenda | `office_assistant.calendar_agenda` | read-only | No | Ready |
| Create calendar event | `office_assistant.create_calendar_event` | external write | Yes | Ready |
| Create reminder/deadline | `office_assistant.create_reminder` | local write | Yes | Ready |
| Meeting prep | `office_assistant.meeting_prep` | read-only | No | Ready |
| Meeting notes summary | `office_assistant.meeting_notes_summary` | read-only | No | Ready |
| Document/proposal/announcement draft composer | `office_assistant.compose_document` | read-only | No | Ready |
| Daily brief | `office_assistant.daily_brief` | read-only | No | Ready |

### Chat Phrases Currently Routed To Office

| User intent | Examples / hints | Output |
| --- | --- | --- |
| Check inbox / classify email | `kiem tra email`, `tom tat inbox`, `phan loai email` | Email triage with categories and attention items |
| Email stats today | `thong ke email`, `bao nhieu email`, `email hom nay` | Count, unread, important, attachment, top sender summary |
| Draft reply | `soan tra loi mail msg-1`, `draft reply` | Draft reply plus pending send action |
| Send email | `gui mail den ... tieu de ... noi dung ...` | Preview first, then confirm/cancel |
| Calendar agenda | `lich hom nay`, `xem lich ngay mai` | Upcoming events |
| Create calendar event | `tao lich`, `dat lich`, `schedule meeting` | Preview first, then confirm/cancel |
| Reminder/deadline | `nhac toi`, `reminder`, `deadline`, `han chot` | Preview first, then confirm/cancel |
| Meeting prep | `chuan bi hop`, `meeting prep` | Meeting context and checklist |
| Meeting notes | `tom tat bien ban hop`, `meeting minutes` | Summary, decisions, actions, risks |
| Document compose | `soan van ban`, `soan thong bao`, `soan proposal`, `viet tai lieu` | Structured draft artifact |
| Drive/report summary | `tom tat bao cao`, `tai lieu`, `drive`, `document`, `file` | Related files, categories, highlights |
| Follow-up detail | `chi tiet`, `xem ky`, `more detail` | Detail from previous office result |
| Follow-up reply | `soan tra loi nguoi do`, `reply that` | Draft reply based on previous email result |

### Observability / Regression

| Coverage | Status |
| --- | --- |
| Action audit trail | Present for office workflows |
| Context/evidence propagation | Present through artifacts and `context_pack` |
| Send confirmation audit | Present |
| Calendar event confirmation audit | Present |
| Reminder confirmation audit | Present |
| Meeting notes artifact | Present |
| Document draft artifact | Present |
| Office regression pack | 14 cases |

Current office regression cases:

| Case | Workflow |
| --- | --- |
| `draft_reply` | `draft_reply` |
| `send_preview` | `send_email` |
| `confirm_send` | `send_email` |
| `email_stats_today` | `email_stats_today` |
| `drive_report_summary` | `drive_summary` |
| `calendar_agenda` | `calendar_agenda` |
| `create_calendar_event_preview` | `create_calendar_event` |
| `create_calendar_event_confirm` | `create_calendar_event` |
| `create_reminder_preview` | `create_reminder` |
| `create_reminder_confirm` | `create_reminder` |
| `meeting_notes_summary` | `meeting_notes_summary` |
| `compose_document` | `compose_document` |
| `meeting_prep` | `meeting_prep` |
| `context_evidence_propagation` | `send_email` |

### Office Gaps / Next Improvements

| Priority | Gap | Recommended next step |
| --- | --- | --- |
| P1 | Rewrite/proofread/tone workflow for existing text/document | Add `office_assistant.rewrite_document` with read-only draft artifact and tests. |
| P1 | Privacy/data classification for office text | Add deterministic sensitive-data classifier before RAG/deeper memory. |
| P2 | Real Google Docs creation/export | Add write flow only after confirmation and privacy gate. |
| P2 | Spreadsheet/Excel analysis | Add local CSV/table summarizer before Google Sheets connector write actions. |
| P2 | Office memory/RAG foundation | Store reusable user/company preferences after privacy boundaries are defined. |
| P3 | Slack/Trello/Asana project management | Defer until channel-gateway hardening is done. |
| P3 | Web sourcing/SWOT research inside office flow | Defer or keep separate from office until source attribution policy is stricter. |

## Chat Module / Orchestration

### Implemented Behaviors

| Behavior | Status | Notes |
| --- | --- | --- |
| Office short-circuit routing | Ready | Office requests are handled before generic chat. |
| Pending action confirmation | Ready | Handles send email, calendar event, reminder, and desktop confirmation flows. |
| Pending action cancel | Ready | Supports cancel for office and desktop pending actions. |
| Follow-up on previous office result | Ready | Supports detail requests and draft-reply-from-previous-email. |
| General chat fallback | Ready | Non-office/non-desktop messages continue through normal chat pipeline. |
| Self-model / codebase query routing | Ready | Self-query path exists in orchestrator. |
| Navigation memory route | Ready | Navigation memory is tried before desktop execution. |
| Desktop action routing | Ready | Desktop plan is created after office/navigation handling. |
| Grounding contract metadata | Ready | Office/chat finalization stores grounding and confidence metadata. |

### Chat Safety / Routing Notes

| Area | Current behavior |
| --- | --- |
| Confirmation-only messages | Used to confirm pending office/desktop actions, not arbitrary execution. |
| Benchmark messages | Office turn handler ignores `BENCHMARK_MODE:` messages. |
| Email stats vs triage | Requests with classification terms route to triage instead of stats. |
| Desktop pending action identity | Desktop pending confirmation is scoped through pending action metadata and confirmation token. |
| Memory persistence | User and assistant turns are saved with action metadata. |

### Chat Gaps / Next Improvements

| Priority | Gap | Recommended next step |
| --- | --- | --- |
| P1 | Intent conflict tests for similar office phrases | Add more regression cases for ambiguous `email stats` vs `triage`, `document` vs `drive summary`, `meeting prep` vs `meeting notes`. |
| P1 | Unified channel delivery schema | Normalize Telegram/Zalo/chat delivery metadata for all outgoing responses. |
| P2 | More natural Vietnamese parser coverage | Add accent/encoding variants for office compose, reminder, calendar creation. |
| P2 | Better multi-turn office context | Let document composer use previous meeting notes/report summary as evidence by default. |
| P3 | Dashboard/live monitoring | Explicitly deferred. |

## Desktop Control

### Implemented Capabilities

| Capability | Adapter / action | Status | Notes |
| --- | --- | --- | --- |
| Open local path preview | `gui.open_path` | Ready | Preview validates path before opening. |
| Launch process | `gui.launch_process` | Ready | Policy controlled. |
| List windows | `gui.list_windows` | Ready | Used to locate foreground/browser windows. |
| Activate/focus window | `gui.activate_window` | Ready | Verifies target match. |
| Send keys/type text | `gui.send_keys`, `browser_session.type_text` | Ready | Includes refocus recovery. |
| Click by coordinate | `gui.click_point` | Ready | Requires target match when requested; has refocus recovery. |
| Capture screen | `gui.capture_screen` | Ready | Used for evidence and visual inspection. |
| OCR image/screenshot | `gui.ocr_image` | Ready | Uses Windows OCR where available. |
| Observe browser page | `browser_session.observe_page` | Ready | Uses extension/CDP when available; falls back to GUI screenshot/OCR. |
| Click visible browser text | `browser_session.click_text` | Ready | Uses extension/CDP/vision fallback and target reacquire. |
| Fill visible browser field | `browser_session.fill_field` | Ready | Uses semantic label, value, and target reacquire. |
| Open URL/fetch | `web_browser.open_url`, `web_browser.fetch` | Ready | Used by browser adapter and desktop route. |

### Desktop Safety / Control

| Safety mechanism | Status | Notes |
| --- | --- | --- |
| Policy approval gate | Present | Tool actions require approval/confirmation depending on risk. |
| Dry-run preview | Present | Supported by tool request flow. |
| Pending desktop confirmation | Present | Stored as `desktop_tool_confirmation`. |
| Confirmation token | Present | Used when executing confirmed pending tool action. |
| Refocus recovery | Present | Covered for typing and coordinate click. |
| Target reacquire | Present | Covered for text click and field fill. |
| Ambiguous target block | Present | Blocks instead of guessing. |
| Target not visible block | Present | Retries once then blocks. |
| Detached desktop session block | Present | Detects no visible window/session attachment. |
| Evidence capture | Present | Screenshot, OCR, active window, and action evidence are attached. |
| Audit trail | Present | Tool actions write audit records. |

### Desktop Regression Pack

Current desktop control regression cases:

| Case | Workflow | Expected behavior |
| --- | --- | --- |
| `open_path_preview` | `gui.open_path` | Returns preview for existing path |
| `focus_window` | `gui.activate_window` | Activates and verifies target window |
| `type_refocus` | `gui.send_keys` | Recovers after wrong active window |
| `click_refocus` | `gui.click_point` | Refocuses then clicks |
| `click_text_reacquire` | `browser_session.click_text` | Reacquires visible text target |
| `fill_field_reacquire` | `browser_session.fill_field` | Reacquires input field then types |
| `ambiguous_target_block` | `browser_session.click_text` | Blocks ambiguous target |
| `target_not_visible_block` | `browser_session.click_text` | Blocks when target cannot be seen |
| `desktop_session_detached_block` | `browser_session.observe_page` | Blocks when desktop session is detached |

### Desktop Limitations

| Limitation | Impact |
| --- | --- |
| Not full human-equivalent browsing | It can operate bounded GUI/browser flows, but not reliably complete arbitrary complex websites without more planning, state tracking, and recovery. |
| Visual grounding depends on available bridge/OCR/vision | If extension/CDP/OCR is unavailable, actions may block safely. |
| Complex multi-step web workflows are not yet first-class plans | Current support is strongest for single-step observe/click/fill/type/open flows. |
| No dashboard required yet | Ops visibility exists through audit/eval reports, not a live UI. |

### Desktop Gaps / Next Improvements

| Priority | Gap | Recommended next step |
| --- | --- | --- |
| P1 | Multi-step browser workflow plan/eval | Add regression for login-like form fill, search result click, and post-action verification. |
| P1 | Stronger identity mismatch surfacing | Keep `identity_mismatch` visible in audit/ops regression summaries. |
| P2 | DOM/extension bridge hardening | Prefer deterministic DOM actions when available, fallback to vision/OCR. |
| P2 | More real-world web fixtures | Add static HTML fixtures for forms, modals, duplicate buttons, and dynamic content. |
| P3 | Live dashboard | Deferred. |

## Recommended Next Order

1. Add `rewrite/proofread/tone` office workflow because it directly follows document composer and stays read-only.
2. Add office privacy/data classification because it should gate future document export, RAG, and memory.
3. Expand chat regression for ambiguous office phrases to protect routing quality.
4. Add desktop multi-step browser workflow regression before claiming higher web-human interaction percentage.
5. Only after those, consider Google Docs write/export or office RAG foundation.

## Recently Verified In This Session

| Test set | Result |
| --- | --- |
| Office module + office turns + office flow regression | `33 passed` |
| Product readiness + runtime API + office chat bridge + office flow regression | `115 passed, 2 warnings, 10 subtests passed` |

