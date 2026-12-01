// Measures the router's inference overhead (the classifier predict call) and
// writes worker/inference_latency.json. This is the "router overhead p50/p95"
// success metric. It measures the plain-JS classifier only — the same code the
// Worker runs — not the Groq round-trip, which is dominated by the network.
//
//   node train/bench_inference.mjs

import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { performance } from "node:perf_hooks";

import { Classifier } from "../worker/classifier.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = join(HERE, "..");

const weights = JSON.parse(readFileSync(join(REPO, "worker", "weights.json"), "utf8"));
const prompts = readFileSync(join(REPO, "datasets", "prompts.jsonl"), "utf8")
  .split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l));

const classifier = new Classifier(weights);
const REPS = 50;

function percentile(sorted, q) {
  const pos = (sorted.length - 1) * q;
  const base = Math.floor(pos);
  const rest = pos - base;
  if (sorted[base + 1] !== undefined) {
    return sorted[base] + rest * (sorted[base + 1] - sorted[base]);
  }
  return sorted[base];
}

// Warm up the JIT.
for (let i = 0; i < 200; i++) classifier.predict(prompts[i % prompts.length].prompt);

const samples = [];
for (let r = 0; r < REPS; r++) {
  for (const row of prompts) {
    const t0 = performance.now();
    classifier.predict(row.prompt);
    samples.push(performance.now() - t0);
  }
}
samples.sort((a, b) => a - b);

const summary = {
  iterations: samples.length,
  reps: REPS,
  prompts: prompts.length,
  features: weights.vocabulary.length,
  p50_ms: Number(percentile(samples, 0.5).toFixed(5)),
  p95_ms: Number(percentile(samples, 0.95).toFixed(5)),
  max_ms: Number(samples[samples.length - 1].toFixed(5)),
  mean_ms: Number((samples.reduce((a, b) => a + b, 0) / samples.length).toFixed(5)),
  runtime: `node ${process.version}`,
  measured_at: new Date().toISOString(),
};

writeFileSync(join(REPO, "worker", "inference_latency.json"), JSON.stringify(summary, null, 2));
console.log(JSON.stringify(summary, null, 2));
