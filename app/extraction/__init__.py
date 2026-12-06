"""C3 AI processing: pick the extractor.

DPH_EXTRACTOR=auto (default) uses Claude when ANTHROPIC_API_KEY is set, otherwise the
offline extractor. Set it to "offline" or "claude" to force one.
"""
import os

from .base import Candidate, ExtractionResult, Extractor, verify
from .offline import OfflineExtractor


def get_extractor() -> Extractor:
    choice = os.environ.get("DPH_EXTRACTOR", "auto").lower()
    if choice == "claude" or (choice == "auto" and os.environ.get("ANTHROPIC_API_KEY")):
        from .claude import ClaudeExtractor
        return ClaudeExtractor()
    return OfflineExtractor()


__all__ = ["Candidate", "ExtractionResult", "Extractor", "OfflineExtractor", "get_extractor", "verify"]
