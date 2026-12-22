// The offline Python build supplies REPORT, HTML, CSS and JS as immutable constants.
// No writes or external calls. Only aggregate metrics, model coefficients and digests.
function response(body, code = 200, mime = "application/json") {
  return new Response(
    mime === "application/json" ? JSON.stringify(body) : body,
    {
      status: code,
      headers: {
        "Content-Type": mime + "; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy":
          "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        "Referrer-Policy": "no-referrer",
        "X-Robots-Tag": "noindex",
      },
    },
  );
}

function estimate(params) {
  const keys = [...params.keys()];
  const number = (key) => {
    const raw = params.get(key);
    return raw && /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(raw)
      ? Number(raw)
      : NaN;
  };
  const h = number("wall_mm");
  const a = number("alpha_mm2_s");
  const alias = params.get("version") ?? "stable";
  const version = alias === "stable" ? REPORT.stable : alias;
  const release =
    Object.hasOwn(REPORT.models, version) && REPORT.models[version];
  const valid =
    release &&
    !release.failures.length &&
    Object.entries(REPORT.limits).every(([k, limit]) => {
      const x = release.metrics[k];
      return Number.isFinite(x) && x >= 0 && x <= limit;
    });
  if (
    !valid ||
    !(h >= 1 && h <= 4 && a >= 0.09 && a <= 0.16) ||
    keys.length !== new Set(keys).size ||
    keys.some((key) => !["wall_mm", "alpha_mm2_s", "version"].includes(key))
  ) {
    return response({ error: "invalid inputs or unavailable model" }, 400);
  }
  const t =
    release.model.coefficients.reduce((s, c, i) => s + c * h ** i, 0) / a;
  return response({
    version,
    estimate_s: Number(t.toFixed(6)),
    thick_wall: h > REPORT.wall_split_mm,
    model_sha256: release.model_sha256,
    train_sha256: release.model.train_sha256,
    synthetic: true,
  });
}

export default {
  async fetch(request) {
    if (request.method !== "GET") return response({ error: "read only" }, 405);
    const url = new URL(request.url);
    switch (url.pathname) {
      case "/":
      case "/index.html":
        return response(HTML, 200, "text/html");
      case "/lab.css":
        return response(CSS, 200, "text/css");
      case "/lab.js":
        return response(JS, 200, "application/javascript");
      case "/report.json":
        return response(REPORT);
      case "/health":
        return response({ ok: true, stable: REPORT.stable });
      case "/v1/estimate":
        return estimate(url.searchParams);
      default:
        return response({ error: "unknown path" }, 404);
    }
  },
};
