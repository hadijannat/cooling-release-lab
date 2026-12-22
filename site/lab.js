"use strict";
const el = (id) => document.getElementById(id);
const text = (id, value) => {
  el(id).textContent = value;
};
const pct = (n) => Math.round(n * 100) + "%";
const sec = (n) => n.toFixed(3) + " s";
const selected = (key) =>
  document.querySelector('input[name="' + key + '"]:checked').value;
let report;
let lastRequest = 0;

function renderBatch() {
  const shifted = selected("set") === "shift";
  const batch = shifted ? "shift" : "holdout";
  const results = shifted ? "shift_metrics" : "metrics";
  const a = report.models.v2[results];
  const b = report.models.v3[results];
  const sample = report.inputs[batch];
  const share = sample.thick_rows / sample.rows;
  text(
    "mix",
    (shifted ? "Replayed input shift" : "Release holdout") +
      " · " +
      pct(share) +
      " thick-wall parts. " +
      (shifted
        ? "With labels, v3’s overall error now exceeds the limit."
        : "The aggregate passes, but the thick-wall error breaches the limit."),
  );
  text("all-count", sample.rows.toLocaleString("en-US") + " examples");
  text("tail-count", sample.thick_rows + " examples");
  function chart(id, key, scale) {
    const limit = report.limits[key];
    const slot = el(id);
    slot.replaceChildren();
    const rows = [
      ["v2 · Stable", a[key]],
      ["v3 · Candidate", b[key]],
    ];
    for (const [label, value] of rows) {
      const row = document.createElement("div");
      row.className = "barline";
      const name = document.createElement("span");
      name.className = "name";
      name.textContent = label;
      const track = document.createElement("span");
      track.className = "track";
      track.setAttribute("aria-hidden", "true");
      const bar = document.createElement("b");
      bar.className =
        value > limit ? "bad" : label.startsWith("v3") ? "new" : "";
      bar.style.width = (100 * value) / scale + "%";
      const mark = document.createElement("i");
      mark.style.left = (100 * limit) / scale + "%";
      track.append(bar, mark);
      const n = document.createElement("span");
      n.className = "n" + (value > limit ? " badtext" : "");
      n.textContent = sec(value);
      row.append(name, track, n);
      slot.append(row);
    }
    const p = document.createElement("p");
    p.className = b[key] > limit ? "badtext" : "";
    p.textContent =
      "Limit " + sec(limit) + " · v3 " + (b[key] > limit ? "fails" : "passes");
    slot.append(p);
  }
  chart("all", "mae_s", 0.85);
  chart("tail", "thick_mae_s", 2.1);
}

async function serve() {
  const n = ++lastRequest;
  const h = Number(el("wall").value);
  const a = Number(el("alpha").value);
  text("wall-val", h.toFixed(2) + " mm");
  text("alpha-val", a.toFixed(3) + " mm²/s");
  const url = new URL("v1/estimate", location.href);
  url.search = new URLSearchParams({
    wall_mm: h,
    alpha_mm2_s: a,
    version: selected("model"),
  });
  el("query").href = url.href;
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error("inference failed");
    const data = await response.json();
    if (n !== lastRequest) return;
    text("result", sec(data.estimate_s));
    text(
      "info",
      data.version + (data.thick_wall ? " · Thick wall" : " · Standard wall"),
    );
    text(
      "trace",
      "Model " +
        data.model_sha256.slice(0, 12) +
        " · Data " +
        data.train_sha256.slice(0, 12),
    );
    text("query", "View prediction JSON");
  } catch {
    if (n !== lastRequest) return;
    text("result", "Unavailable");
    text("info", "Try again or check the service status.");
    text("trace", "");
  }
}

async function load() {
  const response = await fetch("report.json");
  if (!response.ok) throw new Error("Report failed");
  report = await response.json();
  const a = report.models.v2.metrics;
  const b = report.models.v3.metrics;
  text("gain", pct(1 - b.mae_s / a.mae_s) + " lower");
  text(
    "story",
    "Version 3 looks better across the holdout. For thick-wall parts, its error is " +
      (b.thick_mae_s / a.thick_mae_s).toFixed(1) +
      " times as high. The release check keeps version 2 active.",
  );
  text("decision", "Keep v2 · Hold v3");
  text(
    "missing",
    "Both models use the same cubic features. The refresh removed " +
      (report.inputs.full.rows - report.inputs.narrow.rows) +
      " training cases above 3.2 mm. Comparing dataset hashes and thickness counts exposes the missing range.",
  );
  text(
    "monitor",
    "The share of thick walls rises from " +
      pct(report.shift.baseline_share) +
      " to " +
      pct(report.shift.observed_share) +
      ". That triggers a review. Only after labels arrive can we measure the change in error. Switch batches to compare.",
  );
  for (const item of report.events) {
    const li = document.createElement("li");
    if (item.event === "reject") li.className = "rejected";
    li.textContent =
      item.event.charAt(0).toUpperCase() +
      item.event.slice(1) +
      " " +
      item.version;
    const small = document.createElement("small");
    small.textContent = "Stable " + item.active;
    li.append(small);
    el("events").append(li);
  }
  renderBatch();
  el("batch").addEventListener("change", renderBatch);
  el("models").addEventListener("change", serve);
  let timer;
  for (const k of ["wall", "alpha"])
    el(k).addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(serve, 100);
    });
  await serve();
}
load().catch(() =>
  text("story", "Unable to load the report. Try refreshing this page."),
);
