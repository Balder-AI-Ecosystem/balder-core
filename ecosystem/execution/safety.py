import re


BLOCK_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\brm\b",
        r"\brmdir\b",
        r"\bdel\b",
        r"remove-item",
        r"format\s+[a-z]:",
        r"shutdown",
        r"mkfs",
        r"diskpart",
        r"git\s+reset\s+--hard",
    )
]


def is_command_safe(command: str) -> bool:
    return not any(pattern.search(command) for pattern in BLOCK_PATTERNS)
