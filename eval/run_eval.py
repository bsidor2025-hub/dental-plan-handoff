"""Score an extractor against the synthetic answer keys.

    python -m eval.run_eval                  # offline extractor
    python -m eval.run_eval --extractor claude   # needs ANTHROPIC_API_KEY

For each expected plan line:
  correct   an unflagged line with the same tooth and procedure (or, for must_flag cases, a flagged line)
  flagged   not correct, but flagged for the dentist with the same procedure: safe, the dentist fixes it
  missed    nothing for it at all
Every unflagged line the answer key does not contain is "wrong, not flagged": the unsafe error,
because a busy reviewer could confirm it.
"""
import argparse
import json
import statistics
from datetime import date
from pathlib import Path

from app.extraction import verify
from app.extraction.offline import OfflineExtractor

HERE = Path(__file__).resolve().parent


def score(expected: list[dict], items) -> dict:
    remaining = list(items)
    res = {"expected": len(expected), "correct": 0, "flagged": 0, "missed": 0, "wrong_unflagged": 0}
    for e in expected:
        hit = None
        if e.get("must_flag"):
            hit = next((c for c in remaining if c.flag and c.procedure in (e["procedure"], None)), None)
            if hit:
                res["correct"] += 1
        else:
            hit = next((c for c in remaining if not c.flag and c.procedure == e["procedure"] and c.tooth == e["tooth"]), None)
            if hit:
                res["correct"] += 1
            else:
                hit = next((c for c in remaining if c.flag and c.procedure in (e["procedure"], None)), None)
                if hit:
                    res["flagged"] += 1
        if hit:
            remaining.remove(hit)
        else:
            res["missed"] += 1
    res["wrong_unflagged"] = sum(1 for c in remaining if not c.flag)
    res["extra_flagged"] = sum(1 for c in remaining if c.flag)
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--extractor", choices=["offline", "claude"], default="offline")
    args = ap.parse_args()
    if args.extractor == "claude":
        from app.extraction.claude import ClaudeExtractor
        ex = ClaudeExtractor()
    else:
        ex = OfflineExtractor()

    cases = json.loads((HERE / "dictations.json").read_text(encoding="utf-8"))["cases"]
    rows, totals, times = [], {"expected": 0, "correct": 0, "flagged": 0, "missed": 0, "wrong_unflagged": 0,
                               "extra_flagged": 0}, []
    for case in cases:
        result = ex.extract(case["text"])
        items = verify(case["text"], result.items)
        s = score(case["expected"], items)
        s["error"] = result.error
        times.append(result.seconds)
        for k in totals:
            totals[k] += s[k]
        got = "; ".join(f"{c.procedure or '?'} {c.tooth if c.tooth is not None else '-'}{' [FLAG]' if c.flag else ''}"
                        for c in items) or "(none)"
        rows.append((case, s, got))

    out = [f"# Extraction evaluation: `{ex.model_version}`", "",
           f"Run {date.today().isoformat()} on {len(cases)} synthetic dictations (`eval/dictations.json`).", "",
           "| Metric | Count |", "|---|---|",
           f"| Expected plan lines | {totals['expected']} |",
           f"| Correct | {totals['correct']} |",
           f"| Flagged for the dentist (safe) | {totals['flagged']} |",
           f"| Missed | {totals['missed']} |",
           f"| **Wrong and not flagged (unsafe)** | **{totals['wrong_unflagged']}** |",
           f"| Extra flagged lines | {totals['extra_flagged']} |",
           f"| Median / max extraction time | {statistics.median(times):.3f} s / {max(times):.3f} s |", "",
           "| Case | Scenario | Expected | Extracted | Result |", "|---|---|---|---|---|"]
    for case, s, got in rows:
        exp = "; ".join(f"{e['procedure']} {e['tooth'] if e['tooth'] is not None else '-'}{' [FLAG]' if e.get('must_flag') else ''}"
                        for e in case["expected"]) or "(none)"
        verdict = "ok" if s["correct"] == s["expected"] and not s["wrong_unflagged"] else \
            ("UNSAFE" if s["wrong_unflagged"] else "needs dentist")
        if s["error"]:
            verdict = f"error: {s['error']}"
        out.append(f"| {case['id']} | {case['scenario']} | {exp} | {got} | {verdict} |")
    report = "\n".join(out) + "\n"
    name = "offline" if args.extractor == "offline" else "claude"
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / f"{name}.md").write_text(report, encoding="utf-8")
    (HERE / "results" / f"{name}.json").write_text(json.dumps(
        {"extractor": ex.model_version, "totals": totals, "cases": [{"id": c["id"], **s} for c, s, _ in rows]},
        indent=2), encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
