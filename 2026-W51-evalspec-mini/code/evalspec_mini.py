#!/usr/bin/env python3
"""EvalSpec mini: are two benchmark scores actually comparable?

An original, stdlib-only checker built on the EvalSpec field tiers in
Psychias et al., "LLM Evaluation Discrepancies and How to Prevent Them"
(arXiv:2612.11906, Table 2). It is not the authors' code and it does not
reproduce their dataset.

The rule, in one paragraph: the paper's Required tier is the comparability
floor. A known mismatch on a Required regime field means the two scores
were not produced under the same regime, so the verdict is
``not_comparable``. A missing Required field means nobody can tell, so the
verdict is ``unknown`` -- missing metadata never passes. Only when every
Required field is present and every regime field matches is the verdict
``comparable``. Recommended-tier differences (temperature, seed, hardware)
are reproducibility warnings, not verdicts: that is the paper's own tiering.

``model_id`` must be present but may differ -- comparing two models under
one regime is the point. ``evaluation_timestamp`` must be present but may
differ; a date is provenance, not a regime.
"""
import argparse
import json
import sys
from datetime import datetime

SCORING_MODES = ("log-likelihood", "generation", "preference", "execution")

# EvalSpec Required tier (arXiv:2612.11906, Table 2). answer_parser_version
# is required for generation-scored results only; judge_prompt_hash and
# judge_score_rule for judge-scored results only.
REQUIRED_BASE = (
    "model_id", "benchmark_id", "benchmark_variant", "scoring_mode",
    "harness_name", "harness_version", "n_shot", "prompt_template_hash",
    "evaluation_timestamp", "judge_model",
)
# Required fields that define the regime and so must match. model_id and
# evaluation_timestamp are required to exist, not to match.
REGIME_BASE = (
    "benchmark_id", "benchmark_variant", "scoring_mode", "harness_name",
    "harness_version", "n_shot", "prompt_template_hash", "judge_model",
)
RECOMMENDED = ("temperature", "top_p", "random_seed", "quantization",
               "hardware")


class InputError(ValueError):
    pass


def present(record, field):
    """judge_model is the one Required field where null is a real answer
    ('no judge'), distinct from the key being absent ('nobody said')."""
    if field not in record:
        return False
    if field == "judge_model":
        return True
    return record[field] is not None


def validate(record, label):
    if not isinstance(record, dict):
        raise InputError(f"{label}: record must be a JSON object")
    mode = record.get("scoring_mode")
    if mode is not None and mode not in SCORING_MODES:
        raise InputError(f"{label}: scoring_mode {mode!r} not in "
                         f"{list(SCORING_MODES)}")
    n = record.get("n_shot")
    if n is not None and (isinstance(n, bool) or not isinstance(n, int)
                          or n < 0):
        raise InputError(f"{label}: n_shot must be a non-negative integer")
    ts = record.get("evaluation_timestamp")
    if ts is not None:
        try:
            datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        except ValueError:
            raise InputError(f"{label}: evaluation_timestamp is not ISO 8601")
    for field in REQUIRED_BASE + ("answer_parser_version",
                                  "judge_prompt_hash", "judge_score_rule"):
        value = record.get(field)
        if isinstance(value, str) and not value.strip():
            raise InputError(f"{label}: {field} is an empty string; "
                             "omit it if it is unknown")


def required_fields(record):
    fields = list(REQUIRED_BASE)
    if record.get("scoring_mode") == "generation":
        fields.append("answer_parser_version")
    if record.get("judge_model") is not None:
        # A judge name alone does not fix the measurement (paper, section 6).
        fields += ["judge_prompt_hash", "judge_score_rule"]
    return fields


def regime_fields(a, b):
    fields = list(REGIME_BASE)
    if a.get("scoring_mode") == b.get("scoring_mode") == "generation":
        fields.append("answer_parser_version")
    if a.get("judge_model") is not None and b.get("judge_model") is not None:
        fields += ["judge_prompt_hash", "judge_score_rule"]
    return fields


def compare(pair_id, a, b):
    validate(a, f"{pair_id}.a")
    validate(b, f"{pair_id}.b")
    missing = {
        "a": [f for f in required_fields(a) if not present(a, f)],
        "b": [f for f in required_fields(b) if not present(b, f)],
    }
    mismatches = [
        {"field": f, "a": a.get(f), "b": b.get(f)}
        for f in regime_fields(a, b)
        if present(a, f) and present(b, f) and a.get(f) != b.get(f)
    ]
    warnings = []
    for f in RECOMMENDED:
        if not present(a, f) or not present(b, f):
            warnings.append(f"reproducibility: {f} not recorded on both "
                            "records")
        elif a[f] != b[f]:
            warnings.append(f"reproducibility: {f} differs "
                            f"({a[f]!r} vs {b[f]!r})")
    if (a.get("score") is not None and a.get("score") == b.get("score")
            and a.get("provenance_url")
            and a.get("provenance_url") == b.get("provenance_url")):
        warnings.append("independence: identical score and provenance_url; "
                        "this may be one measurement reported twice, not "
                        "two measurements agreeing")

    if mismatches:
        verdict = "not_comparable"   # proven different regime
    elif missing["a"] or missing["b"]:
        verdict = "unknown"          # fail closed: nobody can tell
    else:
        verdict = "comparable"

    result = {"id": pair_id, "verdict": verdict, "mismatches": mismatches,
              "missing": missing, "warnings": warnings}
    if isinstance(a.get("score"), (int, float)) and \
            isinstance(b.get("score"), (int, float)):
        result["score_delta_b_minus_a"] = round(b["score"] - a["score"], 6)
    return result


def check_pairs(data):
    if not isinstance(data, dict) or not isinstance(data.get("pairs"), list):
        raise InputError("input must be an object with a 'pairs' list")
    results = []
    for i, pair in enumerate(data["pairs"]):
        if not isinstance(pair, dict) or "a" not in pair or "b" not in pair:
            raise InputError(f"pairs[{i}]: needs 'a' and 'b' records")
        results.append(compare(pair.get("id", f"pair-{i}"),
                               pair["a"], pair["b"]))
    summary = {v: sum(r["verdict"] == v for r in results)
               for v in ("comparable", "not_comparable", "unknown")}
    return {"summary": summary, "results": results}


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pairs", required=True,
                    help="JSON file: {\"pairs\": [{\"id\", \"a\", \"b\"}]}")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    try:
        result = check_pairs(load_json(args.pairs))
    except (InputError, json.JSONDecodeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(result, indent=2, sort_keys=False) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
