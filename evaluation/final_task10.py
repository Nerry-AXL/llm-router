#!/usr/bin/env python3
"""Plot the measured cost-vs-quality curve from cost_vs_quality.csv.

Reads the table written by profile.py. One point per policy: USD per 1,000
queries on the x-axis, pass rate on the y-axis. Nothing is computed or
estimated here; if a number is not in the CSV it does not appear in the chart.

Run profile.py first.
"""

from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent
TABLE = ROOT / "cost_vs_quality.csv"
OUT_PNG = ROOT / "pareto_curve.png"

if not TABLE.exists():
    raise SystemExit(f"Missing {TABLE}. Run profile.py first.")

df = pd.read_csv(TABLE)
df["threshold"] = pd.to_numeric(df["threshold"], errors="coerce")

fig, ax = plt.subplots(figsize=(10, 6))

heuristics = df[df["policy"].isin(["always_small", "always_large"])]
rules = df[df["policy"].str.startswith("heuristic")]
sweep = df[df["policy"].str.startswith("tfidf_logreg")].sort_values("usd_per_1k_queries")

ax.plot(
    sweep["usd_per_1k_queries"], sweep["quality_pass_rate"] * 100,
    marker="o", markersize=3, linewidth=1, color="#888888",
    label="TF-IDF classifier, threshold sweep (out-of-fold)",
)
ax.scatter(
    sweep.loc[sweep["on_pareto_frontier"], "usd_per_1k_queries"],
    sweep.loc[sweep["on_pareto_frontier"], "quality_pass_rate"] * 100,
    s=40, facecolors="none", edgecolors="#888888", linewidths=1,
)
ax.scatter(
    rules["usd_per_1k_queries"], rules["quality_pass_rate"] * 100,
    s=90, marker="s", color="#22aa66", label="Heuristic rules",
)
ax.scatter(
    heuristics["usd_per_1k_queries"], heuristics["quality_pass_rate"] * 100,
    s=140, marker="*", color="#cc3333", label="Always-small / always-large",
)

for _, row in df.iterrows():
    if row["policy"] in ("always_small", "always_large") or row["policy"].startswith("heuristic"):
        ax.annotate(
            row["policy"], (row["usd_per_1k_queries"], row["quality_pass_rate"] * 100),
            textcoords="offset points", xytext=(6, 5), fontsize=8,
        )

overlap = (
    df.loc[df["policy"] == "always_small", "quality_ci_low"].iloc[0] * 100,
    df.loc[df["policy"] == "always_large", "quality_ci_high"].iloc[0] * 100,
)
ax.axhspan(overlap[0], overlap[1], color="#cccccc", alpha=0.25,
           label="Overlap of the two baselines' 95% intervals")

ax.set_xlabel("Cost, USD per 1,000 queries")
ax.set_ylabel("Pass rate, %")
ax.set_title("Cost vs quality, measured on 368 graded prompts")
ax.grid(alpha=0.3)
ax.legend(loc="lower right", fontsize=8)
fig.tight_layout()
fig.savefig(OUT_PNG, dpi=150)
plt.close(fig)

print(f"Read {TABLE.name} ({len(df)} rows)")
print(f"Wrote {OUT_PNG.name}")
print("Pareto-frontier policies on USD vs pass rate:")
for _, row in df[df["on_pareto_frontier"]].iterrows():
    print(f"  {row['policy']:<28} ${row['usd_per_1k_queries']:.4f}/1K  {row['quality_pass_rate']:.4f}")
