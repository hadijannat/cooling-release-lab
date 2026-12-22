"""The fixed release scenario is an executable specification for the deployment."""

import copy
import math
import unittest

from gate import decide, digest, infer, pack, predict, resolve
from pipeline import datasets, drift, measure, train
from server import REPORT, handle

BASE = {"wall_mm": "2.5", "alpha_mm2_s": "0.12"}
URL = "/v1/estimate?wall_mm=2.5&alpha_mm2_s=0.12"


class PolicyTests(unittest.TestCase):
    def test_scenario_rebuild(self):
        frozen = {k: v for k, v in REPORT.items() if k not in ("stable", "events")}
        self.assertEqual(train(), frozen)

    def test_holdout_has_no_shared_features(self):
        full, narrow, test, shift = datasets()

        def keys(data):
            return {row[:2] for row in data}

        self.assertTrue(keys(narrow) < keys(full))
        self.assertFalse(keys(test) & keys(full))
        self.assertFalse(keys(shift) & keys(full + test))

    def test_shift_alert_uses_features_only(self):
        _, _, test, shift = datasets()
        x, y = [[row[:2] for row in d] for d in (test, shift)]
        self.assertEqual(
            drift(y, x), {"baseline_share": 0.05, "observed_share": 0.4, "alert": True}
        )
        self.assertFalse(drift(x, x)["alert"])

    def test_aggregate_can_hide_the_regression(self):
        prior, candidate = [REPORT["models"][k]["metrics"] for k in ("v2", "v3")]
        self.assertLess(candidate["mae_s"], prior["mae_s"])
        self.assertGreater(candidate["thick_mae_s"], 6 * prior["thick_mae_s"])
        self.assertEqual(decide(candidate), ["thick_mae_s"])

    def test_registry_transitions(self):
        self.assertEqual(
            [x["active"] for x in REPORT["events"]], ["v1", "v2", "v2", "v1", "v2"]
        )
        self.assertEqual(
            [x["event"] for x in REPORT["events"]],
            ["promote", "promote", "reject", "rollback", "restore"],
        )

    def test_fail_closed(self):
        self.assertEqual(decide({}), ["mae_s", "thick_mae_s"])
        for x in (None, float("nan"), float("inf"), -0.01, "0.01", True, 0.401):
            self.assertEqual(decide({"mae_s": x, "thick_mae_s": 0.3}), ["mae_s"])

    def test_limits_are_inclusive(self):
        self.assertFalse(decide({"mae_s": 0.4, "thick_mae_s": 1.0}))

    def test_empty_slice_fails(self):
        with self.assertRaises(ValueError):
            measure([1.0], [(2, 0.15, 2.4)])

    def test_tampering_with_weights_is_detected(self):
        bad = copy.deepcopy(REPORT)
        bad["models"]["v2"]["model"]["coefficients"][0] += 0.1
        with self.assertRaises(ValueError):
            resolve(bad, "stable")

    def test_rejected_default_fails_closed(self):
        bad = copy.deepcopy(REPORT)
        bad["stable"] = "v3"
        bad["models"]["v3"]["failures"] = []
        with self.assertRaises(ValueError):
            resolve(bad, "stable")

    def test_default_and_pinned_model(self):
        self.assertEqual(infer(REPORT, BASE), infer(REPORT, dict(BASE, version="v2")))
        self.assertEqual(infer(REPORT, dict(BASE, version="v1"))["version"], "v1")

    def test_lineage(self):
        for record in REPORT["models"].values():
            model = record["model"]
            self.assertEqual(digest(pack(model)), record["model_sha256"])
            self.assertEqual(
                model["train_sha256"], REPORT["inputs"][model["data"]]["sha256"]
            )

    def test_domain_edges(self):
        for wall in ("1", "3.2", "4"):
            for alpha in (".09", ".16"):
                x = infer(REPORT, {"wall_mm": wall, "alpha_mm2_s": alpha})
                self.assertGreater(x["estimate_s"], 0)
                self.assertIs(x["thick_wall"], float(wall) > 3.2)

    def test_unknown_or_rejected_version(self):
        for version in ("v3", "v0", "", "alpha", "../../file"):
            self.assertEqual(handle(URL + "&version=" + version)[0], 400)

    def test_bad_arguments(self):
        for q in [
            "wall_mm=1",
            "wall_mm=nan",
            "alpha_mm2_s=0",
            "hello=world",
            "wall_mm=",
        ]:
            self.assertEqual(handle(URL + "&" + q)[0], 400)
        for h in ["nan", "inf", "0.999", "4.01", "", "abc"]:
            self.assertEqual(handle(URL.replace("2.5", h))[0], 400)
        self.assertEqual(handle("/v1/estimate")[0], 400)
        self.assertEqual(handle("/unknown")[0], 404)

    def test_nonzero_predictions_over_grid(self):
        for key in ("v1", "v2"):
            coefficients = resolve(REPORT, key)[1]["model"]["coefficients"]
            predictions = [
                predict(coefficients, i / 100, 0.12) for i in range(100, 401)
            ]
            self.assertTrue(all(x > 0 and math.isfinite(x) for x in predictions))
            self.assertEqual(predictions, sorted(predictions))


if __name__ == "__main__":
    unittest.main()
