# Threat model

Scope: the evaluation pipeline (offline) and the live demo (Cloudflare Worker +
Pages). This is a free-tier research demo, not a product; the model is sized to
that, and every accepted risk is stated rather than hidden.

## Assets

- **Groq API key.** Gives access to the org's free quota. The only real secret.
- **Free-tier quota.** 200k tokens/day per model; draining it takes the demo
  down and affects the owner's other use of the key.
- **Integrity of published numbers.** The project's whole value is that the
  figures are real. A fabricated or silently-imputed number is the worst outcome.
- **The host machine** that runs the offline pipeline and the grader.
- **Visitors' inputs.** Treated as untrusted and potentially sensitive.

## Trust boundaries

1. **Browser → Worker.** Untrusted input; CORS-restricted, length-limited,
   rate-limited.
2. **Worker → Groq.** Egress carrying the key; key is a Worker secret, never in
   the bundle or the client.
3. **Worker → KV.** Shared mutable counters; eventually consistent.
4. **Host → Docker container.** Untrusted, model-generated code crosses into a
   network-less sandbox (ADR 0002).
5. **Repo → public GitHub.** Anything committed is public forever.

## Threats and mitigations

| # | Threat | Mitigation |
|---|---|---|
| T1 | **Secret leakage** — key in repo, bundle, or logs | `.env` git-ignored; `.env.example` documents the name only; key stored as a Worker secret; **gitleaks** pre-commit and in CI; the key is never echoed in responses or logs. |
| T2 | **Free-tier abuse / DoS** — one user drains the budget | Per-visitor cap (5/day) keyed by a hashed IP, global cap (120/day) with a 20% reserve, input length limit (1200 chars), output cap (512 tokens). |
| T3 | **Arbitrary code execution on the host** — hostile model snippet | Code is graded only inside `docker run --network=none --read-only --user=nobody` with CPU/memory/pids caps (ADR 0002). Never on the host. |
| T4 | **Prompt injection via the model's answer** — the demo only displays the answer, it never feeds it back into a tool or the classifier, so injection has no privileged action to reach. |
| T5 | **PII / sensitive input** | Privacy notice on every response and in the UI; prompts are not stored by the service; docs say not to submit sensitive data. Synthetic data only in the dataset (constraint 6). |
| T6 | **Counter drift (KV eventual consistency)** | Disclosed as approximate; the 20% reserve absorbs drift; exact counts deferred to Durable Objects (ADR 0003). |
| T7 | **Supply-chain** — a compromised dependency | Minimal dependency set; the Worker has no native deps and only bundles JSON; Python deps pinned in `requirements.txt`. |
| T8 | **Data fabrication** — a number that is not real | Every README figure traces to committed data (`graded_results.jsonl`, `cost_vs_quality.csv`, `final_report.json`) or a logged run; estimates are labelled; prices carry a read date. |
| T9 | **Benchmark contamination** | Disclosed as a limitation; GSM8K/MBPP/ARC prompts may appear in training data, so pass rates may be optimistic. |
| T10 | **Judge bias** | Chat rows are LLM-judged and not yet manually spot-checked; disclosed in the README and `final_report.json`. |
| T11 | **Unbounded spend if a paid path is added** | Hard constraint 1: free tiers only. No payment method is configured; a 429 degrades to the recorded-example fallback rather than erroring. |

## Accepted risks

- The demo's CORS policy is permissive so the Pages UI works from any origin;
  the API holds no user data, so the exposure is limited to quota, which is
  capped.
- Approximate budgets can, in a burst, admit slightly more than the cap. The
  reserve keeps this under the provider ceiling.
- The chat judge is not manually validated yet.

## Not in scope

- DoS at the Cloudflare edge (handled by Cloudflare).
- The security of Groq's own infrastructure.
