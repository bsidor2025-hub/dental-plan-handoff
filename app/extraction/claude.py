"""Claude extractor. The only module that calls the cloud AI (control K1, NFR-01).

The model is asked only to record what was said, as structured JSON. It quotes the
dentist's words for each line, and this code finds the quote in the transcript to get
the excerpt position. The K2 check in base.py then verifies every line.

Real patient data may only be sent under a signed BAA. The prototype sends synthetic
dictations only (NFR-11).
"""
import json
import os
import time

from ..vocab import PROCEDURES
from .base import Candidate, ExtractionResult

PROMPT_VERSION = "prompt-v1"
DEFAULT_MODEL = "claude-opus-5-5"

SYSTEM_PROMPT = """You turn a dentist's spoken treatment-plan dictation into plan lines for staff to review.
Record only what the dentist said. Never suggest, add, or infer treatment.

For each procedure the dentist says should be done:
- procedure: one of the allowed names.
- tooth: the Universal tooth number (1-32), or null for whole-mouth procedures.
- quote: the shortest exact words copied from the dictation that contain both the procedure and the tooth number.
- unclear: true if the tooth or procedure is uncertain or corrected (for example "tooth 2, no, 3"), and then set tooth to null.
- reason: why it is unclear, or "" if clear.

Do not list items the dentist says to watch, monitor, or not treat. If nothing is to be done, return an empty list."""

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "procedure": {"type": "string", "enum": list(PROCEDURES)},
                    "tooth": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
                    "quote": {"type": "string"},
                    "unclear": {"type": "boolean"},
                    "reason": {"type": "string"},
                },
                "required": ["procedure", "tooth", "quote", "unclear", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}


class ExtractionFailed(Exception):
    pass


def locate(transcript: str, quote: str) -> tuple[int | None, int | None]:
    """Find the model's quote in the transcript: exact match first, then ignoring case."""
    quote = quote.strip()
    if not quote:
        return None, None
    i = transcript.find(quote)
    if i < 0:
        i = transcript.lower().find(quote.lower())
    return (i, i + len(quote)) if i >= 0 else (None, None)


class ClaudeExtractor:
    def __init__(self, client=None, model: str | None = None):
        self.model = model or os.environ.get("DPH_CLAUDE_MODEL", DEFAULT_MODEL)
        self.model_version = f"{self.model}/{PROMPT_VERSION}"
        self._client = client

    @property
    def client(self):
        if self._client is None:
            import anthropic  # imported here so the rest of the app never loads the SDK
            self._client = anthropic.Anthropic()
        return self._client

    def _call(self, transcript: str) -> list[dict]:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=4000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": f"Dictation:\n<dictation>\n{transcript}\n</dictation>"}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            # If the primary model declines, the API retries on a fallback model in the same call.
            extra_headers={"anthropic-beta": "server-side-fallback-2026-07-01"},
            extra_body={"fallbacks": "default"},
        )
        if response.stop_reason == "refusal":
            raise ExtractionFailed("the model declined the request")
        if response.stop_reason == "max_tokens":
            raise ExtractionFailed("the model output was cut off")
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise ExtractionFailed("no text in the model response")
        try:
            data = json.loads(text)
            return list(data["items"])
        except (ValueError, KeyError, TypeError) as exc:
            raise ExtractionFailed(f"output did not match the schema: {exc}") from exc

    def extract(self, transcript: str) -> ExtractionResult:
        t0 = time.perf_counter()
        try:
            raw = self._call(transcript)
        except ExtractionFailed as exc:
            return ExtractionResult([], self.model_version, error=str(exc), seconds=time.perf_counter() - t0)
        except Exception as exc:  # network, auth, rate limit: the dentist enters the plan by hand
            return ExtractionResult([], self.model_version, error=f"AI service error: {type(exc).__name__}",
                                    seconds=time.perf_counter() - t0)
        items = []
        for r in raw:
            s, e = locate(transcript, str(r.get("quote", "")))
            tooth = r.get("tooth")
            flag = None
            if r.get("unclear"):
                flag = f"AI marked this unclear: {r.get('reason') or 'no reason given'}"
                tooth = None
            items.append(Candidate(r.get("procedure"), tooth if isinstance(tooth, int) else None, s, e, flag))
        return ExtractionResult(items, self.model_version, seconds=time.perf_counter() - t0, raw=raw)
