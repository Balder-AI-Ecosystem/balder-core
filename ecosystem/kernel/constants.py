"""Kernel routing constants — single source of truth.

All phrase sets and prefix tuples used across intent routing, control gating,
and context capsule resolution live here.  Import from this module; do NOT
redefine these constants in other files.

Canonical decisions made here:
- SHORT_CONTEXTUAL_REPLIES: the superset that covers both vi/en short tokens
  (includes "uhm"/"um" from context_capsule variant to avoid silent divergence)
- _looks_like_contextual_reply: token threshold is ≤ 3 for strict control-flow
  (the ≤6/any variant in context_capsule was intentionally more permissive for
  meaning resolution — see CONTEXTUAL_REPLY_PHRASES for those extra patterns)
- CONFIRMATION_ONLY_PREFIXES is the authoritative name (was duplicated as
  CONFIRMATION_PREFIXES in context_capsule.py)
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Confirmation & contextual reply sets
# ---------------------------------------------------------------------------

CONFIRMATION_ONLY_PREFIXES: tuple[str, ...] = (
    "ok",
    "oke",
    "okay",
    "lam di",
    "ban lam di",
    "ok ban lam di",
    "ban hanh dong di",
    "ok ban hanh dong di",
    "do it",
)

CONFIRMATION_FILLERS: frozenset[str] = frozenset({"a", "ha", "nha", "nhe", "roi", "thoi"})

SHORT_CONTEXTUAL_REPLIES: frozenset[str] = frozenset(
    {
        # affirmations
        "co",
        "duoc",
        "roi",
        "uh",
        "u",
        "uk",
        "ung",
        "uhm",
        "um",
        "yes",
        "ok",
        "oke",
        "okay",
        # negations
        "khong",
        "no",
        # continuations
        "tiep",
        "tiep di",
    }
)

SHORT_AFFIRMATIONS: frozenset[str] = frozenset(
    {"co", "duoc", "roi", "uh", "u", "uk", "ung", "uhm", "um", "yes", "ok", "oke", "okay"}
)

SHORT_NEGATIONS: frozenset[str] = frozenset({"khong", "no"})

SHORT_CONTINUATIONS: frozenset[str] = frozenset({"tiep", "tiep di"})

# Longer contextual phrases that imply continuation/approval (used in capsule)
CONTEXTUAL_REPLY_PHRASES: tuple[str, ...] = (
    "ok ban lam di",
    "ok ban hanh dong di",
    "ban hanh dong di",
    "ban lam di",
    "tiep phan do",
    "trien khai tiep",
    "lam tiep di",
    "dung roi",
    "duoc lam tiep di",
    "dung roi tiep",
    "tiep phan benchmark",
    "khoi nhe",
    "khoi nha",
)

# ---------------------------------------------------------------------------
# Intent-mode classification phrases
# ---------------------------------------------------------------------------

EVOLUTION_PHRASES: tuple[str, ...] = (
    "tu nang cap",
    "nang cap chinh minh",
    "tu hoc",
    "tien hoa",
    "tu toi uu",
    "self upgrade",
    "upgrade yourself",
    "evolve",
)

PLAN_PHRASES: tuple[str, ...] = ("plan", "architecture", "design", "refactor", "structure")

RESEARCH_PHRASES: tuple[str, ...] = ("research", "benchmark", "compare", "docs", "documentation", "lab")

EXECUTION_PHRASES: tuple[str, ...] = (
    "run",
    "execute",
    "delete",
    "remove",
    "write",
    "edit",
    "chay",
    "thuc thi",
    "sua",
    "chinh sua",
    "xoa",
    "viet",
    "cap nhat",
    "doi ten",
    "ghi de",
)

CAUSAL_PHRASES: tuple[str, ...] = ("why", "tai sao", "cause", "nguyen nhan", "ly do", "loi gi")

HIGH_COMPLEXITY_PHRASES: tuple[str, ...] = ("architecture", "system", "ecosystem", "kien truc", "he thong")

DIRECT_CHAT_PHRASES: tuple[str, ...] = (
    "hello",
    "hi",
    "hey",
    "alo",
    "xin chao",
    "chao",
    "ban la ai",
    "ban ten gi",
    "ban co the lam gi",
    "cam on",
    "thanks",
    "thank you",
    "ping",
    "test",
)

# Canned responses for DIRECT_CHAT_PHRASES — returned instantly without calling Ollama.
# Keys must match the normalized form (lowercase, no diacritics, stripped).
CANNED_RESPONSES: dict[str, str] = {
    "hello": "Xin chào! Tôi là JARVIS — trợ lý AI cục bộ của bạn. Tôi có thể giúp gì?",
    "hi": "Xin chào! Tôi là JARVIS — trợ lý AI cục bộ của bạn. Tôi có thể giúp gì?",
    "hey": "Xin chào! Tôi là JARVIS — trợ lý AI cục bộ của bạn. Tôi có thể giúp gì?",
    "alo": "Alo! JARVIS đang nghe. Bạn cần gì?",
    "xin chao": "Xin chào! Tôi là JARVIS — trợ lý AI cục bộ tự động. Tôi có thể giúp gì cho bạn?",
    "chao": "Chào bạn! JARVIS đây. Tôi có thể giúp gì?",
    "ban la ai": (
        "Tôi là JARVIS — trợ lý AI cục bộ tự động, chạy hoàn toàn offline trên máy của bạn. "
        "Tôi có thể trả lời câu hỏi, phân tích code, lập kế hoạch, và thực thi tác vụ."
    ),
    "ban ten gi": (
        "Tên tôi là JARVIS — trợ lý AI cục bộ tự động, chạy hoàn toàn offline trên máy của bạn."
    ),
    "ban co the lam gi": (
        "Tôi có thể: trả lời câu hỏi, phân tích code, lập kế hoạch kiến trúc, "
        "tra cứu kiến thức local, thực thi tác vụ workspace, và nhiều hơn nữa. "
        "Chỉ cần hỏi!"
    ),
    "cam on": "Không có gì! Có gì khác tôi có thể giúp không?",
    "thanks": "You're welcome! Anything else I can help with?",
    "thank you": "You're welcome! Anything else I can help with?",
    "ping": "Pong! JARVIS đang hoạt động bình thường.",
    "test": "JARVIS online. API hoạt động bình thường.",
}

LIVE_NEWS_TOPICS: tuple[str, ...] = ("ai", "tri tue nhan tao", "tin")

LIVE_NEWS_MARKERS: tuple[str, ...] = (
    "hom nay",
    "ngay hom nay",
    "tin moi",
    "moi nhat",
    "vua moi",
    "breaking",
    "latest",
)

# ---------------------------------------------------------------------------
# Control-gate patterns (experiment / critical action detection)
# ---------------------------------------------------------------------------

EXPERIMENT_EXECUTION_PATTERNS: tuple[str, ...] = (
    " run test ",
    " chay test ",
    " hay test ",
    " test giup ",
    " test trong lab ",
    " run benchmark ",
    " chay benchmark ",
    " hay chay benchmark ",
    " tai lai benchmark ",
    " benchmark lai ",
    " kiem thu ",
    " thu nghiem ",
    " thu trong lab ",
    " debug trong lab ",
    " reproduce trong lab ",
    " prove out ",
    " proveout ",
    " soak test ",
)

EXPERIMENT_ACTION_MARKERS: tuple[str, ...] = (
    " run ",
    " chay ",
    " test ",
    " benchmark ",
    " kiem thu ",
    " thu nghiem ",
    " thu ",
    " debug ",
    " reproduce ",
    " prove out ",
    " proveout ",
    " soak test ",
)

CRITICAL_ACTION_MARKERS: tuple[str, ...] = (
    " sua ",
    " chinh sua ",
    " xoa ",
    " delete ",
    " remove ",
    " write ",
    " viet ",
    " edit ",
    " cap nhat ",
    " doi ten ",
    " ghi de ",
)

# ---------------------------------------------------------------------------
# Forced routing prefixes
# ---------------------------------------------------------------------------

FORCED_MODE_PREFIXES: dict[str, str] = {
    "research:": "research",
    "lab:": "research",
    "evolve:": "research",
}

CONTEXT_DEPENDENT_CONFIRMATIONS: tuple[str, ...] = (
    "ok",
    "oke",
    "okay",
    "lam di",
    "do it",
    "tiep",
    "continue",
)
