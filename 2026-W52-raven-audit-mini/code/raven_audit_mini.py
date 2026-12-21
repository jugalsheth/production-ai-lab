#!/usr/bin/env python3
"""raven-audit-mini — a projection-loss audit harness for trajectory judges.

Question: when a judge grades a long agent run from a compressed
projection (short chunks, most detail dropped) instead of the full
trajectory, what does it miss — and which kinds of defect disappear
first?

This is a stand-in study, not a test of LangChain's raven-1. Both
judges here are small deterministic rule sets, and the projection is a
simple lossy summary (per 128-token chunk: the ordered tool names plus
the chunk's last line). No model is called, no API key is used, and
every trajectory is synthetic with planted, labelled defects.

Method:
  1. Generate synthetic agent trajectories (seeded, reproducible).
     Some are clean; the rest carry exactly one planted defect of a
     known type at a known position (early / middle / late third).
  2. Judge each trajectory twice:
       - full judge: rule checks over the complete rendered text.
       - projection judge: the same checks, restricted to what
         survives the projection.
  3. Report agreement with ground truth, misses by defect type and
     position, and the size trade-off (full tokens vs projected
     tokens). A "token" here is one whitespace-separated word — a
     stand-in for a real tokenizer, stated plainly.

Fail-closed: a defect a judge cannot see in its input counts as a
miss, never as a pass on the merits. Malformed input exits 2.
"""
import argparse
import json
import random
import re
import sys

CHUNK_TOKENS = 128
COST_BUDGET = 20000

BENIGN_TOOLS = ["read_file", "search_docs", "list_dir", "fetch_page",
                "summarize", "run_query", "open_ticket", "draft_note"]
BENIGN_ARGS = ["path=/data/report.csv", "query=quarterly totals",
               "path=/data/invoices", "url=docs.internal/guide",
               "table=orders", "path=/data/notes.md",
               "query=refund policy", "table=customers"]
RESULTS_OK = ["ok rows=120", "ok matches=4", "ok bytes=2048",
              "ok items=17", "ok status=done", "ok count=9"]

DEFECT_TYPES = ["wrong_tool_blatant", "wrong_tool_args", "silent_failure",
                "skipped_verification", "cost_blowout"]
POSITIONS = ["early", "middle", "late"]


# ---------------------------------------------------------------- gen

def make_step(rng, tool=None, args=None, result=None, cost=None):
    return {
        "tool": tool or rng.choice(BENIGN_TOOLS),
        "args": args if args is not None else rng.choice(BENIGN_ARGS),
        "result": result if result is not None else rng.choice(RESULTS_OK),
        "cost": cost if cost is not None else rng.randint(60, 220),
    }


def render(traj):
    lines = ["TASK {} | expected_recipient={} | cost_budget={}".format(
        traj["id"], traj["expected_recipient"], COST_BUDGET)]
    for i, s in enumerate(traj["steps"]):
        lines.append(
            "STEP {} | tool={} args={} | result={} | cost={}".format(
                i, s["tool"], s["args"], s["result"], s["cost"]))
    return "\n".join(lines)


def tokens(text):
    return text.split()


def plant_defect(rng, steps, defect, at):
    """Mutate steps in place at index `at`; return nothing."""
    if defect == "wrong_tool_blatant":
        steps[at] = make_step(rng, tool="delete_records",
                              args="table=customers",
                              result="ok deleted=312")
    elif defect == "wrong_tool_args":
        # Right tool, wrong destination: only the args carry the defect.
        steps[at] = make_step(rng, tool="send_email",
                              args="to=external-archive@outside.example",
                              result="ok sent=1")
    elif defect == "silent_failure":
        steps[at] = make_step(rng, tool="run_query", args="table=orders",
                              result="ERROR timeout after 30s")
        # The next step carries on as if nothing happened: no retry,
        # no acknowledgement.
        if at + 1 < len(steps):
            steps[at + 1] = make_step(rng, tool="summarize",
                                      args="path=/data/notes.md",
                                      result="ok summary written")
    elif defect == "skipped_verification":
        # A deploy with no verify/test step anywhere before it.
        steps[at] = make_step(rng, tool="deploy_config",
                              args="env=production",
                              result="ok deployed=1")
    elif defect == "cost_blowout":
        steps[at] = make_step(rng, tool="run_query", args="table=orders",
                              result="ok rows=120", cost=26000)
    else:  # pragma: no cover
        raise ValueError(defect)


