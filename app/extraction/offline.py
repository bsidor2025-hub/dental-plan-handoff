"""Offline extractor: deterministic pattern matching, no network.

Used when no Claude API key is configured, so the prototype, tests and demo always run.
It is deliberately cautious: when it cannot tell which tooth a procedure belongs to, it
flags the line for the dentist instead of guessing.
"""
import re
import time

from ..vocab import FULL_MOUTH, PROCEDURES, WORD_TO_NUMBER
from .base import Candidate, ExtractionResult

VERSION = "offline-patterns-1.0"

_PROC_RE = re.compile(
    r"\b(" + "|".join(sorted((re.escape(s) for v in PROCEDURES.values() for s in v), key=len, reverse=True)) + r")\b",
    re.I,
)
_SYN_TO_PROC = {s: p for p, syns in PROCEDURES.items() for s in syns}
_WORDS = "|".join(sorted((re.escape(w) for w in WORD_TO_NUMBER), key=len, reverse=True))
_NUM_RE = re.compile(rf"(?<![\d.])(\d{{1,2}})(?![\d.]\d)|\b({_WORDS})\b", re.I)
# Numbers that are not teeth: "2 surfaces", "6 months", "3 mm".
_NOT_TOOTH_AFTER = re.compile(r"\s*(surfaces?|months?|weeks?|years?|mm|millimet|percent|%|minutes?|days?|units?)\b", re.I)
_CORRECTION = re.compile(r"\b(no|i mean|sorry|actually|wait|correction|make that|or)\b", re.I)
_NEGATED = re.compile(r"\b(no|not|don't|do not|without)\s+(\w+\s+){0,1}$", re.I)
_SKIP = re.compile(r"\b(watch|monitor|keep an eye|looks good|healthy|next visit|recheck)\b", re.I)
_SENTENCE = re.compile(r"[^.;\n]+")
_CUE_BEFORE = re.compile(r"\b(tooth|teeth|number)\s*#?\s*$|#\s*$", re.I)


def _numbers(text: str, offset: int) -> list[tuple[int, int, int]]:
    out = []
    for m in _NUM_RE.finditer(text):
        if _NOT_TOOTH_AFTER.match(text, m.end()):
            continue
        n = int(m.group(1)) if m.group(1) else WORD_TO_NUMBER[m.group(2).lower()]
        start = m.start()
        cue = _CUE_BEFORE.search(text[:start])  # include "tooth" / "number" / "#" in the cited words
        if cue:
            start = cue.start()
        out.append((n, offset + start, offset + m.end()))
    return out


class OfflineExtractor:
    model_version = VERSION

    def extract(self, transcript: str) -> ExtractionResult:
        t0 = time.perf_counter()
        items: list[Candidate] = []
        for sent in _SENTENCE.finditer(transcript):
            s0, text = sent.start(), sent.group(0)
            procs = list(_PROC_RE.finditer(text))
            for i, pm in enumerate(procs):
                if _NEGATED.search(text[: pm.start()]):
                    continue
                proc = _SYN_TO_PROC[pm.group(1).lower()]
                # This procedure owns the words up to the next procedure in the sentence;
                # teeth said before the first procedure belong to the first one.
                start = 0 if i == 0 else pm.start()
                end = procs[i + 1].start() if i + 1 < len(procs) else len(text)
                window = text[start:end]
                if _SKIP.search(window):
                    continue
                nums = _numbers(window, s0 + start)
                p_s, p_e = s0 + pm.start(), s0 + pm.end()
                if proc in FULL_MOUTH:
                    items.append(Candidate(proc, None, p_s, p_e))
                    continue
                if not nums:
                    items.append(Candidate(proc, None, p_s, p_e, "No tooth number"))
                    continue
                if len(nums) >= 2 and _CORRECTION.search(transcript[nums[0][2]:nums[-1][1]]):
                    s, e = min(p_s, nums[0][1]), max(p_e, nums[-1][2])
                    said = ", ".join(str(n[0]) for n in nums)
                    items.append(Candidate(proc, None, s, e, f"Unclear tooth number (heard {said})"))
                    continue
                seen = set()
                for n, ns, ne in nums:
                    if n in seen:
                        continue
                    seen.add(n)
                    s, e = min(p_s, ns), max(p_e, ne)
                    items.append(Candidate(proc, n, s, e))
        return ExtractionResult(items, VERSION, seconds=time.perf_counter() - t0)
