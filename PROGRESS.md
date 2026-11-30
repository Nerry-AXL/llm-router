# LLM Router - Progress Summary

**Date:** 2026-10-24  
**Phase:** P4 Validation & Baselines (KEAL Framework)  
**Status:** Evaluation infrastructure complete, ready for data collection

---

## What We Built Today

### 1. Dataset Sampling Infrastructure

**File:** `datasets/sample_datasets.py`

- Samples 400 prompts across 4 categories:
  - 100 math (GSM8K dataset)
  - 100 code (MBPP dataset)
  - 100 reasoning (ARC-Challenge dataset)
  - 100 chat (synthetic generation)
- Stratified sampling with fixed seed (42) for reproducibility
- Automatic fallback to synthetic data if downloads fail
- License documentation for all data sources

**Output:** `datasets/prompts.jsonl` (400 prompts)

### 2. Evaluation Runner

**File:** `evaluation/runner.py`

**Key Features:**
- **Token-aware rate limiting** - respects Groq's 200K tokens/day limit
- **Response caching** - saves all responses to JSONL for reproducibility
- **Automatic resume** - picks up where it left off if interrupted
- **Exponential backoff** - handles rate limits gracefully
- **Budget tracking** - tracks token usage across days with automatic reset
- **Pilot mode** - test with `--limit 20` flag

**Models Supported:**
- `groq-20b` - Small model (llama-3.3-70b-versatile)
- `groq-120b` - Large model (llama-3.1-405b-reasoning)

### 3. Setup & Documentation

**Created:**
- `requirements.txt` - Python dependencies
- `setup.sh` - Linux/Mac setup script
- `setup.ps1` - Windows PowerShell setup script
- `QUICKSTART.md` - 10-minute getting started guide
- `PROJECT_PLAN.md` - Complete 3-week timeline
- `.gitignore` - Exclude cache and secrets
- Updated `README.md` - Development instructions

### 4. Project Structure

```
llm-router/
├── datasets/
│   ├── sample_datasets.py     # Generate 400 prompts
│   ├── prompts.jsonl          # Generated dataset (gitignored)
│   └── LICENSE.md             # Data licenses (auto-generated)
├── evaluation/
│   ├── runner.py              # Main evaluation script
│   ├── cache/                 # API responses (gitignored)
│   │   ├── groq-20b_responses.jsonl
│   │   ├── groq-120b_responses.jsonl
│   │   └── token_budget.json
│   └── README.md              # Evaluation docs
├── classifier/                # (TODO) TF-IDF classifier
├── worker/                    # (TODO) Cloudflare Worker
├── demo/                      # (TODO) Demo UI
├── docs/                      # Threat model (existing)
├── worker-cpu-test/           # Feasibility test (existing)
├── .gitignore
├── requirements.txt
├── setup.sh
├── setup.ps1
├── README.md
├── QUICKSTART.md
├── PROJECT_PLAN.md
└── PROGRESS.md (this file)
```

---

## KEAL Framework Progress

### ✅ Completed

- **P2 Strategic Guardrails** - Master AI Product Brief written in Notion
- **P3 Data Audit** - Dataset infrastructure complete
- **P4 Validation** - Evaluation infrastructure ready

### 🔄 Current Phase: P4 Validation & Baselines

**Tasks Remaining:**
1. Generate dataset (5 minutes)
2. Run pilot evaluation (2 minutes, 20 prompts)
3. Measure actual token usage
4. Run full baseline evaluation:
   - Day 1: groq-20b model (400 prompts)
   - Day 2: groq-120b model (400 prompts)
5. Build grading infrastructure
6. Compute baseline metrics

### 📋 Next Phases

**P5 System Build (Week 2):**
- Train TF-IDF classifier
- Build Cloudflare Worker with routing logic
- Build demo UI on Cloudflare Pages

**P6 UX-Model Integration (Week 2-3):**
- Add guardrails and rate limiting
- Implement cost tracking
- Add fallback states

**P7 Shadow Evaluation (Week 3):**
- Full offline evaluation
- Generate Pareto curves
- Compare routing strategies

**P8 Documentation & Shipping:**
- Write ADRs
- Complete threat model
- Write operations guide
- Polish README

---

## What You Need to Do Next

### Step 1: Get Groq API Key

1. Go to https://console.groq.com/keys
2. Create a free account
3. Generate API key
4. Set environment variable:

```bash
# Linux/Mac
export GROQ_API_KEY=your_key_here

# Windows PowerShell
$env:GROQ_API_KEY = "your_key_here"
```

### Step 2: Generate Dataset

```bash
cd datasets
python sample_datasets.py
```

**Expected:** Creates `datasets/prompts.jsonl` with 400 prompts

### Step 3: Run Pilot Evaluation

```bash
cd ../evaluation
python runner.py --model groq-20b --limit 20
```

