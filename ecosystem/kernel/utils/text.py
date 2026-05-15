"""Shared text normalization utilities.

Single source of truth — import from here, do not redefine in other modules.
"""

from __future__ import annotations

import re
import unicodedata


def normalize_compact_text(text: object) -> str:
    """Lowercase and collapse whitespace without stripping punctuation or accents."""
    return " ".join(str(text or "").strip().lower().split())


def normalize_for_match(text: str) -> str:
    """Unicode-fold and lowercase text for phrase matching.

    Strips diacritics so Vietnamese tone marks compare equal to
    their unmarked equivalents (e.g. 'xin chào' → 'xin chao').
    """
    lowered = text.lower().strip()
    folded = unicodedata.normalize("NFKD", lowered)
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def normalize_for_control(text: str) -> str:
    """Aggressively strip to alphanumeric+colon tokens for control-flow matching.

    Use this for confirmation/prefix detection where punctuation is noise.
    """
    compact = re.sub(r"[^a-z0-9:]+", " ", normalize_for_match(text))
    return " ".join(compact.split())


# ---------------------------------------------------------------------------
# Module-private backwards-compat aliases used by some legacy callers that
# referenced the private names.  New code should use the public names above.
# ---------------------------------------------------------------------------
_normalize_for_match = normalize_for_match
_normalize_for_control = normalize_for_control
