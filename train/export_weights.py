#!/usr/bin/env python3
"""Train the TF-IDF + logistic-regression router and export it for JavaScript.

The Worker cannot run Python, so the fitted model is exported as plain JSON and
re-implemented in worker/classifier.js. This script writes:

  worker/weights.json      vocabulary, idf, coefficients, bias, threshold, and
                           the exact vectorizer settings the JS must reproduce
  train/python_probs.json  this model's probability for every prompt id, so
                           train/parity_check.js can prove the JS matches it

Features are prompt text only. Nothing from the cached responses and nothing
from the label enters a feature (see evaluation/profile.py for why).

Run from the repo root:  python train/export_weights.py
"""

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
EVAL = REPO / "evaluation"

sys.path.insert(0, str(REPO))
sys.path.insert(0, str(EVAL))

from config import (  # noqa: E402
    ESTIMATED_TOKENS_PER_REQUEST,
    FREE_TIER_LIMITS,
    LIMITS_READ_ON,
    MODELS,
    PRICES_READ_ON,
)
from profile import SEED, build_classifier  # noqa: E402

GRADED = EVAL / "graded_results.jsonl"
PROMPTS = REPO / "datasets" / "prompts.jsonl"
WEIGHTS_OUT = REPO / "worker" / "weights.json"
CONFIG_OUT = REPO / "worker" / "config.json"
PROBS_OUT = ROOT / "python_probs.json"
THRESHOLD = 0.5


def load_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main():
    graded = load_jsonl(GRADED)
    prompts = load_jsonl(PROMPTS)
    if not graded:
        raise SystemExit(f"No graded rows at {GRADED}")

    texts = [row["prompt"] for row in graded]
    y = [1 if row["is_hard"] else 0 for row in graded]

    pipeline = build_classifier()
    pipeline.fit(texts, y)

    vectorizer = pipeline.named_steps["tfidf"]
    model = pipeline.named_steps["logreg"]
    vocabulary = vectorizer.get_feature_names_out().tolist()
    idf = vectorizer.idf_.tolist()
    weights = model.coef_[0].tolist()
    bias = float(model.intercept_[0])

    payload = {
        "model": "tfidf_logreg",
        "created": date.today().isoformat(),
        "seed": SEED,
        "threshold": THRESHOLD,
        "label_semantics": "1 = hard (small model fails, large model passes) -> route to large",
        "vectorizer": {
            "lowercase": True,
            "strip_accents": "unicode",
            "ngram_range": [1, 2],
            "token_pattern": r"\b\w\w+\b",
            "min_df": 1,
            "sublinear_tf": True,
            "smooth_idf": True,
            "use_idf": True,
            "norm": "l2",
        },
        "trained_on": {
            "graded_file": "evaluation/graded_results.jsonl",
            "rows": len(graded),
            "positives": int(sum(y)),
            "prices_read_on": PRICES_READ_ON,
        },
        "vocabulary": vocabulary,
        "idf": idf,
        "weights": weights,
        "bias": bias,
    }

    WEIGHTS_OUT.parent.mkdir(parents=True, exist_ok=True)
    WEIGHTS_OUT.write_text(json.dumps(payload), encoding="utf-8")

    # Provider ids, prices and free-tier limits come from config.py (hard
    # constraint 4: they live in config, not code). The Worker reads this file
    # instead of hard-coding any of them.
    worker_config = {
        "models": {
            "small": MODELS["small"]["id"],
            "large": MODELS["large"]["id"],
        },
        "prices": {
            key: {
                "id": MODELS[key]["id"],
                "usd_per_million_input": MODELS[key]["usd_per_million_input"],
                "usd_per_million_output": MODELS[key]["usd_per_million_output"],
            }
            for key in ("small", "large")
        },
        "free_tier_limits": dict(FREE_TIER_LIMITS),
        "estimated_tokens_per_request": ESTIMATED_TOKENS_PER_REQUEST,
        "prices_read_on": PRICES_READ_ON,
        "limits_read_on": LIMITS_READ_ON,
        "demo_guardrails": {
            # Tunable; kept below the free-tier ceiling with headroom (see CLAUDE.md).
            "global_daily_queries": 150,
            "per_visitor_daily_queries": 5,
            "reserve_fraction": 0.2,
            "max_prompt_chars": 1200,
        },
    }
    CONFIG_OUT.write_text(json.dumps(worker_config, indent=2), encoding="utf-8")

    all_probs = pipeline.predict_proba([row["prompt"] for row in prompts])[:, 1]
    PROBS_OUT.write_text(
        json.dumps({row["id"]: float(p) for row, p in zip(prompts, all_probs)}, indent=2),
        encoding="utf-8",
    )

    print(f"features: {len(vocabulary)}")
    print(f"trained on {len(graded)} rows, {sum(y)} hard positives")
    print(f"wrote {WEIGHTS_OUT.relative_to(REPO)}")
    print(f"wrote {CONFIG_OUT.relative_to(REPO)}")
    print(f"wrote {PROBS_OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