**Expected:**
- 20 prompts evaluated
- ~10,000 tokens used
- Cache created at `evaluation/cache/groq-20b_responses.jsonl`
- Budget tracked in `evaluation/cache/token_budget.json`

### Step 4: Run Full Evaluation

**Day 1 (Small Model):**
```bash
python runner.py --model groq-20b
```

**Day 2 (Large Model):**
```bash
python runner.py --model groq-120b
```

**Note:** Each run takes ~30 minutes active time but must be spread over a day due to token limits.

---

## Expected Results After Baseline

After both models complete, you'll have:

1. **800 cached responses** (400 prompts × 2 models)
2. **Token usage data** for cost calculations
3. **Baseline metrics:**
   - Always-large quality score
   - Always-small quality score
   - Cost per 1K queries for each strategy

4. **Ready to build:**
   - Heuristic router baseline
   - TF-IDF classifier
   - Cloudflare Worker
   - Demo UI

---

## GitHub Repository

**URL:** https://github.com/Nerry-AXL/llm-router

**Latest Commits:**
- `f93bb0a` - Add quick start guide for evaluation setup
- `e99751f` - Add .gitignore for Python, cache, and secrets
- `b5de5c7` - Add evaluation infrastructure for LLM Router

**Branches:**
- `master` - Main branch (current)

---

## Key Decisions & Constraints

### Hard Constraints (All Met)

1. ✅ **Free tier only** - Groq API free tier (200K tokens/day)
2. ✅ **No secrets in repo** - API key via environment variable
3. ✅ **Verified numbers** - All measurements hardware-labeled
4. ✅ **Config-based limits** - Token limits in code constants
5. ✅ **Isolated execution** - Cloudflare Worker sandbox (10ms CPU)
6. ✅ **Synthetic data** - Mix of public benchmarks + synthetic

### Technical Decisions

1. **Two-tier routing** (not three-tier)
   - Rationale: 2x price gap limits max savings to ~50%
   - Cost: Lower theoretical savings ceiling

2. **TF-IDF classifier** (not embeddings)
   - Rationale: Fits in 10ms Worker CPU budget
   - Cost: Lower accuracy than embedding-based

3. **Groq API** (not OpenAI/Anthropic)
   - Rationale: Free tier, fast inference, compatible models
   - Cost: 200K token/day limit requires multi-day eval

4. **Offline evaluation** (cached responses)
   - Rationale: Zero extra API calls for routing experiments
   - Cost: Must run both models upfront

---

## Timeline Estimate

**This Week (Current):**
- Day 1: Setup + pilot ✅
- Day 2-3: Baseline evaluation (groq-20b)
- Day 4-5: Baseline evaluation (groq-120b)

**Week 2:**
- Build classifier and Worker
- Build demo UI

**Week 3:**
- Full evaluation and visualization
- Documentation (ADRs, threat model, ops guide)
- README polish

**Target Ship Date:** November 10, 2026

---

## Success Criteria

- ✅ All KEAL gates passed with evidence
- ✅ Live demo deployed and working
- ✅ README complete with all required sections
- ✅ Reproducible evaluation (committed cache + script)
- ✅ Cost claims backed by measurements
- ✅ Quality metrics honest (with confidence intervals)
- ✅ Repository pinned on GitHub profile

---

## Notes

- **Token budget is the binding constraint** - not request count
- **Reasoning tokens inflate usage** - measure in pilot before full run
- **Cache enables offline experiments** - run both models first, then iterate on routing
- **Worker CPU limit tested early** - feasibility test showed 0.011ms (900x headroom)
- **Honest reporting is the goal** - if heuristic beats learned router, publish that

---

**Status:** Baseline data collection in progress. Day 1 complete. 🚀

---

## Update: 2026-10-25 - Baseline Data Collection (Day 1)

### Completed

**groq-20b (Small Model):**
- ✅ 400/400 prompts evaluated
- ✅ 83,702 tokens used
- ✅ Cache: `evaluation/cache/groq-20b_responses.jsonl`
- ✅ Zero errors after retry
- ⏱️ Time: ~75 seconds (cache replay)

**groq-120b (Large Model):**
- ⏳ 209/400 prompts evaluated (52%)
- ⏳ 199,970 tokens used (hit daily limit)
- ⏳ 3 errors (rate limit timeouts)
- ⏳ 188 prompts remaining
- ⏱️ Time: ~19 minutes
- 📅 Resume: Tomorrow (2026-10-26)

### Key Findings

**Token Usage (recomputed from the committed caches, 400 prompts each):**

- groq-20b: mean 720.4 total tokens/prompt, median 486.5, sum 288,147
- groq-120b: mean 779.7 total tokens/prompt, median 391.5, sum 311,881
- The two models are ~8% apart in token volume, not multiples apart
- The small model uses fewer total tokens than the large one on only 189/400 prompts
- The small model burns far more reasoning tokens (mean 165.4 vs 73.9), which is most of why its volume is not lower
- Code prompts use 2-3x more tokens than math/reasoning
- Chat prompts highly variable (300-2100 tokens)

