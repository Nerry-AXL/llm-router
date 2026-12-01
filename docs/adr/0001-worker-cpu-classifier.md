# ADR 0001 — Run the router as a Cloudflare Worker with a plain-JS classifier

- **Status:** Accepted
- **Date:** 2026-12-01
- **Deciders:** repo owner

## Context

The router has to make one cheap decision per request: small model or large
model. The classifier is TF-IDF + logistic regression, trained in Python over
400 prompts, and its features are the prompt text only. Where that decision runs
determines the whole deployment shape.

Constraints (CLAUDE.md): free tiers only, no native dependencies, no secrets in
the repo or bundles, and a demo that survives every failure state.

## Options

1. **Cloudflare Worker + plain-JS inference.** Train in Python, export the
   fitted vectorizer and coefficients to JSON, re-implement inference in JS.
   - Free plan: ~100k requests/day and a 10 ms CPU budget per request (network
     wait on Groq does not count against CPU).
2. **Python service (FastAPI/uvicorn) on a host.** Direct reuse of scikit-learn.
   - Needs a host and either costs money or sleeps; two runtimes to deploy.
3. **Third-party model host (e.g. Hugging Face Inference) for the classifier.**
   - Adds a paid-or-limited dependency and a second network hop per request.

## Decision

Option 1. The classifier is small enough to export as JSON and re-implement in
plain JS. `train/export_weights.py` writes `worker/weights.json` (vocabulary,
idf, coefficients, bias, threshold and the exact vectorizer settings);
`worker/classifier.js` reproduces the scikit-learn pipeline (strip accents,
lowercase, `\b\w\w+\b` tokens, uni+bi-grams, sublinear tf, smooth idf, L2 norm).

Parity is not assumed: `train/parity_check.mjs` feeds every prompt through both
implementations and fails if any probability differs by more than 1e-6 before a
deploy. `worker-cpu-test/` (task 1) already measured inference at ~0.005 ms mean
and 0.011 ms p95 on the old classifier; `train/bench_inference.mjs` re-measures
the shipped one and writes `worker/inference_latency.json`.

## Consequences and cost

- **Cost:** $0 on the Cloudflare free plan. No Python host to pay for or patch.
- **Risk:** the JS re-implementation can drift from Python. Mitigated by the
  parity check, which is a required pre-deploy gate.
- **Risk:** 10 ms CPU per request is a real ceiling. The measured p95 is far
  below it, so the margin is large.
- KV counters are eventually consistent, so demo budgets are approximate rather
  than exact (see ADR 0003).
