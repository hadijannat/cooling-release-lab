"""Bundle the immutable report, HTML and Worker logic without a JavaScript toolchain."""

import argparse
import json
from pathlib import Path

from gate import digest, pack, resolve

root = Path(__file__).resolve().parent
static = root / "site"


def build():
    report = json.loads((static / "report.json").read_bytes())
    for name in ("v1", "v2", "stable"):
        resolve(report, name)
    for name, value in report["source"].items():
        if digest((root / name).read_bytes()) != value:
            raise RuntimeError(f"Stale report for {name}")
    variables = {
        "REPORT": report,
        "HTML": (static / "index.html").read_text(),
        "CSS": (static / "lab.css").read_text(),
        "JS": (static / "lab.js").read_text(),
    }
    constants = "".join(
        f"const {name} = {pack(value).decode()};\n" for name, value in variables.items()
    )
    return constants + (root / "edge" / "service.mjs").read_text()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    path = parser.parse_args().out
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build())
