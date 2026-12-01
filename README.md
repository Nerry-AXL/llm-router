# Intelligent Multi-Tier LLM Model Router

**Live demo:** [router UI](https://llm-router-46z.pages.dev) ·
[Worker API](https://llm-router.nerry-axl.workers.dev) ·
[`/health`](https://llm-router.nerry-axl.workers.dev/health) ·
[`/budget`](https://llm-router.nerry-axl.workers.dev/budget)

Routes each query to a small or a large model and reports what that is actually
worth. **Measured answer: on this prompt set, routing does not pay.** Sending
every query to the small model costs **45.8% of the always-large bill** and
retains **97.7% of its pass rate**; adding a router spends more for a pass-rate
difference the data cannot distinguish from noise.

## Architecture
```mermaid
flowchart LR
  A[Client] --> B[Cloudflare Worker]
  B --> C[TF-IDF + logreg<br/>plain JS, weights.json]
  C -->|easy| D[gpt-oss-20b]
  C -->|hard| E[gpt-oss-120b]
  D --> F[Groq API]
  E --> F
  F --> B
  B --> A
  B -. budget spent / Groq error .-> G[Recorded example]
```

The classifier is trained in Python (scikit-learn) and exported to
[worker/weights.json](worker/weights.json); inference runs in plain JS
([worker/classifier.js](worker/classifier.js)) inside the Worker's CPU budget.
[`train/parity_check.mjs`](train/parity_check.mjs) proves the JS reproduces the
Python probabilities to **max |js − python| = 1.36e-15** across all 400 prompts.

## Results

Measured on **all 400 prompts** (100 each math / code / reasoning / chat). Every
prompt was run through both models once; routing policies were then replayed
offline against the cache, so the comparison costs **no extra API calls**.
**15 of 400 prompts are hard** (small fails, large passes) — 3.75%, which is the
entire addressable range.

Sources: [graded_results.jsonl](evaluation/graded_results.jsonl),
[final_report.json](evaluation/final_report.json),
[cost_vs_quality.csv](evaluation/cost_vs_quality.csv),
[classifier_performance.json](evaluation/classifier_performance.json).

| Policy | Escalated to large | Pass rate | 95% interval | Retention vs always-large | Hard caught | USD / 1K queries | On Pareto frontier |
|---|---|---|---|---|---|---|---|
| always_small | 0.0% | 85.00% | 81.2–88.2% | 97.70% | 0 / 15 | $0.1943 | yes |
| always_large | 100% | 87.00% | 83.4–90.0% | 100% | 15 / 15 | $0.4242 | yes |
| heuristic_length (≥120 chars) | 25.0% | 85.25% | 81.4–88.4% | 97.99% | 2 / 15 | $0.2014 | yes |
| heuristic_keyword | 42.75% | 85.25% | 81.4–88.4% | 97.99% | 6 / 15 | $0.2973 | no |
| TF-IDF + logreg (t=0.50, out-of-fold) | 14.25% | 85.25% | 81.4–88.4% | 97.99% | 4 / 15 | $0.2563 | no |

Held-out 30% (120 rows), reported on its own per-1K basis and kept out of the
frontier above (a smaller subset is not row-for-row comparable):

| Policy | Escalated | Pass rate | 95% interval | Retention | Hard caught | USD / 1K |
|---|---|---|---|---|---|---|
| TF-IDF + logreg (t=0.50, 70/30 holdout) | 10.83% | 89.17% | 82.3–93.6% | 102.49% | 2 / 4 | $0.2459 |

**The router does not earn its complexity here.** `always_small` is the cheapest
point and is not detectably worse than anything else: every policy's 95%
interval overlaps the others. The classifier buys 0.3 points of pass rate over
`always_small` for 32% more money.

**The classifier is weak.** PR-AUC **0.1827** (5-fold out-of-fold) and **0.3291**
on the 70/30 holdout, against a **0.0375** base rate. It is better than chance
but far from a reliable difficulty detector.

**Why.** Only 15 of 400 prompts are hard. Routing can only pay back on hard
prompts, and there are too few to fit or validate against. The prompt set is
also too easy: the small model already solves 93/100 code, 95/100 reasoning and
60/100 math prompts.

### Saving by difficulty mix (offline replay)

The scored set is ~3.75% hard, so its own easy/hard ratio is not a realistic
workload. Each mix **reweights** the scored prompts so the hard fraction is
20 / 40 / 60%, then replays routing. `oracle` escalates exactly the hard
prompts — the ceiling no router can beat. These rows carry wide uncertainty;
that is disclosed, not hidden.

| Mix (easy/hard) | Router | Escalated | USD / 1K | Saving vs always-large | Retention |
|---|---|---|---|---|---|
| 80/20 | TF-IDF | 16.35% | $0.2937 | 37.3% | 84.5% |
| 80/20 | oracle | 20.00% | $0.2885 | 38.4% | 101.6% |
| 60/40 | TF-IDF | 18.93% | $0.3398 | 35.0% | 68.8% |
| 60/40 | oracle | 40.00% | $0.3878 | 25.8% | 101.2% |
| 40/60 | TF-IDF | 21.51% | $0.3859 | 33.1% | 53.9% |
| 40/60 | oracle | 60.00% | $0.4871 | 15.6% | 100.8% |

Read this honestly: as the workload gets harder, a **perfect** router's saving
falls (38% → 16%) because the large model is priced exactly 2× the small one, so
escalating everything on a hard-heavy mix approaches the always-large bill. The
TF-IDF router keeps a flat ~33–37% saving only because it under-escalates — and
its retention collapses to 54% when it does.

### Router overhead

| Metric | Value |
|---|---|
| Inference p50 | 0.0614 ms |
| Inference p95 | 0.1049 ms |
| Inference max (20,000 iterations) | 15.4493 ms |

Measured in Node v24.15.0 running [worker/classifier.js](worker/classifier.js)
over the 400 prompts ([worker/inference_latency.json](worker/inference_latency.json)).
Well inside the Workers 10 ms CPU limit; waiting on Groq does not count as CPU.

## Cost

Prices read **2026-11-30** and kept in [config.py](config.py) with their sources
and dates. The console is authoritative.

| Model | Input | Output | Source and date |
|---|---|---|---|
| openai/gpt-oss-20b | $0.075 / 1M tokens | $0.30 / 1M tokens | Groq public pricing, read 2026-11-30 (see config.py) |
| openai/gpt-oss-120b | $0.15 / 1M tokens | $0.60 / 1M tokens | Groq public pricing, read 2026-11-30 (see config.py) |

| Strategy | Cost per 1,000 queries | vs always-large |
|---|---|---|
| always_large | $0.4242 | — |
| always_small | $0.1943 | 45.8% |

Dollars are computed from measured token counts in `evaluation/cache/` at the
rates above. The price ratio is exactly **2.0**, so **no routing policy can save
more than 50%**, however accurately it classifies.

## Deploy

Requires Node and a free Cloudflare account. One command builds the classifier
artifacts and runs the parity gate; the Worker and Pages site deploy from the
same repo.

```bash
# 1. fit + export the classifier, then prove JS == Python before deploying
python train/export_weights.py
node train/parity_check.mjs          # must print PASS

# 2. create the budget KV namespace and copy its id into worker/wrangler.toml
npx wrangler kv namespace create ROUTER_KV

# 3. give the Worker a Groq key (stored by Cloudflare, never in the repo)
npx wrangler secret put GROQ_API_KEY

# 4. deploy the API, then the UI
npx wrangler deploy
npx wrangler pages deploy web --project-name llm-router
```

Set `ROUTER_API` in [web/app.js](web/app.js) to the deployed Worker URL. A local
path is one command: `docker compose up` (see [docker-compose.yml](docker-compose.yml)).

Deployed on the free plan on 2026-12-01:
Worker `https://llm-router.nerry-axl.workers.dev`, Pages
`https://llm-router-46z.pages.dev` (project `llm-router`, branch `main`).

## Decisions (ADRs)

- [0001 — Worker runs a plain-JS CPU classifier](docs/adr/0001-worker-cpu-classifier.md)
- [0002 — Container isolation for grading model-generated code](docs/adr/0002-container-isolation-for-code-grading.md)
- [0003 — Recorded-example fallback and approximate KV budgets](docs/adr/0003-recorded-examples-and-approximate-budgets.md)
- [0004 — Offline policy replay instead of live A/B routing](docs/adr/0004-offline-policy-replay.md)

## Security

See [docs/threat-model.md](docs/threat-model.md): assets, trust boundaries, and
threats T1–T11 (secret leakage, free-tier DoS, host RCE, prompt injection, PII,
KV drift, supply chain, fabrication, benchmark contamination, judge bias,
unbounded spend) with the accepted risks and what is out of scope. Secrets are
scanned with gitleaks ([.gitleaks.toml](.gitleaks.toml)) via pre-commit and CI;
only [.env.example](.env.example) is committed.

## Operations

See [docs/ops.md](docs/ops.md): what runs where, monitoring (`wrangler tail`,
`/budget`, 429 watch), the deploy runbook, rollback, secret rotation and budget
tuning, and the items still marked VERIFY.

## Demo guardrails

The live demo shows its evidence, has a graceful fallback for every failure and
budget state, shows a privacy notice, and enforces rate limits. It never shows a
raw error page.

- Reserve ~20% of the daily budget; global daily cap and a per-visitor cap (5/day).
- Input length limit (1,200 chars); no uploads; no account.
- Recorded-example fallback when the budget is spent or Groq errors/times out.
- Per-visitor budget keys are salted hashes of the connecting IP — raw IPs are
  never stored. KV counters are eventually consistent, so budgets are approximate.
- "Budget left today" indicator and a Results tab built from committed data.

## Limitations and failure modes

- **Only 15 of 400 prompts are hard.** That is the whole addressable range, and
  it is too few to fit or validate a classifier. Confidence intervals for every
  policy overlap.
- **The prompt set is too easy.** The small model already passes 93/100 code,
  95/100 reasoning and 60/100 math prompts, so always-small captures nearly all
  the saving and a router adds cost for no measurable gain.
- **The difficulty-mix rows reweight a handful of real hard prompts**, so their
  retention figures carry wide uncertainty.
- **Chat scores are LLM-judged** (qwen/qwen3.8-27b) without a manual spot-check,
  so they may carry judge bias.
- **Prices were not read from the Groq console.** They are third-party readings
  dated 2026-11-30, listed in `config.py`.
- **Benchmark contamination is possible.** GSM8K, MBPP and ARC prompts may
  appear in the models' training data, inflating both pass rates.
- The price ratio is exactly 2.0, so no router can exceed a 50% saving.
- Limited by the Groq free tier: 200K tokens/day per model.

## KEAL gates passed

See [docs/keal-gates.md](docs/keal-gates.md) — Discovery, Feasibility,
Development and Governance, each with an owner sign-off and an evidence link.

## Development Setup

**1. Install dependencies:**
```bash
bash setup.sh          # or: .\setup.ps1  (PowerShell)
```

**2. Set your Groq API key** (free key: https://console.groq.com/keys):
```bash
export GROQ_API_KEY=your_key_here
```

**3. Build the dataset, run both models, grade:**
```bash
cd datasets && python sample_datasets.py && cd ..
python evaluation/runner.py --model groq-20b
python evaluation/runner.py --model groq-120b
python evaluation/grade_deterministic.py     # code grading needs a Docker daemon
```

**4. Reproduce the numbers in this README:**
```bash
python train/export_weights.py
node train/parity_check.mjs
node train/bench_inference.mjs
python evaluation/final_report.py
```

See [evaluation/README.md](evaluation/README.md) for the full workflow.

### Project Status

**Current Phase:** P4 Validation & Baselines — complete. Result is negative and
reported as measured.

- [x] 1. Worker CPU test (feasibility)
- [x] 2. License check
- [x] 3. Sampling script
- [x] 4. Eval runner (rate-limited, cached, resumable)
- [x] 5. Graders (exact match, Docker-isolated unit tests, qwen judge)
- [x] 6. 20-prompt pilot + token-budget recompute
- [x] 7. Full run (400 prompts × 2 models, cached)
- [x] 8. Profile results
- [x] 9. Heuristic + TF-IDF offline eval
- [x] 10. Worker API + guardrails
- [x] 11. UI + Results tab

See [PROGRESS.md](PROGRESS.md) for the measured result history and
[PROJECT_PLAN.md](PROJECT_PLAN.md) for the original timeline.
