# ADR 0004 — Evaluate every routing policy offline from one cached pass

- **Status:** Accepted
- **Date:** 2026-12-01
- **Deciders:** repo owner

## Context

The point of the project is a cost-vs-quality curve over many routing policies.
Running each policy against the API would cost one pass per policy and multiply
the free-tier spend. The comparison has to be affordable and reproducible.

## Options

1. **One pass per model, then replay policies offline.** Send each prompt once
   to the small model and once to the large model, cache both responses, and
   simulate any policy by choosing the cached answer.
2. **Run the live models per policy.** Honest but expensive: the free tier
   (200k tokens/day/model) cannot support many policies, and results would move
   as models change.
3. **Use a public leaderboard.** Not our prompts, not our models. Rejected.

## Decision

Option 1. `evaluation/runner.py` writes one cached response per prompt per model
(`evaluation/cache/*_responses.jsonl`). Graders score the cached text.
`evaluation/profile.py` and `evaluation/final_report.py` replay policies —
heuristics, a TF-IDF threshold sweep, a 70/30 holdout, and reweighted difficulty
mixes — over that cache. The only API calls are the initial pass and the chat
judge; the whole comparison costs zero extra calls.

## Consequences and cost

- **Cost:** bounded by one pass (400 prompts × 2 models) plus chat judging.
- **Reproducibility:** policies are a function of committed data, so the numbers
  are reproducible without the network.
- **Risk:** the cache is a snapshot. If a model changes, the cached answers no
  longer describe it. The cache keeps the model id and timestamp so this is
  visible; re-run the pass to refresh.
- **Risk:** "hard" is derived from the judge for chat and deterministic checks
  for math/code/reasoning, so label quality is capped by grader quality. The
  chat judge is not yet manually spot-checked — disclosed in the README.
