"""The practice's procedure list and tooth-number wording (NFR-06).

Universal numbering, teeth 1-32. The keys are the names shown on screen; the lists are
the words a dentist may say for each one.
"""
import re

PROCEDURES: dict[str, list[str]] = {
    "crown": ["crown", "crowns"],
    "filling": ["filling", "fillings", "composite", "restoration", "restorations"],
    "root canal": ["root canal", "root canals", "rct", "endo"],
    "extraction": ["extraction", "extractions", "extract", "pull", "remove"],
    "implant": ["implant", "implants"],
    "bridge": ["bridge"],
    "sealant": ["sealant", "sealants"],
    "scaling and root planing": ["scaling and root planing", "srp", "deep cleaning"],
}

# Procedures done on the whole mouth, so they need no tooth number.
FULL_MOUTH = {"scaling and root planing"}

_UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_TEENS = ["ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
          "seventeen", "eighteen", "nineteen"]


def number_words(n: int) -> list[str]:
    """Spoken forms of a tooth number: 14 -> ['fourteen'], 21 -> ['twenty-one', 'twenty one']."""
    if n < 10:
        return [_UNITS[n]]
    if n < 20:
        return [_TEENS[n - 10]]
    tens = {2: "twenty", 3: "thirty"}.get(n // 10)
    if tens is None:
        return []
    if n % 10 == 0:
        return [tens]
    unit = _UNITS[n % 10]
    return [f"{tens}-{unit}", f"{tens} {unit}"]


WORD_TO_NUMBER = {w: n for n in range(1, 40) for w in number_words(n)}


def mentions_tooth(text: str, tooth: int) -> bool:
    """True if the tooth number appears in the text as digits or words (K2 check)."""
    low = text.lower()
    if re.search(rf"(?<!\d){tooth}(?!\d)", low):
        return True
    return any(re.search(rf"\b{re.escape(w)}\b", low) for w in number_words(tooth))


def mentions_procedure(text: str, procedure: str) -> bool:
    low = text.lower()
    return any(re.search(rf"\b{re.escape(s)}\b", low) for s in PROCEDURES.get(procedure, []))
