"""Provider configuration: model ids, prices and free-tier limits.

Hard constraint 4 in CLAUDE.md: provider limits and model names live in config,
not in code. Nothing in this file may be a guess. Every figure carries the date
it was read and where it came from.

Verification status (2026-11-30)
--------------------------------
The prices and limits below were read on 2026-11-30 from several independent
public write-ups of Groq's pricing and rate-limit documentation, which agree
with each other and with the figures already recorded in CLAUDE.md on
2026-10-24. The authoritative source is the Groq console for this
organization (limits page in account settings); it was NOT opened while
writing this file. Re-check the console before relying on these numbers for
anything beyond this evaluation, and update PRICES_READ_ON when you do.
"""

PRICES_READ_ON = "2026-11-30"
LIMITS_READ_ON = "2026-11-30"

PRICE_SOURCES = (
    "https://www.maximem.ai/blog/groq-api-pricing-2026",
    "https://markaicode.com/pricing/groq-pricing/",
    "https://www.spheron.network/blog/groq-api-pricing-2026-cost-per-token-vs-gpu-rental/",
    "https://klymentiev.com/blog/groq-pricing",
    "https://plugsky.com/articles/free-groq-api-limits",
)

# USD per million tokens, read 2026-11-30.
# gpt-oss-20b is exactly half of gpt-oss-120b on both meters, so the price ratio
# is 2.0 and the best case for any router is a 50% saving in dollars.
MODELS = {
    "small": {
        "id": "openai/gpt-oss-20b",
        "usd_per_million_input": 0.075,
        "usd_per_million_output": 0.30,
    },
    "large": {
        "id": "openai/gpt-oss-120b",
        "usd_per_million_input": 0.15,
        "usd_per_million_output": 0.60,
    },
    "judge": {
        "id": "qwen/qwen3.8-27b",
        "usd_per_million_input": 0.80,
        "usd_per_million_output": 4.00,
    },
}

# Cache filenames predate the model-id rename, so the mapping is explicit.
CACHE_LABELS = {"small": "groq-20b", "large": "groq-120b"}

# Free-tier limits, per model, applied at the organization level. Read 2026-11-30.
# Tokens/day is the binding constraint for this evaluation.
FREE_TIER_LIMITS = {
    "requests_per_minute": 30,
    "requests_per_day": 1_000,
    "tokens_per_minute": 8_000,
    "tokens_per_day": 200_000,
}

# Per-request allowance for the runner's budget check. Measured from the full
# 400-prompt caches (2026-10-24/25): mean total_tokens 720 for gpt-oss-20b and
# 780 for gpt-oss-120b. The larger mean is used so the budget check errs early.
ESTIMATED_TOKENS_PER_REQUEST = 780