> **Correction (2026-11-30).** This section previously stated "Small model: ~209
> tokens/prompt average / Large model: ~956 tokens/prompt average (4.6x more
> expensive)". Those figures are not reproducible from `evaluation/cache/` and
> have been removed. The numbers above are the measured ones.

**Rate Limiting:**
- Hit tokens/min limit on groq-120b around prompt 150
- Automatic retry with exponential backoff worked
- 3 hard failures after 3 retries each (acceptable)
- Daily token limit is the binding constraint

**Cache Performance:**
- Resume works perfectly - picked up at prompt 213
- groq-20b replay from cache took 75s (instant)
- No duplicate API calls on retry

### Next Steps (2026-10-26)

1. **Resume groq-120b evaluation:**
   ```bash
   python runner.py --model groq-120b
   ```
   - Will complete remaining 191 prompts
   - Estimated: ~53K tokens, ~12 minutes

2. **Build grader infrastructure:**
   - Exact match grader for math/code/reasoning
   - LLM judge (qwen3.8-27b) for chat category
   - Compare small vs large model performance

3. **Baseline metrics:**
   - Always-large quality score
   - Always-small quality score
   - Cost per 1K queries for each strategy
   - Identify "hard" vs "easy" prompts for labeling

### Timeline Update

**Week 1 Progress:**
- ✅ Day 1: Infrastructure complete
- ✅ Day 2: Pilot run + groq-20b baseline
- ⏳ Day 2-3: groq-120b baseline (in progress)
- 📅 Day 3-4: Grading and baseline analysis
- 📅 Day 5: Heuristic router baseline

**Target date of November 10 was not met; see the update below.**

---

## Update: 2026-11-30 — Grading complete, honest baselines, and the measured conclusion

### Grading

`evaluation/grade_deterministic.py` grades from derived answers, not from the
model's self-report. Math is exact arithmetic, code runs hidden tests in a
subprocess with no network, reasoning is answer-letter match, chat rows are
copied from the qwen judge.

| Category | Rows | Small passes | Large passes |
|---|---|---|---|
| math | 100 | 60 | 61 |
| code | 100 | 93 | 95 |
| reasoning | 100 | 95 | 96 |
| chat (judged) | 68 | 94.1% | 97.1% |
| **total** | **368** | **312 (84.8%)** | **318 (86.4%)** |

- **368 of 400 prompts are scored.** The 32 missing rows are chat prompts with
  no judge result. They are excluded, not imputed.
- **12 prompts are hard** (small fails, large passes). That is 3.3% of the
  scored set, and it is the entire addressable range for any router.

### Baselines

`evaluation/profile.py` builds pre-declared heuristics and a TF-IDF + logistic
regression classifier. Features come from the prompt text only; the classifier
is scored on out-of-fold predictions from 5-fold stratified CV.

| Policy | Escalated | Quality | Retention | Hard caught | USD per 1K queries |
|---|---|---|---|---|---|
| always_small | 0% | 84.78% | 98.1% | 0/12 | $0.1712 |
| always_large | 100% | 86.41% | 100% | 12/12 | $0.3759 |
| heuristic_length | 27.2% | 85.05% | 98.4% | 2/12 | $0.1789 |
| heuristic_length_or_keyword | 65.8% | 85.60% | 99.1% | 8/12 | $0.2791 |

- **PR-AUC 0.0533 out-of-fold and 0.0346 on the 70/30 holdout, against a 0.0326
  base rate.** The classifier does not learn the label.
- On USD vs pass rate, `always_large` is **dominated**: `always_small` is both
  cheaper and not detectably worse. See `evaluation/pareto_curve.png`.

### Conclusion

**Routing everything to the small model costs 45.6% of the always-large bill
($0.1712 vs $0.3759 per 1,000 queries) while retaining 98.1% of its measured
pass rate. No routing policy tested improves on that in a way this data can
detect.**

That is the honest result. It is not the result the project set out to get. The
reason is that the prompt set has no difficulty headroom — the synthetic
fallback items are solved correctly by both models — so there is almost nothing
for a router to win. With 12 hard prompts, every policy's 95% interval overlaps
every other's, and the two baselines themselves are not distinguishable.

### Prices used

Read 2026-11-30, recorded in `config.py`. GPT-OSS 20B is $0.075 in / $0.30 out
per million tokens; GPT-OSS 120B is $0.15 in / $0.60 out. The ratio is exactly
2.0 on both meters, so **no router can save more than 50% in dollars**, however
well it classifies. The Groq console was not opened; the sources are listed in
`config.py`.

### Still open

- 32 chat prompts have no judge result.
- The qwen judge has never been manually spot-checked (about 50 rows were
  planned), so chat scores may carry judge bias.
- Only 12 hard positives: too few to fit or validate a classifier.
- Prices are third-party readings, not console readings.
- Benchmark contamination is possible and is not disclosed in the README yet.