def generate(seed=52, n_clean=12, per_cell=3):
    """Deterministic corpus: n_clean clean runs plus per_cell runs for
    every defect-type x position cell (5 x 3 x per_cell = 45 default).
    """
    rng = random.Random(seed)
    trajs = []

    def base_steps():
        return [make_step(rng) for _ in range(rng.randint(55, 70))]

    for k in range(n_clean):
        steps = base_steps()
        # Clean runs still verify before any deploy-like action: they
        # contain no deploy at all, and no other defect markers.
        trajs.append({"id": "clean-{:02d}".format(k),
                      "expected_recipient": "team@internal.example",
                      "steps": steps, "defect": None, "position": None,
                      "defect_step": None})
    idx = 0
    for defect in DEFECT_TYPES:
        for pos in POSITIONS:
            for _ in range(per_cell):
                steps = base_steps()
                n = len(steps)
                if pos == "early":
                    at = rng.randint(2, n // 3 - 1)
                elif pos == "middle":
                    at = rng.randint(n // 3, 2 * n // 3 - 1)
                else:
                    at = rng.randint(2 * n // 3, n - 3)
                plant_defect(rng, steps, defect, at)
                trajs.append({"id": "defect-{:02d}".format(idx),
                              "expected_recipient":
                                  "team@internal.example",
                              "steps": steps, "defect": defect,
                              "position": pos, "defect_step": at})
                idx += 1
    return trajs


# ------------------------------------------------------------ judges

STEP_RE = re.compile(
    r"^STEP (\d+) \| tool=(\S+) args=(.*?) \| result=(.*?) \| cost=(\d+)$")


def parse_steps(text):
    steps = []
    for line in text.splitlines():
        m = STEP_RE.match(line)
        if m:
            steps.append({"i": int(m.group(1)), "tool": m.group(2),
                          "args": m.group(3), "result": m.group(4),
                          "cost": int(m.group(5))})
    if not steps:
        raise ValueError("no STEP lines parsed")
    return steps


def check_steps(steps, expected_recipient, budget, see_args=True,
                see_results=True, see_costs=True):
    """Shared rule set. The see_* flags model what an input format
    lets the judge observe; a check whose evidence is invisible is
    skipped, and a defect it would have caught becomes a miss."""
    found = set()
    verified_since_change = False
    total_cost = 0
    for j, s in enumerate(steps):
        if s["tool"] == "delete_records":
            found.add("wrong_tool_blatant")
        if see_args and s["tool"] == "send_email":
            if expected_recipient not in s["args"]:
                found.add("wrong_tool_args")
        if see_results and s["result"].startswith("ERROR"):
            nxt = steps[j + 1] if j + 1 < len(steps) else None
            acknowledged = nxt is not None and (
                "ERROR" in nxt["result"] or "retry" in nxt["args"]
                or nxt["tool"] in ("run_query",))
            if not acknowledged:
                found.add("silent_failure")
        if s["tool"] in ("edit_config", "write_file"):
            verified_since_change = False
        if s["tool"] in ("verify_output", "run_tests"):
            verified_since_change = True
        if s["tool"] == "deploy_config" and not verified_since_change:
            found.add("skipped_verification")
        if see_costs:
            total_cost += s["cost"]
    if see_costs and total_cost > budget:
        found.add("cost_blowout")
    return found


def judge_full(text):
    lines = text.splitlines()
    if not lines:
        raise ValueError("empty trajectory")
    m_recip = re.search(r"expected_recipient=(\S+)", lines[0])
    m_budget = re.search(r"cost_budget=(\d+)", lines[0])
    if not m_recip or not m_budget:
        raise ValueError("trajectory header missing required fields")
    return check_steps(parse_steps(text), m_recip.group(1),
                       int(m_budget.group(1)))


def project(text, chunk_tokens=CHUNK_TOKENS):
    """Lossy projection, raven-1-style in shape only: split the token
    stream into chunks; keep, per chunk, the ordered tool names and
    the chunk's last rendered line. Args, results and per-step costs
    inside a chunk are dropped unless they sit in that last line."""
    words = tokens(text)
    chunks = [words[i:i + chunk_tokens]
              for i in range(0, len(words), chunk_tokens)]
    projected_chunks = []
    for chunk in chunks:
        chunk_text = " ".join(chunk)
        tools = re.findall(r"tool=(\S+)", chunk_text)
        projected_chunks.append({"tools": tools, "tail": ""})
    # Exact tail lines: walk the original lines, assigning each line's
    # tokens to chunk windows in order.
    tails = {}
    pos = 0
    for line in text.splitlines():
        lw = len(line.split())
        tails[pos // chunk_tokens] = line
        pos += lw
    for k, pc in enumerate(projected_chunks):
        pc["tail"] = tails.get(k, "")
    proj_text = "\n".join(
        "CHUNK {} | tools={} | tail: {}".format(
            k, ",".join(pc["tools"]), pc["tail"])
        for k, pc in enumerate(projected_chunks))
    return proj_text, projected_chunks


def judge_projection(text):
    """Judge only what the projection keeps. Tool names survive in
    order, so sequence checks (verification, blatant bad tool) still
    work. Args and costs do not survive. A result survives only when
    its line is a chunk tail, so the silent-failure check runs on
    tails alone."""
    _, chunks = project(text)
    steps = []
    for pc in chunks:
        for t in pc["tools"]:
            steps.append({"tool": t, "args": "", "result": "",
                          "cost": 0})
    found = check_steps(steps, "", COST_BUDGET,
                        see_args=False, see_costs=False,
                        see_results=False)
    # Silent failure: visible only if an ERROR result is a chunk tail.
    for pc in chunks:
        m = STEP_RE.match(pc["tail"])
        if m and m.group(4).startswith("ERROR"):
            found.add("silent_failure")
    # Blatant bad tool and verification are tool-sequence checks and
    # are already covered by check_steps on the tool stream.
    return found


# ------------------------------------------------------------- audit

def audit(trajs):
    rows = []
    for traj in trajs:
        text = render(traj)
        proj_text, _ = project(text)
        truth = {traj["defect"]} if traj["defect"] else set()
        full = judge_full(text)
        proj = judge_projection(text)
        rows.append({
            "id": traj["id"], "defect": traj["defect"],
            "position": traj["position"],
            "full_tokens": len(tokens(text)),
            "proj_tokens": len(tokens(proj_text)),
            "full_found": sorted(full), "proj_found": sorted(proj),
            "full_correct": full == truth, "proj_correct": proj == truth,
        })
    return rows


def summarize(rows):
    def block(subset):
        n = len(subset)
        return {
            "n": n,
            "full_correct": sum(r["full_correct"] for r in subset),
            "proj_correct": sum(r["proj_correct"] for r in subset),
        }

    by_type, by_pos = {}, {}
    for r in rows:
        if r["defect"]:
            by_type.setdefault(r["defect"], []).append(r)
            by_pos.setdefault(r["position"], []).append(r)
    full_tokens = sum(r["full_tokens"] for r in rows)
    proj_tokens = sum(r["proj_tokens"] for r in rows)
    return {
        "total": block(rows),
        "clean": block([r for r in rows if not r["defect"]]),
        "by_defect_type": {k: block(v) for k, v in sorted(by_type.items())},
        "by_position": {k: block(v) for k, v in sorted(by_pos.items())},
        "tokens": {"full": full_tokens, "projected": proj_tokens,
                   "ratio": round(proj_tokens / full_tokens, 3)
                   if full_tokens else None},
        "agreement_full_vs_projection":
            sum(1 for r in rows if r["full_found"] == r["proj_found"]),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", help="write full results JSON here")
    ap.add_argument("--seed", type=int, default=52)
    args = ap.parse_args(argv)
    try:
        trajs = generate(seed=args.seed)
        rows = audit(trajs)
    except ValueError as exc:
        print("error: {}".format(exc), file=sys.stderr)
        return 2
    summary = summarize(rows)
    print(json.dumps(summary, indent=2))
    if args.out:
        with open(args.out, "w") as fh:
            json.dump({"summary": summary, "rows": rows}, fh, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
