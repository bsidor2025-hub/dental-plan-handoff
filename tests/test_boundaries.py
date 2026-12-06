"""K1 (NFR-01) and NFR-11: only the Claude extractor may talk to the cloud AI; repository data is synthetic."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_only_claude_module_imports_anthropic():
    offenders = [p.relative_to(ROOT).as_posix() for p in (ROOT / "app").rglob("*.py")
                 if re.search(r"^\s*(import anthropic|from anthropic)", p.read_text(encoding="utf-8"), re.M)
                 and p.name != "claude.py"]
    assert offenders == []


def test_seed_patients_are_marked_synthetic():
    data = json.loads((ROOT / "data" / "synthetic" / "seed.json").read_text(encoding="utf-8"))
    assert all("(synthetic)" in p["name"] for p in data["patients"])


def test_no_api_keys_committed():
    for p in ROOT.rglob("*"):
        if p.is_file() and ".venv" not in p.parts and ".git" not in p.parts and p.suffix in {".py", ".json", ".md", ".toml", ".txt", ".yml", ".html"}:
            assert "sk-" + "ant-" not in p.read_text(encoding="utf-8", errors="ignore"), p
