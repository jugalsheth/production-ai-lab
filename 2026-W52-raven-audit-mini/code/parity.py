#!/usr/bin/env python3
"""Parity checks for raven-audit-mini.

Six checks:
  1. Corpus shape: seeded generation gives the labelled corpus the
     README describes (clean runs plus every defect x position cell).
  2. Full judge is exact on this synthetic corpus: it reads the whole
     text, so it must find every planted defect and flag no clean run.
  3. Projection blindness is structural, not random: defects carried
     only in dropped fields (args, per-step costs) are missed on
     every occurrence.
  4. Projection keeps sequence evidence: tool-name defects and the
     skipped-verification sequence are still caught.
  5. Projection actually compresses, and determinism: identical
     reruns, byte for byte.
  6. Fail-closed: an unparseable trajectory raises ValueError
     instead of being judged as a pass.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import raven_audit_mini as mod  # noqa: E402


def main(argv=None):
    trajs = mod.generate()
    rows = mod.audit(trajs)
    by_id = {r["id"]: r for r in rows}
    results = []

    defect_rows = [r for r in rows if r["defect"]]
    clean_rows = [r for r in rows if not r["defect"]]
    cells = {(r["defect"], r["position"]) for r in defect_rows}
    ok = len(clean_rows) == 12 and len(defect_rows) == 45
    ok &= cells == {(d, p) for d in mod.DEFECT_TYPES
                    for p in mod.POSITIONS}
    results.append(("1. corpus shape (12 clean, 45 planted, 15 cells)",
                    ok, ["rows: {}".format(len(rows))]))

    ok = all(r["full_correct"] for r in rows)
    results.append(("2. full judge exact on synthetic corpus", ok,
                    ["full correct: {}/{}".format(
                        sum(r["full_correct"] for r in rows), len(rows))]))

    ok = True
    for r in defect_rows:
        if r["defect"] in ("wrong_tool_args", "cost_blowout"):
            ok &= r["defect"] not in r["proj_found"]
    results.append(("3. projection always misses args/cost defects", ok,
                    ["those fields never survive the projection"]))

    ok = True
    for r in defect_rows:
        if r["defect"] in ("wrong_tool_blatant", "skipped_verification"):
            ok &= r["defect"] in r["proj_found"]
    results.append(("4. projection keeps tool-sequence defects", ok,
                    ["tool names survive in order"]))

    summary = mod.summarize(rows)
    ok = summary["tokens"]["ratio"] < 0.5
    again = mod.summarize(mod.audit(mod.generate()))
    ok &= json.dumps(summary, sort_keys=True) == \
        json.dumps(again, sort_keys=True)
    results.append(("5. projection compresses; reruns identical", ok,
                    ["token ratio: {}".format(summary["tokens"]["ratio"])]))

    ok = False
    try:
        mod.judge_full("no steps here at all")
    except ValueError:
        ok = True
    results.append(("6. unparseable input fails closed", ok,
                    ["judge_full raises ValueError on empty text"]))

    all_ok = True
    for name, passed, notes in results:
        all_ok &= passed
        print("{} {}".format("PASS" if passed else "FAIL", name))
        for note in notes:
            print("     {}".format(note))
    print("parity: {}/{}".format(sum(1 for _, p, _ in results if p),
                                 len(results)))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
