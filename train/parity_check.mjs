// Proves the JS classifier (worker/classifier.js) reproduces the Python
// scikit-learn model that train/export_weights.py fitted. It feeds every
// prompt in datasets/prompts.jsonl through both and fails if any probability
// differs by more than 1e-6. Run before any deploy:
//
//   node train/parity_check.mjs
//
// Exit code 0 = parity, 1 = drift. A non-zero exit means the JS and Python no
// longer agree and the Worker must not be trusted until it is fixed.

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

import { Classifier } from "../worker/classifier.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = join(HERE, "..");

const weights = JSON.parse(readFileSync(join(REPO, "worker", "weights.json"), "utf8"));
const pyProbs = JSON.parse(readFileSync(join(HERE, "python_probs.json"), "utf8"));
const prompts = readFileSync(join(REPO, "datasets", "prompts.jsonl"), "utf8")
  .split("\n")
  .filter((l) => l.trim())
  .map((l) => JSON.parse(l));

const classifier = new Classifier(weights);
const TOLERANCE = 1e-6;

let maxDiff = 0;
let worst = null;
let checked = 0;

for (const row of prompts) {
  const expected = pyProbs[row.id];
  if (expected === undefined) continue;
  const { probability } = classifier.predict(row.prompt);
  const diff = Math.abs(probability - expected);
  if (diff > maxDiff) {
    maxDiff = diff;
    worst = row.id;
  }
  checked += 1;
}

console.log(`checked ${checked} prompts, features=${weights.vocabulary.length}`);
console.log(`max |js - python| = ${maxDiff.toExponential(3)} (worst id: ${worst})`);

if (maxDiff > TOLERANCE) {
  console.error(`FAIL: parity drift above ${TOLERANCE}`);
  process.exit(1);
}
console.log("PASS: JS inference matches Python within tolerance");
