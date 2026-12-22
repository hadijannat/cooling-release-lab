import { strict as assert } from "node:assert";
import { pathToFileURL } from "node:url";
import { execFileSync } from "node:child_process";
const { default: worker } = await import(pathToFileURL(process.argv[2]));
const send = async (path, method = "GET") =>
  worker.fetch(new Request("https://example.test" + path, { method }));
const paths = [];
for (const version of ["stable", "v1", "v2"]) {
  for (const h of [1, 1.1, 2, 2.5, 3.2, 3.21, 3.6, 4]) {
    for (const a of [0.09, 0.12, 0.16])
      paths.push(
        "/v1/estimate?wall_mm=" +
          h +
          "&alpha_mm2_s=" +
          a +
          "&version=" +
          version,
      );
  }
}
const ref = JSON.parse(
  execFileSync(
    process.env.PYTHON || "python3",
    [
      "-c",
      "import json,sys; from server import handle; print(json.dumps([handle(x)[1] for x in json.load(sys.stdin)]))",
    ],
    { input: JSON.stringify(paths), encoding: "utf8" },
  ),
);
for (const [i, path] of paths.entries()) {
  const r = await send(path);
  assert.equal(r.status, 200);
  const data = await r.json();
  assert.ok(Math.abs(data.estimate_s - ref[i].estimate_s) < 0.0000011);
  assert.deepEqual({ ...data, estimate_s: 0 }, { ...ref[i], estimate_s: 0 });
}
for (const path of ["/", "/health", "/lab.js", "/lab.css", "/report.json"])
  assert.equal((await send(path)).status, 200);
for (const query of [
  "version=v3",
  "version=constructor",
  "version=__proto__",
  "version=bad",
  "wall_mm=2",
  "foo=yes",
]) {
  assert.equal(
    (await send("/v1/estimate?wall_mm=2&alpha_mm2_s=.1&" + query)).status,
    400,
  );
}
assert.equal((await send("/v1/estimate", "POST")).status, 405);
assert.equal((await send("/other")).status, 404);
console.log(
  paths.length +
    " predictions matched Python within 1.1 microseconds of predicted cooling time. Route checks passed.",
);
