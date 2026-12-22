# Cooling model release lab

[Open the live demo](https://cooling-release-lab.aeroshariati.chatgpt.site/) · [Inspect the release report](site/report.json) · [See the test runs](https://github.com/hadijannat/cooling-release-lab/actions/workflows/verify.yml)

[![Reproduce release](https://github.com/hadijannat/cooling-release-lab/actions/workflows/verify.yml/badge.svg)](https://github.com/hadijannat/cooling-release-lab/actions/workflows/verify.yml)

**Would you release a model with 40% lower average error?** In this synthetic example the answer is no. Version 3 loses coverage of thick walls. It wins on the overall mean but makes errors 6.3 times as large for the 50 thick-wall parts in a 1,000-part holdout.

Switch to **Shifted mix** in the demo. When thick walls account for 40% of requests, the problem becomes visible even in the overall mean. Then try the two approved releases and open the JSON response to see which model and training snapshot produced the prediction.

## Release decision

Mean absolute error in seconds. Smaller is better.

| Evaluation | v1 · fallback | v2 · stable | v3 · withheld | Example limit |
|---|---:|---:|---:|---:|
| Original holdout, all 1,000 | 0.353 | 0.179 | **0.107** | 0.400 |
| Original holdout, 50 over 3.2 mm | 0.798 | **0.304** | 1.912 | 1.000 |
| Shift replay, all 1,000 | 0.486 | **0.224** | 0.748 | Monitoring only |

The release rule requires both original holdout checks to pass. The shifted batch is diagnostic. The shift alert uses input counts only and fires above a 15 percentage point change. A second measurement joins labels to assess prediction error. These are replayed batches, with no customer traffic.

The experiment is intentionally small. It isolates a platform question by keeping the v2 and v3 feature sets identical and removing the 269 thick-wall rows from the refresh. Error budgets were chosen to illustrate the decision. There is no claim of validated physics, representative manufacturing data or an improvement to an industrial solver.

## Follow one release

1. [Generate and fit](pipeline.py) builds fixed-seed synthetic batches and fits polynomial regressions in NumPy. Each run records model, training, holdout and code digests.
2. [Check both error budgets](gate.py) rejects missing, nonfinite or over-limit metrics. A batch with no thick-wall examples cannot pass evaluation.
3. MLflow stores three numbered model versions with run IDs and JSON weights. The pipeline reads each artifact back, checks its digest, promotes v1 then v2, and leaves v2 active when v3 fails. The rollback drill moves the stable alias to v1 and restores v2.
4. [Export a read-only release](build_edge.py) bundles the checked manifest and web assets into a Cloudflare Worker. A separate [Docker service](server.py) implements the prediction contract in Python. Neither service can change the registry.
5. [Test the contract](tests/check_edge.mjs) compares 72 predictions and their provenance across Python and JavaScript. [GitHub Actions](.github/workflows/verify.yml) also rebuilds the registry, compares the full report byte for byte and probes a read-only container.

The MLflow alias controls the **export**. Updating it does not switch a running deployment. A new bundle must be built and rolled out. The benchmark records a registry rollback. It makes no claim of a live fleet rollback.

## Reproduce locally

Use Python 3.12 and Node.js 22. Start in a fresh checkout. Docker is optional for the final smoke test.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
python pipeline.py --out runs/first
cmp runs/first/report.json site/report.json
python -m unittest discover -s tests -v
python build_edge.py runs/worker.mjs
node tests/check_edge.mjs runs/worker.mjs
node edge/local.mjs runs/worker.mjs
```

Open [the local dashboard](http://127.0.0.1:8098/). Use a new directory for subsequent runs. MLflow stores machine-specific paths, timestamps and IDs in the local database. The portable report excludes these so that two clean runs can be compared. Its SHA-256 digest is `0f1bfdc63eca24fe03a36592e8868aa12d2964bf8c2d27d0a2e53564c65dabdc`.

The synthetic rule is `t = 0.17 h² / a × (1 + 0.25 × max(h − 3, 0)²)` with wall thickness h in mm and diffusivity a in mm²/s. The extra bend is invented to create a coverage problem. Training labels include 2% multiplicative Gaussian noise. Evaluation labels use the noiseless rule. The holdout and shift batches use different seeds. Every digest covers the sorted-key, compact JSON encoding in [gate.py](gate.py).

### Python container

```sh
docker build -t cooling-lab:local .
docker run --rm --read-only --cap-drop=ALL --security-opt=no-new-privileges -p 127.0.0.1:8080:8080 cooling-lab:local
```

In a second terminal run `python3 tests/smoke.py http://127.0.0.1:8080`. The intentionally small Python HTTP adapter is a loopback test target. The public demo uses a Worker.

### Read-only API

Try [a prediction](https://cooling-release-lab.aeroshariati.chatgpt.site/v1/estimate?wall_mm=3.6&alpha_mm2_s=0.12&version=stable) or [the release manifest](https://cooling-release-lab.aeroshariati.chatgpt.site/report.json).

| Parameter | Accepted values |
|---|---|
| `wall_mm` | 1.0–4.0 |
| `alpha_mm2_s` | 0.09–0.16 |
| `version` | `stable` (default), `v1`, `v2` |

`GET /v1/estimate` returns the resolved version, estimate, thickness group, model hash, training hash and synthetic flag. Unknown releases, v3 and invalid numeric inputs return HTTP 400. `GET /health` reports the active version. A model allowlist is a release control. A multi-tenant deployment would also require caller authentication, tenant-specific grants, service telemetry and a rollout linked to its own deployed revision.

## Scope and authorship

This is an AI-assisted engineering portfolio exercise built with Codex. The results are generated by the executable experiment and can be verified in the tests. All data are synthetic. No proprietary model, industrial part or customer data were used.
