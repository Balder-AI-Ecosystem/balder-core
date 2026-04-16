from dataclasses import dataclass, field
import re
from typing import List, Dict, Any, Optional

@dataclass
class Hypothesis:
    goal: str
    concept: str
    variables: List[str]
    expected_outcome: str
    confidence: float

@dataclass
class Evaluation:
    score: float
    verdict: str  # improved, constant, failed
    feedback: str
    confidence: float = 1.0
    metrics: Dict[str, Any] = field(default_factory=dict)

@dataclass
class Failure:
    reason: str
    suggestion: str
    severity: float = 0.5


_QUALITATIVE_FLOATS = {
    "very low": 0.1,
    "low": 0.25,
    "medium": 0.5,
    "moderate": 0.5,
    "high": 0.8,
    "very high": 0.95,
}

_TRUE_VALUES = {"true", "yes", "y", "approved", "valid", "pass", "passed", "improved", "success"}
_FALSE_VALUES = {"false", "no", "n", "rejected", "invalid", "fail", "failed"}
_VERDICT_MAP = {
    "improved": "improved",
    "improve": "improved",
    "success": "improved",
    "passed": "improved",
    "pass": "improved",
    "constant": "constant",
    "same": "constant",
    "stable": "constant",
    "failed": "failed",
    "fail": "failed",
    "error": "failed",
}


def coerce_text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    text = str(value).strip()
    return text or default


def coerce_list_of_str(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, tuple):
        return [str(item).strip() for item in value if str(item).strip()]
    if value is None:
        return []
    text = str(value).strip()
    if not text:
        return []
    return [part.strip() for part in re.split(r"[,\n;]+", text) if part.strip()]


def coerce_float(value: Any, default: float, *, minimum: float = 0.0, maximum: float = 1.0) -> float:
    number: float | None = None

    if isinstance(value, bool):
        number = 1.0 if value else 0.0
    elif isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in _QUALITATIVE_FLOATS:
            number = _QUALITATIVE_FLOATS[cleaned]
        else:
            match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
            if match:
                number = float(match.group(0))
                if "%" in cleaned:
                    number /= 100.0

    if number is None:
        number = default

    if maximum <= 1.0 and number > 1.0:
        number /= 100.0 if number > 100 else 1.0
    return max(minimum, min(maximum, number))


def coerce_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in _TRUE_VALUES:
            return True
        if cleaned in _FALSE_VALUES:
            return False
    return default


def coerce_verdict(value: Any, default: str = "constant") -> str:
    cleaned = coerce_text(value, default).lower()
    return _VERDICT_MAP.get(cleaned, default)
