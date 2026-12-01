# ADR 0003 — Demo budgets are approximate and fall back to recorded examples

- **Status:** Accepted
- **Date:** 2026-12-01
- **Deciders:** repo owner

## Context

The live demo spends a free Groq tier (200k tokens/day per model). It must never
show a raw error page, must cap per-visitor and global usage, and must keep ~20%
of the daily budget in reserve (CLAUDE.md demo guardrails). Counting requests
accurately needs shared mutable state.

## Options

1. **Cloudflare KV counters.** Read-modify-write on each request. KV is
   eventually consistent, so two concurrent requests can both read the same
   count and both write back the same successor — undercounting. Cheap and free.
2. **Durable Objects.** Strongly consistent counters, but availability and
   pricing on the free plan are a **VERIFY** item. More moving parts.
3. **No counter (rely on provider 429s).** Simplest, but a single visitor could
   drain the shared budget and the demo would surprise users with errors.

## Decision

Option 1 for the counters, plus a deterministic fallback. The Worker keeps
`budget:global:<date>` and `budget:visitor:<sha256(ip)>:<date>` in KV, caps
global at `150 × (1 − 0.2) = 120` queries and per-visitor at 5. When a cap is
hit, or when Groq errors or times out, the Worker returns a **recorded example**
from `worker/fallback_examples.json` (chosen deterministically from the prompt)
with a `routed_to: "recorded-example"` field and the reason. The UI renders that
as a normal answer with a clear badge, never as an error.

Approximate counting is disclosed in the API responses (`approximate: true`) and
in the README, rather than presented as exact.

## Consequences and cost

- **Cost:** $0 on the free plan.
- **Accuracy:** counts are approximate under concurrency. The 20% reserve
  absorbs the drift, so the demo should not exceed the provider ceiling.
- **UX:** no failure state shows a raw error; every path returns an answer.
- If exact budgets are needed later, swap KV for Durable Objects after verifying
  free-plan availability (the option that was deliberately deferred).
