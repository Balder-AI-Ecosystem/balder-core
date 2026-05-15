"""Phrase/marker sets for intent escalation and desktop confirmation replies.

Kept separate from ``orchestrator`` to keep the main module smaller (G2)."""

SELF_UNDERSTANDING_PHRASES = (
    "ban la ai",
    "ban co gi",
    "ban lam duoc gi",
    "ban dang co gi",
    "ban hieu ban than",
    "ban co nhin thay ban than",
    "moi truong ban dang song",
    "he thong ban dang song",
    "kien truc cua ban",
    "ban than ban",
    "javis",
    "jarvis",
)
STRATEGIC_REASONING_MARKERS = (
    "uu tien",
    "nang cap",
    "kien truc",
    "architecture",
    "tradeoff",
    "refactor",
    "so sanh",
    "phuong an",
    "toi uu",
    "roadmap",
)
CAUSAL_DIAGNOSIS_MARKERS = (
    "tai sao",
    "nguyen nhan",
    "root cause",
    "loi logic",
    "hieu sai",
    "sai y dinh",
    "vi sao",
)
SELF_AUDIT_MARKERS = (
    "ban can nang cap gi",
    "ban lam duoc gi",
    "ban dang song",
    "tu danh gia",
    "self audit",
    "self-audit",
    "self awareness",
)
CORE_RUNTIME_MARKERS = (
    "orchestrator",
    "core runtime",
    "runtime",
    "config",
    "safety policy",
    "memory architecture",
    "control gate",
)
DESKTOP_CANCEL_REPLIES = {"khong", "no", "cancel", "huy", "thoi", "stop"}
DESKTOP_CONFIRM_REPLIES = {
    "ok",
    "oke",
    "okay",
    "xac nhan",
    "xac nhan submit",
    "xac nhan tao tai khoan",
    "ok xac nhan",
    "ok submit",
    "submit di",
}
