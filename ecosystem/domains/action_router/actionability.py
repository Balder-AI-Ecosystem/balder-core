import re
from dataclasses import dataclass

@dataclass
class ActionabilityResult:
    mode: str
    confidence: float
    reason: str

def evaluate_actionability(message: str) -> ActionabilityResult:
    normalized = " ".join(str(message or "").strip().lower().split())
    
    # 1. Negation: không, đừng, chưa, khỏi
    if any(neg in normalized for neg in [" đừng ", " không ", " chưa ", " khỏi "]) or normalized.startswith("đừng ") or normalized.startswith("không ") or normalized.startswith("chưa ") or normalized.startswith("khỏi "):
        return ActionabilityResult("no_action", 0.9, "negation_detected")
        
    # 2. Knowledge questions
    if any(q in normalized for q in ["là gì", "tại sao", "như thế nào", "so sánh", "có an toàn không", "như nào", "ra sao"]):
        return ActionabilityResult("chat", 0.95, "knowledge_question")
        
    # 3. Imperative verbs / Actionable objects
    action_verbs = ["mở", "gửi", "đọc", "tạo", "xóa", "tìm", "kiểm tra", "check", "tom tat", "tổng hợp", "execute:"]
    action_objects = ["email", "file", "chrome", "lịch", "mail", "thư", "browser", "web", "facebook", "fb", "page", "group", "drive", "tài liệu"]
    
    has_verb = any(v in normalized for v in action_verbs)
    has_obj = any(o in normalized for o in action_objects)
    
    if has_verb and has_obj:
        return ActionabilityResult("action", 0.9, "imperative_verb_and_object")
    if has_verb or has_obj:
        return ActionabilityResult("action", 0.6, "imperative_verb_or_object")
        
    return ActionabilityResult("chat", 0.5, "default_chat")
