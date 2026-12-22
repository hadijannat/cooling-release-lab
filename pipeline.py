"""Rebuild three releases in an isolated MLflow registry and export an audit report."""

from __future__ import annotations

import argparse
import logging
import os
import random
from pathlib import Path
from statistics import fmean

os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"
os.environ["MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR"] = "false"
import mlflow
import numpy as np
from mlflow import MlflowClient

from gate import LIMITS, SHIFT_ALERT, THICK_MM, decide, digest, pack, predict

ROOT = Path(__file__).resolve().parent
REGISTRY = "synthetic-cooling"
SEED = 241


def generate(count, lo, hi, seed, noise=0.0):
    """Toy label rule. The nonlinear tail is intentional. No measured part data."""
    rng = random.Random(seed)
    rows = []
    for _ in range(count):
        h = round(rng.uniform(lo, hi), 6)
        a = round(rng.uniform(0.09, 0.16), 7)
        t = 0.17 * h**2 / a * (1 + 0.25 * max(h - 3, 0) ** 2)
        rows.append((h, a, round(t * (1 + noise * rng.gauss(0, 1)), 7)))
    return rows


def datasets():
    full = generate(1000, 1, 4, SEED, 0.02)
    narrow = [row for row in full if row[0] <= THICK_MM]
    test = generate(950, 1, THICK_MM, 41) + generate(50, THICK_MM, 4, 42)
    shift = generate(600, 1, THICK_MM, 43) + generate(400, THICK_MM, 4, 44)
    return full, narrow, test, shift


def fit(rows, degree):
    features = [[h**i / a for i in range(degree + 1)] for h, a, _ in rows]
    weights = np.linalg.lstsq(features, [v for _, _, v in rows], rcond=None)[0]
    return [round(float(x), 9) for x in weights]


def measure(weights, rows):
    pairs = [(h, abs(t - predict(weights, h, a))) for h, a, t in rows]
    tail = [e for h, e in pairs if h > THICK_MM]
    if not tail:
        raise ValueError("cannot approve without thick-wall observations")
    return {
        "mae_s": round(fmean(e for _, e in pairs), 6),
        "thick_mae_s": round(fmean(tail), 6),
    }


def drift(rows, baseline):
    def share(batch):
        return sum(h > THICK_MM for h, _ in batch) / len(batch)

    a, b = share(baseline), share(rows)
    return {"baseline_share": a, "observed_share": b, "alert": abs(b - a) > SHIFT_ALERT}


def describe(rows):
    return {
        "rows": len(rows),
        "thick_rows": sum(h > THICK_MM for h, _, _ in rows),
        "sha256": digest(pack(rows)),
    }


def train():
    full, narrow, test, shift = datasets()
    code = {
        x: digest((ROOT / x).read_bytes())
        for x in ("gate.py", "pipeline.py", "requirements.txt")
    }
    result = {
        "inputs": {
            name: describe(rows)
            for name, rows in zip(
                ("full", "narrow", "holdout", "shift"), (full, narrow, test, shift)
            )
        },
        "limits": LIMITS,
        "wall_split_mm": THICK_MM,
        "alert_delta": SHIFT_ALERT,
        "shift": drift([row[:2] for row in shift], [row[:2] for row in test]),
        "source": code,
        "models": {},
    }
    for key, data, degree in (
        ("v1", "full", 2),
        ("v2", "full", 3),
        ("v3", "narrow", 3),
    ):
        rows = full if data == "full" else narrow
        w = fit(rows, degree)
        model = {
            "coefficients": w,
            "train_sha256": result["inputs"][data]["sha256"],
            "degree": degree,
            "data": data,
        }
        metrics = measure(w, test)
        result["models"][key] = {
            "model": model,
            "model_sha256": digest(pack(model)),
            "metrics": metrics,
            "failures": decide(metrics),
            "shift_metrics": measure(w, shift),
        }
    return result


def register(report, dest):
    """Start a clean registry on each run. Keep machine-specific IDs out of the web report."""
    dest.mkdir(parents=True, exist_ok=False)
    uri = "sqlite:///" + str((dest / "registry.db").resolve())
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)
    client = MlflowClient(tracking_uri=uri, registry_uri=uri)
    exp = client.create_experiment(
        "cooling-release", artifact_location=(dest / "runs").resolve().as_uri()
    )
    client.create_registered_model(REGISTRY)
    events = []
    versions = {}

    def current():
        aliases = client.get_registered_model(REGISTRY).aliases
        if not aliases.get("stable"):
            return None
        return "v" + str(client.get_model_version_by_alias(REGISTRY, "stable").version)

    def promote(key, reason):
        item = report["models"][key]
        if item["failures"] or decide(item["metrics"]):
            raise ValueError("release failed policy")
        client.set_registered_model_alias(REGISTRY, "stable", versions[key])
        if current() != key:
            raise RuntimeError("unexpected registry alias")
        events.append({"event": reason, "version": key, "active": current()})

    for key, item in report["models"].items():
        model = item["model"]
        with mlflow.start_run(experiment_id=exp, run_name=key) as run:
            mlflow.log_params(
                {
                    "degree": model["degree"],
                    "train_sha256": model["train_sha256"],
                    "test_sha256": report["inputs"]["holdout"]["sha256"],
                    "pipeline_sha256": report["source"]["pipeline.py"],
                    "model_sha256": item["model_sha256"],
                    "seed": SEED,
                }
            )
            mlflow.log_metrics(item["metrics"])
            mlflow.set_tag("decision", "reject" if item["failures"] else "pass")
            mlflow.log_text(pack(model).decode(), "model/weights.json")
            mlflow.log_dict(report["source"], "versions.json")
            version = client.create_model_version(
                REGISTRY, mlflow.get_artifact_uri("model"), run_id=run.info.run_id
            )
            versions[key] = str(version.version)
            uri = client.get_model_version_download_uri(REGISTRY, versions[key])
            file = (
                Path(mlflow.artifacts.download_artifacts(artifact_uri=uri))
                / "weights.json"
            )
            if digest(file.read_bytes()) != item["model_sha256"]:
                raise RuntimeError("registry artifact readback failed")
            if key != "v" + versions[key]:
                raise RuntimeError("unexpected registry version")
        if item["failures"]:
            events.append({"event": "reject", "version": key, "active": current()})
        else:
            promote(key, "promote")
    if current() != "v2":
        raise RuntimeError("unexpected default after release replay")
    promote("v1", "rollback")
    promote("v2", "restore")
    report.update(stable=current(), events=events)
    (dest / "report.json").write_bytes(pack(report) + b"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, required=True, help="new directory for this run"
    )
    args = parser.parse_args()
    logging.getLogger("mlflow").setLevel(logging.WARNING)
    report = train()
    register(report, args.out)
    for k, v in report["models"].items():
        print(k, v["metrics"], v["failures"] or "pass", "shift", v["shift_metrics"])
    print(
        "stable",
        report["stable"],
        "report",
        digest((args.out / "report.json").read_bytes()),
    )


if __name__ == "__main__":
    main()
