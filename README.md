# Intelligent Multi-Tier LLM Model Router

**Live demo:** (not built — see the measured result below)

Routes each query to a small or a large model and reports what that is actually
worth. **Measured answer: on this prompt set, routing does not pay. Sending
every query to the small model costs 45.6% of the always-large bill and retains
98.1% of its pass rate.**

## Architecture
```mermaid
flowchart LR
  A[Client] --> B[Cloudflare Worker]
  B --> C[TF-IDF Classifier]
  C -->|Easy| D[Small Model]
  C -->|Hard| E[Large Model]
  D --> F[Groq API]
  E --> F
  F --> B
  B --> A
```

## Results

Measured on 368 of 400 prompts (the rest are chat rows with no judge result).
Every prompt was run through both models once; routing policies were then
replayed offline against the cache, so the comparison costs no extra API calls.
Sources: [graded_results.jsonl](evaluation/graded_results.jsonl),
[cost_vs_quality.csv](evaluation/cost_vs_quality.csv),
[classifier_performance.json](evaluation/classifier_performance.json),
[pareto_curve.png](evaluation/pareto_curve.png).

| Policy | Escalated to large | Pass rate | 95% interval | Retention vs always-large | Hard caught | USD / 1K queries |
|---|---|---|---|---|---|---|
| always_small | 0% | 84.78% | 80.8–88.1% | 98.1% | 0 / 12 | $0.1712 |
| always_large | 100% | 86.41% | 82.5–89.5% | 100% | 12 / 12 | $0.3759 |
| heuristic_length | 27.2% | 85.05% | 81.1–88.3% | 98.4% | 2 / 12 | $0.1789 |
| heuristic_length_or_keyword | 65.8% | 85.60% | 81.6–89.1% | 99.1% | 8 / 12 | $0.2791 |
| TF-IDF + logistic regression | 10.1% | 84.51% | 80.5–87.9% | 97.8% | 2 / 12 | $0.2076 |

**The router does not earn its complexity here.** `always_large` is dominated —
`always_small` is roughly half the price and not detectably worse.

**The classifier does not work.** PR-AUC 0.0533 out-of-fold (5-fold stratified)
and 0.0346 on the 70/30 holdout, against a 0.0326 base rate.

**Why.** Only 12 of 368 prompts are hard (small fails, large passes), because
100 of the 400 prompts fall back to trivial synthetic items that both models
solve. The two baselines' confidence intervals overlap, so the data cannot
distinguish any policy from any other. See
[PROGRESS.md](PROGRESS.md#update-2026-11-30--grading-complete-honest-baselines-and-the-measured-conclusion).

## Cost

Prices read 2026-11-30 and kept in [config.py](config.py) with their sources.

| Model | Input | Output | Source and date |
|---|---|---|---|
| openai/gpt-oss-20b | $0.075 / 1M tokens | $0.30 / 1M tokens | Groq public pricing, read 2026-11-30 (see config.py) |
| openai/gpt-oss-120b | $0.15 / 1M tokens | $0.60 / 1M tokens | Groq public pricing, read 2026-11-30 (see config.py) |

| Strategy | Cost per 1,000 queries | vs always-large |
|---|---|---|
| always_large | $0.3759 | — |
| always_small | $0.1712 | 45.6% |

Dollars are computed from measured token counts in `evaluation/cache/` at the
rates above. The price ratio is exactly 2.0, so **no routing policy can save
more than 50%**, however accurately it classifies.

## Decisions (ADRs)
(Links to docs/adr/*.md will be added here)

## Security
(Link to docs/threat-model.md will be added here)

## Limitations and failure modes

- **Only 368 of 400 prompts are scored.** 32 chat prompts have no judge result.
- **Only 12 prompts are hard.** That is the whole addressable range, and it is
  too few to fit or validate a classifier. Confidence intervals for every policy
  overlap.
- **The prompt set is too easy.** 100 of 400 prompts fall back to trivial
  synthetic items that both models solve, so the dataset cannot show whether
  routing helps on a realistic difficulty mix.
- **Chat scores are LLM-judged** (qwen/qwen3.8-27b) and have not been manually
  spot-checked, so they may carry judge bias.
- **Prices were not read from the Groq console.** They are third-party readings
  dated 2026-11-30, listed in `config.py`. The console is authoritative.
- **Benchmark contamination is possible.** GSM8K, MBPP and ARC prompts may
  appear in the models' training data, which would inflate both pass rates.
- The price ratio is exactly 2.0, so no router can exceed a 50% saving.
- Limited by the Groq free tier: 200K tokens/day per model.
- Classifier inference must fit the Worker's 10 ms CPU limit if it is ever built.

## Operations
(Link to docs/ops.md will be added here)

## KEAL gates passed
(Link to docs/keal-gates.md will be added here)

## Development Setup

### Quick Start

**1. Install dependencies:**
```bash
# Bash
bash setup.sh

# PowerShell
.\setup.ps1
```

**2. Set Groq API key:**
```bash
# Get free API key from: https://console.groq.com/keys
export GROQ_API_KEY=your_key_here
```

**3. Generate evaluation dataset:**
```bash
cd datasets
python sample_datasets.py
```

**4. Run pilot evaluation:**
```bash
cd evaluation
python runner.py --model groq-20b --limit 20
```

See [evaluation/README.md](evaluation/README.md) for full evaluation workflow.

### Project Status

**Current Phase:** P4 Validation & Baselines (KEAL Framework) — baselines done,
result is negative.

- [x] Feasibility test (Worker CPU test PASSED: 0.011ms p95)
- [x] Dataset sampling infrastructure
- [x] Evaluation runner with rate limiting and caching
- [x] Baseline measurements (400 prompts x 2 models, cached)
- [x] Grading infrastructure (368/400 rows scored)
- [x] Heuristic + TF-IDF baselines, threshold sweep, Pareto curve
- [ ] Decide whether to rebuild the dataset for difficulty headroom
- [ ] Build Cloudflare Worker (not justified by the current result)
- [ ] Build demo UI (not justified by the current result)

See [PROGRESS.md](PROGRESS.md) for the measured result and
[PROJECT_PLAN.md](PROJECT_PLAN.md) for the original timeline.
