"""A small, deterministic release policy shared by training and the read-only server."""

from __future__ import annotations

import hashlib
import json
import math

LIMITS = {"mae_s": 0.40, "thick_mae_s": 1.00}
THICK_MM = 3.2
SHIFT_ALERT = 0.15  # absolute change in thick-wall share
DOMAIN = {"wall_mm": (1.0, 4.0), "alpha_mm2_s": (0.09, 0.16)}


def pack(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def decide(metrics):
    """Reject missing, nonfinite or negative errors as well as over-budget results."""
    failed = []
    for k, limit in LIMITS.items():
        value = metrics.get(k)
        if (
            type(value) not in (float, int)
            or not math.isfinite(value)
            or not 0 <= value <= limit
        ):
            failed.append(k)
    return failed


def predict(coefficients, wall_mm, alpha_mm2_s):
    for k, x in (("wall_mm", wall_mm), ("alpha_mm2_s", alpha_mm2_s)):
        lo, hi = DOMAIN[k]
        if not math.isfinite(x) or not lo <= x <= hi:
            raise ValueError(f"{k} must be in [{lo}, {hi}]")
    return sum(c * wall_mm**i for i, c in enumerate(coefficients)) / alpha_mm2_s


def resolve(report, version):
    """Only registered, approved releases may be served. Recheck the exported manifest."""
    if version == "stable":
        version = report["stable"]
    record = report["models"].get(version)
    if record is None or record["failures"] or decide(record["metrics"]):
        raise ValueError("unavailable release")
    if digest(pack(record["model"])) != record["model_sha256"]:
        raise ValueError("artifact mismatch")
    return version, record


def infer(report, params):
    required = {"wall_mm", "alpha_mm2_s"}
    if not required <= params.keys() or params.keys() - required - {"version"}:
        raise ValueError("expected wall_mm, alpha_mm2_s and optional version")
    version, record = resolve(report, params.get("version", "stable"))
    h, a = (float(params[k]) for k in ("wall_mm", "alpha_mm2_s"))
    seconds = predict(record["model"]["coefficients"], h, a)
    return {
        "version": version,
        "estimate_s": round(seconds, 6),
        "thick_wall": h > THICK_MM,
        "model_sha256": record["model_sha256"],
        "train_sha256": record["model"]["train_sha256"],
        "synthetic": True,
    }
