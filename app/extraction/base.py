"""Extraction interface and the K2 excerpt check, shared by every extractor.

Whatever the extractor returns, each plan line must cite words from the transcript, and
its tooth number and procedure must appear in those words. A line that fails is flagged
and the unverified field is left blank, never guessed (FR-02, FR-03, NFR-08).
"""
from dataclasses import dataclass, field
from typing import Protocol

from ..vocab import FULL_MOUTH, PROCEDURES, mentions_procedure, mentions_tooth


@dataclass
class Candidate:
    procedure: str | None
    tooth: int | None
    excerpt_start: int | None
    excerpt_end: int | None
    flag: str | None = None


@dataclass
class ExtractionResult:
    items: list[Candidate]
    model_version: str
    error: str | None = None          # set when the extractor failed; the plan then needs the dentist
    seconds: float = 0.0
    raw: list[dict] = field(default_factory=list)


class Extractor(Protocol):
    def extract(self, transcript: str) -> ExtractionResult: ...


def _add(flag: str | None, reason: str) -> str:
    return reason if not flag else f"{flag}; {reason}"


def verify(transcript: str, items: list[Candidate]) -> list[Candidate]:
    """K2: check every candidate against its cited words."""
    out = []
    for c in items:
        c = Candidate(c.procedure, c.tooth, c.excerpt_start, c.excerpt_end, c.flag)
        s, e = c.excerpt_start, c.excerpt_end
        if s is None or e is None or not (0 <= s < e <= len(transcript)):
            c.excerpt_start = c.excerpt_end = None
            c.flag = _add(c.flag, "No source words found in the dictation")
            out.append(c)
            continue
        words = transcript[s:e]
        if c.procedure not in PROCEDURES:
            c.flag = _add(c.flag, f"Unknown procedure '{c.procedure}'" if c.procedure else "No procedure")
            c.procedure = None
        elif not mentions_procedure(words, c.procedure):
            c.flag = _add(c.flag, "Procedure is not in the cited words")
            c.procedure = None
        if c.procedure in FULL_MOUTH:
            c.tooth = None
        elif c.tooth is None:
            c.flag = c.flag or "No tooth number"
        elif not 1 <= c.tooth <= 32:
            c.flag = _add(c.flag, f"Tooth {c.tooth} is outside 1-32")
            c.tooth = None
        elif not mentions_tooth(words, c.tooth):
            c.flag = _add(c.flag, f"Tooth {c.tooth} is not in the cited words")
            c.tooth = None
        out.append(c)
    return out
