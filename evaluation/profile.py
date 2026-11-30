#!/usr/bin/env python3
"""Offline routing baselines: pre-declared heuristics + TF-IDF classifier.

Feature contract
----------------
The router sees the prompt and nothing else, so the only legal feature here is
the prompt text. Nothing derived from a cached model response (small_answer,
large_answer, the responses themselves) and nothing derived from the label
(is_hard, small_score, large_score) may enter a feature or a rule. An earlier
version of this file used small_answer and large_answer as TF-IDF features and
defined its "heuristic baseline" from small_score/large_score, so both were
reading the outcome they claimed to predict. That is what this rewrite removes.

Label
-----
is_hard = the small model failed and the large model passed. That is the only
case where escalation buys quality, so it is the routing target.

Cost
----
Token counts are summed from the response cache (cache/*_responses.jsonl) and
priced with the per-model rates in ../config.py, which carry the date they were
read. Token counts are exact; dollar figures inherit whatever error is in those
prices. Relative cost is also reported price-free as tokens_vs_always_large.

Coverage
----
Labels come from graded_results.jsonl. Rows the grader never produced are not
scored here and not imputed; the gap is reported under data_coverage.

Outputs
-------
cost_vs_quality.csv        one row per policy / threshold (the Pareto table)
classifier_performance.json baselines, CV metrics, coverage, prices used
"""

import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from config import CACHE_LABELS, MODELS, PRICES_READ_ON, PRICE_SOURCES  # noqa: E402

GRADED = ROOT / "graded_results.jsonl"
CACHE = ROOT / "cache"
PROMPTS = ROOT.parent / "datasets" / "prompts.jsonl"
OUT_CSV = ROOT / "cost_vs_quality.csv"
OUT_JSON = ROOT / "classifier_performance.json"

SEED = 42
N_FOLDS = 5
HOLDOUT_SIZE = 0.30
Z = 1.96  # 95% interval

# Pre-declared thresholds. Chosen before looking at results, not tuned on the
# scored rows, so the heuristic numbers below are not fitted to the answer.
LENGTH_THRESHOLD = 120
KEYWORDS = (
    "write a function",
    "implement",
    "function",
    "def ",
    "return",
    "calculate",
    "solve",
    "compute",
    "prove",
    "derive",
    "algorithm",
    "step by step",
    "explain why",
    "compare",
    "which of the following",
    "why does",
    "how does",
)


def load_jsonl(path):
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def load_usage(model_key):
    """Exact token counts per prompt id, read straight from the response cache."""
    path = CACHE / f"{CACHE_LABELS[model_key]}_responses.jsonl"
    if not path.exists():
        raise SystemExit(
            f"Missing response cache: {path}\n"
            "Token counts cannot be measured without it; refusing to guess."
        )
    usage = {}
    for row in load_jsonl(path):
        entry = row.get("usage") or {}
        usage[row["id"]] = {
            "prompt": int(entry.get("prompt_tokens") or 0),
            "completion": int(entry.get("completion_tokens") or 0),
            "total": int(entry.get("total_tokens") or 0),
        }
    return usage


def cost_usd(price, prompt_tokens, completion_tokens):
    """USD for a series of requests at a model's published rates."""
    return (
        prompt_tokens * price["usd_per_million_input"]
        + completion_tokens * price["usd_per_million_output"]
    ) / 1_000_000


