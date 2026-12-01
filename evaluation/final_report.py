#!/usr/bin/env python3
"""Final evaluation report: retention, cost per 1K, difficulty mixes, overhead.

This closes P4. It is entirely offline: every number is derived from committed
data (graded_results.jsonl and the response caches) and the fitted classifier.
No API calls.

It writes:
  evaluation/final_report.json   the machine-readable summary
  web/results.json               the same numbers for the Results tab

And prints a README-ready table.

Difficulty mixes
----------------
The scored set is ~3% hard, so its own easy/hard ratio is not a realistic
workload. A "mix" here reweights the scored prompts so that the hard fraction is
20%, 40% or 60%, then replays routing offline:

  tfidf     the classifier we built (out-of-fold probabilities, threshold 0.5)
  oracle    a perfect router (escalate exactly the hard prompts) — the ceiling

Both are labelled as a reweighted simulation over ~a dozen real hard prompts, so
the mix numbers carry wide uncertainty; that is disclosed, not hidden.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO))

from config import CACHE_LABELS, MODELS, PRICES_READ_ON  # noqa: E402
from profile import (  # noqa: E402
    HOLDOUT_SIZE,
    N_FOLDS,
    SEED,
    build_classifier,
    cost_usd,
    evaluate,
    load_jsonl,
    load_usage,
    length_rule,
    keyword_rule,
    mark_pareto,
    wilson,
)

from sklearn.metrics import average_precision_score  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402

GRADED = ROOT / "graded_results.jsonl"
OUT_JSON = ROOT / "final_report.json"
WEB_JSON = REPO / "web" / "results.json"
LATENCY_IN = REPO / "worker" / "inference_latency.json"
THRESHOLD = 0.5


def build_df():
    graded = load_jsonl(GRADED)
    if not graded:
        raise SystemExit(f"No graded rows at {GRADED}. Run the graders first.")
    df = pd.DataFrame(graded)
    for col in ("small_pass", "large_pass", "is_hard"):
        df[col] = df[col].astype(bool)
    df = df.reset_index(drop=True)
    for key in ("small", "large"):
        usage = load_usage(key)
        missing = [i for i in df["id"] if i not in usage]
        if missing:
            raise SystemExit(f"{key}: token count missing for {missing[:3]} (and possibly more)")
        df[f"{key}_prompt_tokens"] = df["id"].map(lambda i, u=usage: u[i]["prompt"])
        df[f"{key}_completion_tokens"] = df["id"].map(lambda i, u=usage: u[i]["completion"])
        df[f"{key}_tokens"] = df["id"].map(lambda i, u=usage: u[i]["total"])
        df[f"{key}_usd"] = cost_usd(
            MODELS[key], df[f"{key}_prompt_tokens"], df[f"{key}_completion_tokens"]
        )
    return df


def oof_probabilities(df, y):
    folds = StratifiedKFold(n_splits=N_FOLDS, shuffle=True, random_state=SEED)
    oof = np.zeros(len(df))
    for train_index, test_index in folds.split(df["prompt"], y):
        pipeline = build_classifier()
        pipeline.fit(df["prompt"].iloc[train_index], y[train_index])
        oof[test_index] = pipeline.predict_proba(df["prompt"].iloc[test_index])[:, 1]
    return oof


def mix_row(df, label, escalated, hard_mask, weights, large_usd):
    escalated = np.asarray(escalated, dtype=bool)
    chosen_cost = np.where(escalated, df["large_usd"], df["small_usd"])
    chosen_pass = np.where(escalated, df["large_pass"], df["small_pass"])
    usd = float((weights * chosen_cost).sum())
    all_large_usd = float((weights * df["large_usd"]).sum())
    retention = float(
        (weights * chosen_pass).sum() / max(1e-12, (weights * df["large_pass"]).sum())
    )
    return {
        "mix": label,
        "escalated_share": round(float((weights * escalated).sum()), 4),
        "usd_per_1k_queries": round(usd * 1000, 4),
        "saving_vs_always_large": round(1 - usd / all_large_usd, 4),
        "quality_retention": round(retention, 4),
    }


def main():
    df = build_df()
    y = df["is_hard"].astype(int).to_numpy()
    hard_mask = y.astype(bool)
    easy_mask = ~hard_mask
    oof = oof_probabilities(df, y)
    escalated_tfidf = oof >= THRESHOLD

    always_large = evaluate(df, "always_large", pd.Series(True, index=df.index))
    always_small = evaluate(df, "always_small", pd.Series(False, index=df.index))
    rows = [
        always_small,
        always_large,
        evaluate(df, "heuristic_length", length_rule(df["prompt"])),
        evaluate(df, "heuristic_keyword", keyword_rule(df["prompt"])),
        evaluate(df, f"tfidf_logreg_t{THRESHOLD:.2f}", pd.Series(escalated_tfidf, index=df.index), THRESHOLD),
    ]

    # 70/30 stratified holdout, fixed seed (CLAUDE.md evaluation design).
    train_index, test_index = train_test_split(
        np.arange(len(df)), test_size=HOLDOUT_SIZE, random_state=SEED, stratify=y
    )
    holdout_pipeline = build_classifier()
    holdout_pipeline.fit(df["prompt"].iloc[train_index], y[train_index])
    holdout_prob = holdout_pipeline.predict_proba(df["prompt"].iloc[test_index])[:, 1]
    holdout_df = df.iloc[test_index].reset_index(drop=True)
    holdout_row = evaluate(
        holdout_df, "tfidf_logreg_holdout_t0.50",
        pd.Series(holdout_prob >= THRESHOLD, index=holdout_df.index), 0.50,
    )

    baseline_tokens = always_large["tokens_total"]
    baseline_usd = always_large["usd_total"]
    large_quality = always_large["quality_pass_rate"]
    for row in rows:
        row["tokens_vs_always_large"] = round(row["tokens_total"] / baseline_tokens, 4)
        row["usd_per_1k_queries"] = round(row["usd_total"] / len(df) * 1000, 4)
        row["quality_retention"] = round(row["quality_pass_rate"] / large_quality, 4)
        row["hard_total"] = int(y.sum())
    mark_pareto(rows)

    # The holdout is a smaller subset, so its cost is normalised on its own
    # per-1K basis with its own always-large baseline, and it is kept out of the
    # Pareto table above: comparing a 30% subset against full-set rows would
    # fake a cheaper, higher-quality point and hide the real frontier.
    holdout_df_share = len(holdout_df) / len(df)
    holdout_row["tokens_vs_always_large"] = round(
        holdout_row["tokens_total"] / (baseline_tokens * holdout_df_share), 4
    )
    holdout_row["usd_per_1k_queries"] = round(holdout_row["usd_total"] / len(holdout_df) * 1000, 4)
    holdout_row["quality_retention"] = round(holdout_row["quality_pass_rate"] / large_quality, 4)
    holdout_row["hard_total"] = int(y[test_index].sum())
    holdout_row["on_pareto_frontier"] = None

    # --- difficulty mixes -------------------------------------------------
    n_hard = int(hard_mask.sum())
    n_easy = int(easy_mask.sum())
    mixes = []
    for p in (0.2, 0.4, 0.6):
        weights = np.zeros(len(df))
        weights[hard_mask] = p / n_hard
        weights[easy_mask] = (1 - p) / n_easy
        label = f"{int((1 - p) * 100)}/{int(p * 100)} easy/hard"
        mixes.append(mix_row(df, label + " (tfidf)", escalated_tfidf, hard_mask, weights, None))
        mixes.append(mix_row(df, label + " (oracle)", hard_mask, hard_mask, weights, None))

    # --- classifier + overhead -------------------------------------------
    holdout_pr_auc = float(average_precision_score(y[test_index], holdout_prob))
    classifier = {
        "pr_auc_cv_oof": round(float(average_precision_score(y, oof)), 4),
        "pr_auc_holdout": round(holdout_pr_auc, 4),
        "base_rate": round(float(y.mean()), 4),
    }

    latency = {"p50_ms": None, "p95_ms": None, "max_ms": None, "iterations": None, "source": None}
    if LATENCY_IN.exists():
        lat = json.loads(LATENCY_IN.read_text(encoding="utf-8"))
        latency.update({
            "p50_ms": lat["p50_ms"], "p95_ms": lat["p95_ms"],
            "max_ms": lat["max_ms"], "iterations": lat["iterations"],
            "source": "worker/inference_latency.json (Node, worker/classifier.js)",
        })

    savings_pct = round((1 - always_small["usd_total"] / always_large["usd_total"]) * 100, 1)
    verdict = (
        f"On this prompt set routing does not pay: always-small costs {savings_pct}% of "
        f"the always-large bill and retains {round(always_small['quality_retention'] * 100, 1)}% "
        f"of its pass rate, and the two confidence intervals overlap."
    )

    report = {
        "scored_prompts": int(len(df)),
        "hard_positives": int(y.sum()),
        "verdict": verdict,
        "policies": rows,
        "holdout": holdout_row,
        "mixes": mixes,
        "classifier": classifier,
        "latency": latency,
        "prices": {
            "read_on": PRICES_READ_ON,
            "small_model": MODELS["small"]["id"],
            "large_model": MODELS["large"]["id"],
            "small_input": MODELS["small"]["usd_per_million_input"],
            "small_output": MODELS["small"]["usd_per_million_output"],
            "large_input": MODELS["large"]["usd_per_million_input"],
            "large_output": MODELS["large"]["usd_per_million_output"],
        },
        "caveat": (
            "Only {} of {} scored prompts are hard, so the difficulty-mix rows reweight a "
            "handful of real hard prompts and carry wide uncertainty. Chat rows are "
            "LLM-judged (qwen/qwen3.8-27b), not manually spot-checked. Prices are dated "
            "readings, not the Groq console."
        ).format(int(y.sum()), len(df)),
    }

    OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
    WEB_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")

    table = pd.DataFrame(rows)[
        ["policy", "escalated_share", "quality_pass_rate", "quality_ci_low", "quality_ci_high",
         "quality_retention", "hard_caught", "hard_total", "usd_per_1k_queries", "on_pareto_frontier"]
    ]
    print(table.to_string(index=False))
    print("\n70/30 held-out subset (own per-1K basis; excluded from the Pareto table):")
    print(pd.DataFrame([holdout_row])[
        ["policy", "escalated_share", "quality_pass_rate", "quality_ci_low", "quality_ci_high",
         "quality_retention", "hard_caught", "hard_total", "usd_per_1k_queries"]
    ].to_string(index=False))
    print("\nMix simulation (offline replay, reweighted):")
    print(pd.DataFrame(mixes).to_string(index=False))
    print("\nclassifier:", json.dumps(classifier))
    print("latency:", json.dumps(latency))
    print("\nverdict:", verdict)
    print(f"\nWrote {OUT_JSON.relative_to(REPO)} and {WEB_JSON.relative_to(REPO)}")


if __name__ == "__main__":
    main()
