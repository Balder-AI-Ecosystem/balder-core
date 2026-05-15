"""Stable codes for routing outcomes and ambiguous router states (JAVIS_ROUTING_ARCHITECTURE §7.3, §7.5)."""

from __future__ import annotations

# §7.5 — outcome / error taxonomy (string constants for trace + APIs)
ROUTING_OUTCOME_OK = "ok"
ROUTING_OUTCOME_NO_MATCH = "no_match"
ROUTING_OUTCOME_WEAK_MATCH = "weak_match"
ROUTING_OUTCOME_CONFLICT_MATCH = "conflict_match"
ROUTING_OUTCOME_MATCHED_BUT_UNEXECUTABLE = "matched_but_unexecutable"
ROUTING_OUTCOME_TOOL_FAILED = "tool_failed"
ROUTING_OUTCOME_PARSE_FAILED = "parse_failed"
ROUTING_OUTCOME_STATE_BLOCKED = "state_blocked"

# §7.3 — structured ambiguous / defer states
AMBIGUOUS_CLEAR = "clear"
AMBIGUOUS_NEEDS_TARGET = "needs_target"
AMBIGUOUS_NEEDS_CONFIRMATION = "needs_confirmation"
AMBIGUOUS_AMBIGUOUS_ACTION = "ambiguous_action"
AMBIGUOUS_NEEDS_CONTEXT_LOOKUP = "needs_context_lookup"

# §7.9 — coarse action vs talk
ACTION_MODE_PERFORM = "perform_action"
ACTION_MODE_TALK = "talk_about_domain"
ACTION_MODE_UNKNOWN = "unknown"

# §7.14
AUTO_ACTION_MIN_ENTRY_CONFIDENCE = 0.45
