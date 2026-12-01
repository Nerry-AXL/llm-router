#!/usr/bin/env python3
"""Judge the chat rows that still have no qwen judge result.

The deterministic grader (grade_deterministic.py) copies chat rows straight out
of cache/judge_results.jsonl and never re-scores them, so any missing chat row
simply drops out of graded_results.jsonl. This script fills that gap.

It reuses grade.py's judge prompt and cache format, appends to
cache/judge_results.jsonl, and never rewrites graded_results.jsonl.

Judging is an API call to the judge model on the Groq free tier, so this is not
offline. It only sends the 100 synthetic chat prompts (no personal data) and
paces requests against the judge model's per-minute token budget.
"""

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent

# Make .env authoritative for the key. A stale GROQ_API_KEY in the shell (for
# example a placeholder) would otherwise win, because load_dotenv does not
# override an existing environment variable.
for line in (REPO / ".env").read_text(encoding="utf-8").splitlines():
    if line.strip().startswith("GROQ_API_KEY="):
        os.environ["GROQ_API_KEY"] = line.split("=", 1)[1].strip()

sys.path.insert(0, str(ROOT))
from grade import (  # noqa: E402
    JUDGE_MODEL,
    JUDGE_TOKENS_PER_MINUTE,
    PASS_THRESHOLD,
    append_judge_cache,
    build_judge_prompt,
    call_judge,
    load_judge_cache,
)

PROMPTS = REPO / "datasets" / "prompts.jsonl"
CACHE = ROOT / "cache"
CATEGORY = "chat"
DAILY_JUDGE_TOKEN_LIMIT = 200_000


def load_by_id(path):
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["id"]] = row
    return rows


def main():
    prompts = load_by_id(PROMPTS)
    small = load_by_id(CACHE / "groq-20b_responses.jsonl")
    large = load_by_id(CACHE / "groq-120b_responses.jsonl")
    cache = load_judge_cache()

    chat_ids = [pid for pid, row in prompts.items() if row["category"] == CATEGORY]
    missing = [pid for pid in chat_ids if pid not in cache]
    print(f"chat rows: {len(chat_ids)}, judged: {len(chat_ids) - len(missing)}, missing: {len(missing)}")
    if not missing:
        print("nothing to do")
        return

    window = []  # (timestamp, tokens) for the last 60s
    used_tokens = 0

    def throttle(estimated):
        estimated = min(max(estimated, 1), JUDGE_TOKENS_PER_MINUTE)
        while True:
            now = time.time()
            while window and now - window[0][0] > 60:
                window.pop(0)
            if sum(t for _, t in window) + estimated <= JUDGE_TOKENS_PER_MINUTE:
                return
            time.sleep(60 - (now - window[0][0]) + 0.5)

    for i, pid in enumerate(missing, 1):
        sp, lp = small[pid], large[pid]
        throttle((len(sp["prompt"]) + len(sp["response"]) + len(lp["response"])) // 4)
        judge_out = call_judge(build_judge_prompt(sp["prompt"], CATEGORY, sp["response"], lp["response"]))
        if judge_out is None:
            print(f"[{i}/{len(missing)}] {pid} JUDGE FAILED")
            continue

        used = int(judge_out.pop("_usage_total_tokens", 0))
        window.append((time.time(), used))
        used_tokens += used

        small_score = int(judge_out.get("small_score", 0))
        large_score = int(judge_out.get("large_score", 0))
        small_pass = small_score >= PASS_THRESHOLD
        large_pass = large_score >= PASS_THRESHOLD
        row = {
            "id": pid,
            "category": CATEGORY,
            "prompt": sp["prompt"],
            "small_score": small_score,
            "large_score": large_score,
            "small_pass": small_pass,
            "large_pass": large_pass,
            "is_hard": large_pass and not small_pass,
            "small_answer": None,
            "large_answer": None,
            "answers_match": None,
            "judge_reasoning": judge_out.get("reasoning", ""),
            "judge_model": JUDGE_MODEL,
            "judged_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        append_judge_cache(row)
        flag = "  [HARD]" if row["is_hard"] else ""
        print(f"[{i}/{len(missing)}] {pid} small={small_score} large={large_score}{flag} ({used} tok)", flush=True)

        if used_tokens > DAILY_JUDGE_TOKEN_LIMIT * 0.9:
            print(f"Near judge daily limit ({used_tokens} tok). Stopping; re-run to resume.")
            break

    print(f"done. tokens used this run: {used_tokens}")


if __name__ == "__main__":
    main()