def wilson(successes, total):
    """Wilson score interval for a proportion. Returns (low, high)."""
    if total == 0:
        return 0.0, 0.0
    p = successes / total
    denominator = 1 + Z * Z / total
    centre = (p + Z * Z / (2 * total)) / denominator
    half = Z * math.sqrt(p * (1 - p) / total + Z * Z / (4 * total * total)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def evaluate(df, policy, escalated, threshold=None):
    """Score one policy. `escalated` is a boolean Series: True means route to large."""
    escalated = pd.Series(escalated, index=df.index).astype(bool)
    chosen_pass = np.where(escalated, df["large_pass"], df["small_pass"])
    passed = int(chosen_pass.sum())
    total = len(df)
    quality = passed / total
    low, high = wilson(passed, total)

    actual_hard = df["is_hard"].astype(bool)
    escalated_hits = int((escalated & actual_hard).sum())
    escalated_misses = int((escalated & ~actual_hard).sum())
    missed_hard = int((~escalated & actual_hard).sum())

    tokens = float(np.where(escalated, df["large_tokens"], df["small_tokens"]).sum())
    usd_total = float(np.where(escalated, df["large_usd"], df["small_usd"]).sum())

    return {
        "policy": policy,
        "threshold": "" if threshold is None else round(float(threshold), 3),
        "escalated_share": round(float(escalated.mean()), 4),
        "routing_accuracy": round(float((escalated == actual_hard).mean()), 4),
        "quality_pass_rate": round(float(quality), 4),
        "quality_ci_low": round(low, 4),
        "quality_ci_high": round(high, 4),
        "hard_caught": escalated_hits,
        "hard_missed": missed_hard,
        "hard_recall": round(escalated_hits / max(1, int(actual_hard.sum())), 4),
        "unnecessary_escalations": escalated_misses,
        "tokens_total": int(tokens),
        "usd_total": round(usd_total, 6),
    }


def with_relative_cost(rows, baseline_tokens, baseline_usd, always_large_quality, n_queries):
    for row in rows:
        row["tokens_vs_always_large"] = round(row["tokens_total"] / baseline_tokens, 4)
        row["usd_per_1k_queries"] = round(row["usd_total"] / n_queries * 1000, 4)
        row["usd_vs_always_large"] = round(row["usd_total"] / baseline_usd, 4)
        row["quality_retention"] = round(row["quality_pass_rate"] / always_large_quality, 4)
    return rows


def mark_pareto(rows):
    """Non-dominated on (min USD, max quality)."""
    frontier = []
    for row in rows:
        dominated = any(
            other is not row
            and other["usd_total"] <= row["usd_total"]
            and other["quality_pass_rate"] >= row["quality_pass_rate"]
            and (
                other["usd_total"] < row["usd_total"]
                or other["quality_pass_rate"] > row["quality_pass_rate"]
            )
            for other in rows
        )
        frontier.append(not dominated)
    for row, flag in zip(rows, frontier):
        row["on_pareto_frontier"] = bool(flag)
    return rows


def length_rule(prompts):
    return prompts.str.len() >= LENGTH_THRESHOLD


def keyword_rule(prompts):
    lowered = prompts.str.lower()
    hits = pd.Series(False, index=prompts.index)
    for keyword in KEYWORDS:
        hits |= lowered.str.contains(re.escape(keyword), regex=True)
    return hits


def build_classifier():
    return Pipeline([
        ("tfidf", TfidfVectorizer(
            ngram_range=(1, 2),
            min_df=1,
            sublinear_tf=True,
            strip_accents="unicode",
        )),
        ("logreg", LogisticRegression(
            max_iter=2000,
            class_weight="balanced",
            random_state=SEED,
        )),
    ])


def main():
    graded = load_jsonl(GRADED)
    if not graded:
        raise SystemExit(f"No graded rows at {GRADED}")

    df = pd.DataFrame(graded)
    df["small_pass"] = df["small_pass"].astype(bool)
    df["large_pass"] = df["large_pass"].astype(bool)
    df["is_hard"] = df["is_hard"].astype(bool)
    df = df.reset_index(drop=True)

    for key in ("small", "large"):
        usage = load_usage(key)
        if any(i not in usage for i in df["id"]):
            absent = [i for i in df["id"] if i not in usage][:3]
            raise SystemExit(f"{key}: cached token count missing for {absent} (and possibly more)")
        df[f"{key}_prompt_tokens"] = df["id"].map(lambda i, u=usage: u[i]["prompt"])
        df[f"{key}_completion_tokens"] = df["id"].map(lambda i, u=usage: u[i]["completion"])
        df[f"{key}_tokens"] = df["id"].map(lambda i, u=usage: u[i]["total"])
        df[f"{key}_usd"] = cost_usd(
            MODELS[key], df[f"{key}_prompt_tokens"], df[f"{key}_completion_tokens"]
        )

    dataset_ids = [row["id"] for row in load_jsonl(PROMPTS)]
    coverage = {
        "dataset_prompts": len(dataset_ids),
        "scored_prompts": int(len(df)),
        "missing_prompts": len(dataset_ids) - int(len(df)),
        "missing_by_category": {
            category: sum(
                1 for row in load_jsonl(PROMPTS)
                if row["category"] == category and row["id"] not in set(df["id"])
            )
            for category in sorted({row["category"] for row in load_jsonl(PROMPTS)})
        },
        "note": "Unscored prompts are excluded, not imputed. Rates below cover the scored set only.",
    }

    y = df["is_hard"].astype(int).to_numpy()

    rows = []
    rows.append(evaluate(df, "always_small", pd.Series(False, index=df.index)))
    rows.append(evaluate(df, "always_large", pd.Series(True, index=df.index)))
    rows.append(evaluate(df, "heuristic_length", length_rule(df["prompt"])))
    rows.append(evaluate(df, "heuristic_keyword", keyword_rule(df["prompt"])))
    rows.append(evaluate(df, "heuristic_length_or_keyword",
                         length_rule(df["prompt"]) | keyword_rule(df["prompt"])))

    always_large_quality = rows[1]["quality_pass_rate"]
    baseline_tokens = rows[1]["tokens_total"]
    baseline_usd = rows[1]["usd_total"]

    # Out-of-fold probabilities so the sweep never scores a row the fit has seen.
    folds = StratifiedKFold(n_splits=N_FOLDS, shuffle=True, random_state=SEED)
    oof = np.zeros(len(df))
    for train_index, test_index in folds.split(df["prompt"], y):
        pipeline = build_classifier()
        pipeline.fit(df["prompt"].iloc[train_index], y[train_index])
        oof[test_index] = pipeline.predict_proba(df["prompt"].iloc[test_index])[:, 1]

    pr_auc = float(average_precision_score(y, oof))
    thresholds = [round(t, 2) for t in np.arange(0.0, 1.01, 0.05)]
    classifier_rows = [
        evaluate(df, f"tfidf_logreg_t{t:.2f}", pd.Series(oof >= t, index=df.index), t)
        for t in thresholds
    ]
    rows.extend(classifier_rows)

    # Single stratified holdout, matching the evaluation design in CLAUDE.md.
    train_index, test_index = train_test_split(
        np.arange(len(df)), test_size=HOLDOUT_SIZE, random_state=SEED, stratify=y
    )
    holdout_pipeline = build_classifier()
    holdout_pipeline.fit(df["prompt"].iloc[train_index], y[train_index])
    holdout_prob = holdout_pipeline.predict_proba(df["prompt"].iloc[test_index])[:, 1]
    holdout_df = df.iloc[test_index].reset_index(drop=True)
    holdout_y = y[test_index]
    holdout_pr_auc = float(average_precision_score(holdout_y, holdout_prob))
    holdout_at_half = evaluate(holdout_df, "tfidf_logreg_holdout_t0.50",
                               pd.Series(holdout_prob >= 0.5, index=holdout_df.index), 0.50)

    with_relative_cost(rows, baseline_tokens, baseline_usd, always_large_quality, len(df))
    mark_pareto(rows)

    columns = [
        "policy", "threshold", "escalated_share", "routing_accuracy",
        "quality_pass_rate", "quality_ci_low", "quality_ci_high", "quality_retention",
        "hard_caught", "hard_missed", "hard_recall", "unnecessary_escalations",
        "tokens_total", "tokens_vs_always_large", "usd_total", "usd_per_1k_queries",
        "usd_vs_always_large", "on_pareto_frontier",
    ]
    table = pd.DataFrame(rows)[columns]
    table.to_csv(OUT_CSV, index=False)

    cvescalated = pd.Series(oof >= 0.5, index=df.index)
    classifier_metrics = {
        "pr_auc_cv_oof": round(pr_auc, 4),
        "pr_auc_holdout": round(holdout_pr_auc, 4),
        "positive_rate": round(float(y.mean()), 4),
        "positives": int(y.sum()),
        "at_threshold_0.50_cv_oof": evaluate(df, "tfidf_logreg_t0.50", cvescalated, 0.50),
        "holdout_70_30_at_threshold_0.50": holdout_at_half,
        "n_folds": N_FOLDS,
        "seed": SEED,
    }

    report = {
        "data_coverage": coverage,
        "heuristics": [r for r in rows if r["policy"].startswith("heuristic") or r["policy"].startswith("always")],
        "classifier": classifier_metrics,
        "classifier_threshold_sweep_csv": str(OUT_CSV.name),
        "caveats": [
            f"Only {int(y.sum())} of {len(df)} scored prompts are hard, so precision and recall on the hard class are noisy. Confidence intervals are reported for pass rates only.",
            "The single holdout has a very small number of hard prompts; treat its PR-AUC as indicative, not conclusive.",
            "Chat prompts are LLM-judged (qwen/qwen3.8-27b) without a manual spot-check yet, so their scores may carry judge bias.",
            "Benchmark contamination is possible: GSM8K/MBPP/ARC prompts may appear in model training data.",
        ],
        "prices": {
            "read_on": PRICES_READ_ON,
            "sources": list(PRICE_SOURCES),
            "usd_per_million_tokens": {
                key: {
                    "model_id": value["id"],
                    "input": value["usd_per_million_input"],
                    "output": value["usd_per_million_output"],
                }
                for key, value in MODELS.items()
            },
            "note": (
                "Prices are third-party readings of Groq's public pricing, dated "
                f"{PRICES_READ_ON}; the Groq console was not opened. gpt-oss-20b is exactly "
                "half of gpt-oss-120b on both input and output, so any routing policy is "
                "bounded by a 50% saving in dollars no matter how well it classifies."
            ),
        },
    }
    with open(OUT_JSON, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)

    print(table.to_string(index=False))
    print()
    print(json.dumps({
        "scored_prompts": int(len(df)),
        "hard_positives": int(y.sum()),
        "pr_auc_cv_oof": round(pr_auc, 4),
        "pr_auc_holdout": round(holdout_pr_auc, 4),
        "always_large_quality": always_large_quality,
        "always_large_usd": round(baseline_usd, 4),
        "always_small_usd": rows[0]["usd_total"],
        "always_small_retention": rows[0]["quality_retention"],
    }, indent=2))
    print(f"\nWrote {OUT_CSV.name} and {OUT_JSON.name}")


if __name__ == "__main__":
    main()
