"""Probe the read-only example endpoint against the committed release manifest."""

import json
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


def probe(base):
    def get(path):
        with urlopen(base.rstrip("/") + path, timeout=8) as response:
            return json.load(response)

    for _ in range(10):
        try:
            status = get("/health")
            break
        except (URLError, ConnectionError):
            time.sleep(0.3)
    else:
        raise RuntimeError("service unreachable")
    assert status == {"ok": True, "stable": "v2"}
    report = json.loads(
        (Path(__file__).resolve().parents[1] / "site/report.json").read_bytes()
    )
    for version in ("stable", "v1", "v2", "v3", "unknown"):
        try:
            data = get("/v1/estimate?wall_mm=3.6&alpha_mm2_s=0.12&version=" + version)
        except HTTPError as exc:
            assert exc.code == 400 and version in ("v3", "unknown")
            print(version, "refused", exc.code)
            continue
        assert version in ("stable", "v1", "v2")
        expected = "v2" if version == "stable" else version
        assert data["version"] == expected
        assert data["model_sha256"] == report["models"][expected]["model_sha256"]
        assert data["synthetic"] and data["thick_wall"]
        assert (
            abs(data["estimate_s"] - {"v1": 20.451567, "v2": 20.308976}[expected])
            < 0.000002
        )
        print(version, "served", data["version"], data["estimate_s"])


if __name__ == "__main__":
    probe(sys.argv[1])
