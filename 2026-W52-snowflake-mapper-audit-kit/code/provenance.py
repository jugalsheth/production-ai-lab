"""Cryptographic provenance, canonical hashing, HMAC signing, and --verify engine.

Stdlib only (hashlib + hmac + json). Guarantees that any single-bit mutation
to verdicts, counts, thresholds, findings, or pinned input files is detected
deterministically offline.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from models import InputError, load_json_file

CANONICALIZATION_ID = "json-sort-keys-compact-utf8"


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
    except OSError as exc:
        raise InputError(f"cannot hash file {path}: {exc}") from exc
    return h.hexdigest()


def sha256_json_object(obj: Any) -> str:
    return sha256_bytes(canonical_json_bytes(obj))


def load_signing_key(key_file: str | Path | None = None, env_value: str | None = None) -> bytes | None:
    if key_file is not None:
        try:
            raw = Path(key_file).read_bytes().strip()
        except OSError as exc:
            raise InputError(f"cannot read signing key file {key_file}: {exc}") from exc
        if not raw:
            raise InputError(f"signing key file {key_file} is empty")
        return raw
    if env_value:
        raw = env_value.strip().encode("utf-8")
        if raw:
            return raw
    return None


def seal_report(payload: dict[str, Any], signing_key: bytes | None = None) -> dict[str, Any]:
    """Attach tamper-evident SHA-256 digest (and optional HMAC-SHA256) to payload."""
    body = {k: v for k, v in payload.items() if k != "integrity"}
    canonical = canonical_json_bytes(body)
    integrity: dict[str, Any] = {
        "algorithm": "sha256",
        "canonicalization": CANONICALIZATION_ID,
        "report_sha256": sha256_bytes(canonical),
        "signed": signing_key is not None,
    }
    if signing_key is not None:
        integrity["hmac_algorithm"] = "hmac-sha256"
        integrity["hmac_sha256"] = hmac.new(signing_key, canonical, hashlib.sha256).hexdigest()
    sealed = dict(body)
    sealed["integrity"] = integrity
    return sealed


@dataclass
class VerificationResult:
    valid: bool
    checks: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "checks": self.checks,
            "errors": self.errors,
        }


def verify_report(
    report_path: str | Path,
    graph_path: str | Path | None = None,
    evidence_path: str | Path | None = None,
    policy_path: str | Path | None = None,
    baseline_path: str | Path | None = None,
    signing_key: bytes | None = None,
    require_signature: bool = False,
) -> VerificationResult:
    """Verify report integrity digest, optional HMAC signature, and pinned input hashes."""
    report = load_json_file(report_path, label="report")
    if not isinstance(report, dict):
        return VerificationResult(valid=False, errors=["report is not a JSON object"])

    checks: list[dict[str, Any]] = []
    errors: list[str] = []

    integrity = report.get("integrity")
    if not isinstance(integrity, dict) or not isinstance(integrity.get("report_sha256"), str):
        return VerificationResult(
            valid=False,
            errors=["report is missing required integrity.report_sha256 block"],
        )

    body = {k: v for k, v in report.items() if k != "integrity"}
    canonical = canonical_json_bytes(body)
    expected_sha = sha256_bytes(canonical)
    recorded_sha = integrity["report_sha256"]
    digest_ok = hmac.compare_digest(expected_sha, recorded_sha)
    checks.append(
        {
            "check": "report_sha256",
            "ok": digest_ok,
            "recorded": recorded_sha,
            "computed": expected_sha,
        }
    )
    if not digest_ok:
        errors.append(
            f"report payload hash mismatch: recorded={recorded_sha} computed={expected_sha}"
        )

    # Signature verification
    recorded_hmac = integrity.get("hmac_sha256")
    if require_signature and not recorded_hmac:
        checks.append({"check": "hmac_sha256", "ok": False, "detail": "signature required but absent"})
        errors.append("report is unsigned, but --require-signature was specified")
    elif recorded_hmac is not None:
        if signing_key is None:
            checks.append(
                {
                    "check": "hmac_sha256",
                    "ok": False,
                    "detail": "report is signed but no signing key was supplied",
                }
            )
            errors.append("report contains hmac_sha256, but no signing key was provided to verify it")
        else:
            computed_hmac = hmac.new(signing_key, canonical, hashlib.sha256).hexdigest()
            sig_ok = hmac.compare_digest(computed_hmac, str(recorded_hmac))
            checks.append(
                {
                    "check": "hmac_sha256",
                    "ok": sig_ok,
                    "recorded": str(recorded_hmac),
                    "computed": computed_hmac,
                }
            )
            if not sig_ok:
                errors.append("HMAC-SHA256 signature verification failed")
    elif signing_key is not None:
        checks.append(
            {
                "check": "hmac_sha256",
                "ok": False,
                "detail": "signing key supplied but report has no hmac_sha256",
            }
        )
        errors.append("signing key was provided, but report is not signed")

    # Input provenance file checks (when supplied)
    prov_inputs = (report.get("provenance") or {}).get("inputs") or {}
    file_specs = [
        ("graph", graph_path, "graph_sha256"),
        ("evidence", evidence_path, "evidence_sha256"),
        ("policy_file", policy_path, "policy_file_sha256"),
        ("baseline", baseline_path, "baseline_sha256"),
    ]
    for label, path, digest_key in file_specs:
        if path is None:
            continue
        recorded = prov_inputs.get(digest_key)
        computed = sha256_file(path)
        ok = isinstance(recorded, str) and hmac.compare_digest(recorded, computed)
        checks.append(
            {
                "check": f"input:{label}",
                "ok": ok,
                "recorded": recorded,
                "computed": computed,
            }
        )
        if not ok:
            errors.append(
                f"input {label} digest mismatch: recorded={recorded!r} computed={computed}"
            )

    return VerificationResult(valid=len(errors) == 0, checks=checks, errors=errors)
