"""Asks Claude every request in assist_phrases.json and checks the settings it picks.

    python tests/assist_phrases.py [words in the request]

This asks Claude for real (once or twice for each request), which counts towards your Claude plan, so it isn't part of `python -m unittest`. Run it
after changing the prompt, the model or the effort in bespoke3d/assist.py. It ignores whether the assistant is on.

A request's "expect" is {setting: value, or [least, most]}, and "inside" the same for worked-out sizes. Nothing else may
change, but for switches turned on along the way, the settings an "inside" size is made from, and those in "more" (at least one of which must)."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bespoke3d import assist, get_setup, load_designs  # noqa: E402
from bespoke3d.modules import need_met  # noqa: E402

PHRASES = json.loads((Path(__file__).parent / "assist_phrases.json").read_text(encoding="utf-8"))


def size(d, values: dict, label: str):
    ns = SimpleNamespace(**values)
    t = next((t for lab, needs, t in assist.sizes(d) if lab == label and need_met(needs, ns)), None)
    if t:
        return sum(f * values[k] for k, f in t.items())
    return next((values[p.name] for p in d.params if p.label == label and need_met(p.needs, ns)), None)


def wrong(d, case: dict, got: dict) -> list:
    """What's wrong with an answer to a case ([]: nothing)."""
    changed = {c["name"]: c["to"] for c in got["changes"]}
    values = {**d.clean(case.get("start")), **changed}
    out = []

    def check(what, v, want):
        lo, hi = want if isinstance(want, list) else (want, want)
        if not (abs(v - lo) < 0.06 or lo <= v <= hi if isinstance(v, (int, float)) and not isinstance(lo, str) else v == lo):
            out.append(f"{what} is {v}, not {want}")
    for k, want in case.get("expect", {}).items():
        check(k, values[k], want)
    for label, want in case.get("inside", {}).items():
        v = size(d, values, label)
        out.append(f"no {label}") if v is None else check(label, v, want)
    if case.get("question") and not got["question"]:
        out.append("didn't ask for the missing measurement")
    more = case.get("more", [])
    if more and not set(more) & set(changed):
        out.append(f"changed none of {', '.join(more)}")
    fine = set(case.get("expect", {})) | set(more) | {c["name"] for c in got["changes"] if c["auto"]}
    if "inside" in case:
        fine |= {"measure", "inside", "diameter", "width", "depth", "height"}
    extra = set(changed) - fine
    if extra:
        out.append(f"also changed {', '.join(sorted(extra))}")
    return out


def main():
    words = " ".join(sys.argv[1:]).lower()
    cases = [c for c in PHRASES if words in c["say"].lower()]
    designs = load_designs()

    def run(c):
        d = designs[c["design"]]
        try:
            got = assist.ask(d, d.clean(c.get("start")), c["say"], c.get("units", "mm"))
        except assist.AssistError as e:
            return [str(e)]
        return wrong(d, c, got)
    with patch.object(assist, "get_setup", lambda: {**get_setup(), "assistant": True}), ThreadPoolExecutor(4) as pool:
        bad = 0
        for c, errors in zip(cases, pool.map(run, cases)):
            bad += bool(errors)
            print(f"{'FAIL' if errors else 'ok  '}  {c['say']}" + "".join(f"\n        {e}" for e in errors), flush=True)
    print(f"{len(cases) - bad} of {len(cases)} right")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
