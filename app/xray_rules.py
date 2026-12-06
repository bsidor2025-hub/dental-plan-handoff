"""C4 X-ray rule check. Fixed rules, not AI: the rules are known and the insurance specialist owns them.

If the rules or the X-ray inventory cannot be read, every line reads "check not done".
The check never passes silently (FR-04).
"""
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from .models import Xray


class RulesUnavailable(Exception):
    pass


@dataclass
class XrayRules:
    version: str
    max_age_days: int
    rules: dict[str, dict]

    @classmethod
    def load(cls, path: str | Path) -> "XrayRules":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            return cls(data["version"], int(data["max_age_days"]), dict(data["rules"]))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise RulesUnavailable(str(exc)) from exc

    def required(self, procedure: str | None) -> dict | None:
        return self.rules.get(procedure) if procedure else None


def check_item(rules: XrayRules | None, inventory: list[dict] | None,
               procedure: str | None, tooth: int | None, today: date,
               current: str | None = None) -> tuple[str | None, str]:
    """Return (required X-ray kind or None, Xray status) for one plan line.

    A line the dentist deferred stays deferred while the X-ray is still missing.
    """
    if rules is None or inventory is None:
        return None, Xray.NOT_DONE
    rule = rules.required(procedure)
    if rule is None:
        return None, Xray.NOT_REQUIRED
    if rule["per_tooth"] and tooth is None:
        return rule["xray"], Xray.NOT_DONE  # cannot check until the tooth is known
    oldest = today - timedelta(days=rules.max_age_days)
    for x in inventory:
        if x["kind"] != rule["xray"]:
            continue
        if rule["per_tooth"] and x["tooth"] != tooth:
            continue
        if date.fromisoformat(x["taken_on"]) >= oldest:
            return rule["xray"], Xray.ON_FILE
    if current == Xray.DEFERRED:
        return rule["xray"], Xray.DEFERRED
    return rule["xray"], Xray.MISSING
