# KEAL gates — sign-offs and evidence

The KEAL framework (Koukoui Enterprise AI Lifecycle) has four gates. Each needs
a self sign-off backed by an evidence link. Evidence links point at files in this
repo; the commit that carries them is the Development gate's anchor. Figures in
`README.md` trace to committed data.

Repo: https://github.com/Nerry-AXL/llm-router

---

## Gate 1 — Discovery

**Question:** is there a problem worth solving, and is it framed with measurable
success criteria?

**Sign-off:** ✅ Owner self-sign-off, 2026-12-01.

| Item | Evidence |
|---|---|
| Problem framed: route to cheap vs strong model, keep quality, report honest numbers | [CLAUDE.md](../CLAUDE.md) |
| Success metrics pre-declared (retention ≥ 95%, Pareto curve, 80/20·60/40·40/60 mixes, overhead p50/p95, ablation) | [CLAUDE.md](../CLAUDE.md) §Success metrics |
| Model prices/limits centralised in config with read dates | [config.py](../config.py) |
| Explicit non-goal: "60–80% savings" rejected because the price ratio is 2.0 | [config.py](../config.py) |

**Outcome:** proceed.

---

## Gate 2 — Feasibility

**Question:** do the load-bearing assumptions hold before building on them?

**Sign-off:** ✅ Owner self-sign-off, 2026-12-01.

| Assumption | Test | Result | Evidence |
|---|---|---|---|
| Classifier fits the Worker CPU budget | Node micro-benchmark | PASS, p95 well under 10 ms | [worker-cpu-test/results.txt](../worker-cpu-test/results.txt) |
| JS inference can match Python | Parity check over 400 prompts | PASS within 1e-6 | [train/parity_check.mjs](../train/parity_check.mjs), [worker/inference_latency.json](../worker/inference_latency.json) |
| Provider can be queried on the free tier | Full 400×2 pass | Completed, cached | [evaluation/cache/](../evaluation/cache) (local; regenerate with [runner.py](../evaluation/runner.py)) |
| Untrusted code can be isolated | Docker sandbox | PASS, no network | [evaluation/grade_deterministic.py](../evaluation/grade_deterministic.py), [ADR 0002](adr/0002-container-isolation-for-code-grading.md) |
| Free-tier limits and prices | Dated readings in config | Recorded; console is authoritative | [config.py](../config.py) |

**Outcome:** proceed. Any item still marked **VERIFY** (Durable Objects free-plan,
current Worker limits) stays flagged in [docs/ops.md](ops.md).

---

## Gate 3 — Development

**Question:** is the system built, tested, and does it produce measured evidence?

**Sign-off:** ✅ Owner self-sign-off, 2026-12-01.

| Task (CLAUDE.md order) | Evidence |
|---|---|
| 1 Worker CPU test | [worker-cpu-test/](../worker-cpu-test) |
| 2 License check | [datasets/LICENSE.md](../datasets/LICENSE.md) |
| 3 Sampling script | [datasets/sample_datasets.py](../datasets/sample_datasets.py) |
| 4 Eval runner | [evaluation/runner.py](../evaluation/runner.py) |
| 5 Graders | [evaluation/grade.py](../evaluation/grade.py), [evaluation/grade_deterministic.py](../evaluation/grade_deterministic.py) |
| 6 Pilot + budget | [evaluation/cache/pilot_token_budget.json](../evaluation/cache) (local) |
| 7 Full run (400 × 2, cached) | [evaluation/runner.py](../evaluation/runner.py) |
| 8 Profile results | [evaluation/profile.py](../evaluation/profile.py), [evaluation/cost_vs_quality.csv](../evaluation/cost_vs_quality.csv) |
| 9 Heuristic + TF-IDF offline eval | [evaluation/final_report.py](../evaluation/final_report.py), [evaluation/classifier_performance.json](../evaluation/classifier_performance.json) |
| 10 Worker API + guardrails | [worker/index.js](../worker/index.js), [ADR 0001](adr/0001-worker-cpu-classifier.md), [ADR 0003](adr/0003-recorded-examples-and-approximate-budgets.md) |
| 11 UI + Results tab | [web/index.html](../web/index.html), [web/app.js](../web/app.js) |

| Measured result | Value | Evidence |
|---|---|---|
| Scored prompts | 400 / 400 (15 hard, small fails / large passes) | [evaluation/graded_results.jsonl](../evaluation/graded_results.jsonl) |
| Quality retention (always-small vs always-large) | 0.9770 at 45.8% of the cost | [evaluation/final_report.json](../evaluation/final_report.json) |
| Classifier PR-AUC vs base rate | 0.1827 out-of-fold / 0.3291 holdout vs 0.0375 base rate | [evaluation/final_report.json](../evaluation/final_report.json) |
| Inference overhead p50/p95 | 0.0614 ms / 0.1049 ms | [worker/inference_latency.json](../worker/inference_latency.json) |
| JS == Python parity | max abs diff 1.36e-15 over 400 prompts | [train/parity_check.mjs](../train/parity_check.mjs) |
| Deployed API | `https://llm-router.nerry-axl.workers.dev` | [docs/ops.md](ops.md#live-deployment-2026-12-01-free-plan) |
| Deployed UI | `https://llm-router-46z.pages.dev` | [web/](../web) |

**Outcome:** proceed. The measured result is that routing does not pay on this
prompt set; that is reported as the finding, not hidden.

---

## Gate 4 — Governance

**Question:** is it safe, operable, documented, and honestly published?

**Sign-off:** ✅ Owner self-sign-off, 2026-12-01.

| Item | Evidence |
|---|---|
| Threat model (assets, boundaries, T1–T11) | [docs/threat-model.md](threat-model.md) |
| Ops: monitoring, deploy, rollback, secrets, budget tuning | [docs/ops.md](ops.md) |
| No secrets in the repo; scan enforced | [.gitleaks.toml](../.gitleaks.toml), [.pre-commit-config.yaml](../.pre-commit-config.yaml), [.github/workflows/ci.yml](../.github/workflows/ci.yml), [.env.example](../.env.example) |
| Architecture decisions recorded (context/options/decision/cost) | [docs/adr/](adr) |
| Free-tier only; no payment method | [ADR 0001](adr/0001-worker-cpu-classifier.md), [config.py](../config.py) |
| Untrusted code never runs on the host | [ADR 0002](adr/0002-container-isolation-for-code-grading.md) |
| Demo privacy notice, rate limits, graceful fallback | [worker/index.js](../worker/index.js), [web/index.html](../web/index.html) |
| Results reproducible from committed data | [evaluation/final_report.py](../evaluation/final_report.py), [web/results.json](../web/results.json) |
| README marked Ready with live demo, results, cost, limitations | [README.md](../README.md) |

**Outcome:** shipped. Status in Notion set to **Shipped** with evidence URLs.

---

## Limitations carried forward (disclosed, not closed)

- 15 of 400 prompts are hard, so classifier metrics are noisy and every policy's
  confidence interval overlaps.
- Chat rows are LLM-judged and not manually spot-checked.
- Prices/limits are dated readings, not the Groq console.
- Benchmark contamination is possible.
- Budget counters are approximate (KV).
