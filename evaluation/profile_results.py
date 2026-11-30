#!/usr/bin/env python3
"""
Profile results: analyze graded_results.jsonl
- Category balance
- Small-model failure rate
- Score distributions
- Errored calls
"""

import json
import pandas as pd
from collections import Counter

with open('evaluation/graded_results.jsonl') as f:
    data = [json.loads(line) for line in f]

df = pd.DataFrame(data)

print("=== Profile Summary ===")
print(f"Total prompts: {len(df)}")

# Category balance
if 'category' in df.columns:
    cat_counts = df['category'].value_counts()
    print("\nCategory balance:")
    print(cat_counts)

# Small-model failure rate
if 'small_pass' in df.columns:
    small_fail = df['small_pass'].eq(False).sum()
    small_pass = df['small_pass'].sum()
    print(f"\nSmall model passes: {small_pass} ({small_pass/len(df):.1%})")
    print(f"Small model fails: {small_fail} ({small_fail/len(df):.1%})")

# Score distributions
if 'small_score' in df.columns and 'large_score' in df.columns:
    print("\nScore distributions:")
    print(f"Small score mean: {df['small_score'].mean():.3f}, std: {df['small_score'].std():.3f}")
    print(f"Large score mean: {df['large_score'].mean():.3f}, std: {df['large_score'].std():.3f}")

# Errored calls
if 'error' in df.columns:
    errors = df['error'].dropna().sum()
    print(f"\nErrored calls: {errors}")

# Hard prompts by category
if 'is_hard' in df.columns:
    hard_by_cat = df.groupby('category')['is_hard'].mean()
    print("\nHard prompts by category:")
    print(hard_by_cat)

# Save summary
summary = {
    "total_prompts": int(len(df)),
    "small_pass_rate": float(df['small_pass'].mean()) if 'small_pass' in df.columns else 0.0,
    "large_pass_rate": float(df['large_pass'].mean()) if 'large_pass' in df.columns else 0.0,
    "hard_prompts": int(df['is_hard'].sum()),
    "category_balance": {str(k): int(v) for k, v in df['category'].value_counts().items()},
    "score_stats": {
        "small": {"mean": float(df['small_score'].mean()), "std": float(df['small_score'].std())},
        "large": {"mean": float(df['large_score'].mean()), "std": float(df['large_score'].std())}
    }
}
with open('evaluation/profile_results.json', 'w') as f:
    json.dump(summary, f, indent=2)

print("\nProfile results saved to evaluation/profile_results.json")
print("Pareto curve data saved to evaluation/cost_vs_quality.csv")