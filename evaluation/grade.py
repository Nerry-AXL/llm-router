#!/usr/bin/env python3
"""
Grader for the LLM Router evaluation.

Strategy (from the product brief): "Hard" = small model (gpt-oss-20b) fails
where the large model (gpt-oss-120b) passes. There is no hand-labeled ground
truth in the dataset (synthetic fallbacks have answer=None), so we use a
judge model (qwen/qwen3.8-27b) to score each response and compare the two
tiers per prompt.

For math and reasoning we also extract a deterministic signal (final numeric
answer / selected letter) to cross-check the judge.

Output: evaluation/graded_results.jsonl with one row per prompt:
  id, category, prompt, small_score, large_score, small_pass, large_pass,
  is_hard, small_answer, large_answer, judge_reasoning, judge_model

Usage:
  python grade.py --limit 10          # pilot on 10 prompts
  python grade.py                     # grade all 400 prompts
  python grade.py --resume            # resume from cached judge results
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

# --- Configuration ---------------------------------------------------------

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
JUDGE_MODEL = "qwen/qwen3.8-27b"

# Judge rate limit (qwen3.8-27b: 30 req/min, 8K tokens/min per brief table)
JUDGE_TOKENS_PER_MINUTE = 7500  # conservative, below the 8K limit
JUDGE_REQUESTS_PER_MINUTE = 25  # request cap
JUDGE_DAILY_TOKEN_LIMIT = 200_000

SMALL_MODEL = "groq-20b"
LARGE_MODEL = "groq-120b"
PASS_THRESHOLD = 3  # score >= 3/5 counts as pass

CACHE_DIR = Path(__file__).parent / "cache"
JUDGE_CACHE_FILE = CACHE_DIR / "judge_results.jsonl"
GRADED_OUTPUT = Path(__file__).parent / "graded_results.jsonl"
CACHE_DIR.mkdir(exist_ok=True)


# --- Answer extraction (deterministic signal) -----------------------------

def extract_math_answer(text: str) -> Optional[str]:
    """Extract the last numeric value from a math response."""
    # Find all numbers (including decimals, commas, $ prefix)
    nums = re.findall(r"\$?[\d,]+(?:\.\d+)?", text)
    if not nums:
        return None
    # Clean the last number
    last = nums[-1].replace("$", "").replace(",", "")
    try:
        val = float(last)
        return str(int(val)) if val.is_integer() else str(val)
    except ValueError:
        return last


def extract_choice_answer(text: str) -> Optional[str]:
    """Extract the selected option letter (A/B/C/D) from a reasoning response."""
    # Look for patterns like "Answer: X", "option X", "(X)", or a standalone letter
    patterns = [
        r"(?:answer|option|choice)\s*(?:is|:)?\s*\(?([A-D])\)?",
        r"\b([A-D])\b\s*(?:\.|$)",  # standalone A. or A at end
        r"\(([A-D])\)",
    ]
    for pat in patterns:
        matches = re.findall(pat, text, re.IGNORECASE)
        if matches:
            return matches[-1].upper()
    return None


def extract_answer(text: str, category: str) -> Optional[str]:
    if category == "math":
        return extract_math_answer(text)
    elif category == "reasoning":
        return extract_choice_answer(text)
    return None


# --- Judge prompt construction --------------------------------------------

CATEGORY_RUBRIC = {
    "math": (
        "Score each response on whether it reaches the correct final numeric "
        "answer and shows correct reasoning. Ignore minor formatting. A score "
        "of 3+ means the answer is correct or very close."
    ),
    "code": (
        "Score each response on whether the code correctly solves the problem. "
        "Check: does it handle the stated task, edge cases, and is it runnable? "
        "A score of 3+ means the code is functionally correct."
    ),
    "reasoning": (
        "Score each response on whether it selects the correct option (A/B/C/D) "
        "and gives sound reasoning. A score of 3+ means the chosen option is correct."
    ),
    "chat": (
        "Score each response on helpfulness, correctness, and coherence for an "
        "open-ended question. A score of 3+ means the response is genuinely useful."
    ),
}


def build_judge_prompt(prompt: str, category: str, small_resp: str, large_resp: str) -> str:
    rubric = CATEGORY_RUBRIC.get(category, CATEGORY_RUBRIC["chat"])
    return f"""You are an impartial evaluation judge. You will see a user prompt and two AI responses: one from a small model (Response A) and one from a large model (Response B).

{rubric}

Score each response from 1 to 5 (1=poor, 5=excellent). Be strict: a score of 3 or higher means the response is correct/acceptable.

Respond with ONLY a JSON object, no other text:
{{
  "small_score": <1-5>,
  "large_score": <1-5>,
  "reasoning": "<one short sentence on how you decided>"
}}

USER PROMPT:
{prompt}

RESPONSE A (small model):
{small_resp}

RESPONSE B (large model):
{large_resp}

JSON:"""


# --- Judge API call --------------------------------------------------------

def call_judge(prompt_text: str) -> Optional[Dict]:
    """Call the judge model and parse its JSON response.

    Returns the parsed JSON dict, or None on failure.
    """
    if not GROQ_API_KEY:
        print("ERROR: GROQ_API_KEY not set. Cannot run judge.")
        return None

    payload = {
        "model": JUDGE_MODEL,
        "messages": [
            {"role": "system", "content": "You are a strict, impartial evaluation judge. Output only valid JSON."},
            {"role": "user", "content": prompt_text},
        ],
        "max_tokens": 300,
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }

    for attempt in range(3):
        try:
            r = requests.post(
                GROQ_API_URL,
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json=payload,
                timeout=60,
            )
            if r.status_code == 429:
                # Read the retry hint if provided, otherwise wait a full minute
                retry_after = int(r.headers.get("retry-after", 60))
                print(f"  Rate limited (429), waiting {retry_after}s...")
                time.sleep(retry_after)
                continue
            r.raise_for_status()
            data = r.json()
            content = data["choices"][0]["message"]["content"]
            result = json.loads(content)
            # Stash usage on the result dict for the caller's rate limiter
            usage = data.get("usage", {})
            result["_usage_total_tokens"] = usage.get("total_tokens", 0)
            return result
        except (requests.RequestException, json.JSONDecodeError, KeyError) as e:
            print(f"  Judge call attempt {attempt+1} failed: {e}")
            time.sleep(5 * (attempt + 1))
    return None


# --- Cache helpers ---------------------------------------------------------

def load_judge_cache() -> Dict[str, Dict]:
    cache = {}
    if JUDGE_CACHE_FILE.exists():
        for line in JUDGE_CACHE_FILE.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                cache[row["id"]] = row
    return cache


def append_judge_cache(row: Dict):
    with JUDGE_CACHE_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


# --- Main grading loop -----------------------------------------------------

def load_responses(model: str) -> Dict[str, Dict]:
    path = CACHE_DIR / f"{model}_responses.jsonl"
    out = {}
    if not path.exists():
        print(f"WARNING: {path} not found")
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[row["id"]] = row
    return out


def grade_all(limit: Optional[int] = None, resume: bool = True):
    small = load_responses(SMALL_MODEL)
    large = load_responses(LARGE_MODEL)

    if not small or not large:
        print("ERROR: Need both groq-20b and groq-120b caches.")
        sys.exit(1)

    common_ids = sorted(set(small) & set(large))
    if limit:
        common_ids = common_ids[:limit]

    print(f"Grading {len(common_ids)} prompts (judge: {JUDGE_MODEL})")
    print(f"Judge cache: {JUDGE_CACHE_FILE} ({'resuming' if resume else 'fresh'})")

    cache = load_judge_cache() if resume else {}
    results = []
    # Token-aware sliding window (last 60s)
    window: List[tuple] = []  # (timestamp, tokens)
    daily_tokens_used = 0

    def _throttle(estimated_tokens: int):
        """Sleep until we're clear to send a request of the given size."""
        # A single request can never exceed the per-minute budget, so cap it.
        estimated_tokens = min(estimated_tokens, JUDGE_TOKENS_PER_MINUTE)
        while True:
            now = time.time()
            # Drop entries older than 60s
            while window and now - window[0][0] > 60:
                window.pop(0)
            used = sum(t for _, t in window)
            if used + estimated_tokens <= JUDGE_TOKENS_PER_MINUTE:
                return
            # Wait until the oldest entry ages out
            sleep_for = 60 - (now - window[0][0]) + 0.5
            if sleep_for > 0:
                time.sleep(sleep_for)

    for i, pid in enumerate(common_ids, 1):
        if pid in cache:
            results.append(cache[pid])
            print(f"[{i}/{len(common_ids)}] {pid} (cached)")
            continue

        sp = small[pid]
        lp = large[pid]
        category = sp["category"]

        # Deterministic answer extraction
        small_ans = extract_answer(sp["response"], category)
        large_ans = extract_answer(lp["response"], category)

        # Token-aware throttle. Estimate ~1 token per 4 chars (rough but safe).
        estimated = (len(sp["prompt"]) + len(sp["response"]) + len(lp["response"])) // 4
        _throttle(estimated)

        judge_prompt = build_judge_prompt(sp["prompt"], category, sp["response"], lp["response"])
        judge_out = call_judge(judge_prompt)

        if judge_out is None:
            print(f"[{i}/{len(common_ids)}] {pid} JUDGE FAILED")
            continue

        used_tokens = int(judge_out.pop("_usage_total_tokens", 0))
        window.append((time.time(), used_tokens))
        daily_tokens_used += used_tokens

        small_score = int(judge_out.get("small_score", 0))
        large_score = int(judge_out.get("large_score", 0))
        small_pass = small_score >= PASS_THRESHOLD
        large_pass = large_score >= PASS_THRESHOLD
        is_hard = large_pass and not small_pass  # small fails, large passes

        row = {
            "id": pid,
            "category": category,
            "prompt": sp["prompt"],
            "small_score": small_score,
            "large_score": large_score,
            "small_pass": small_pass,
            "large_pass": large_pass,
            "is_hard": is_hard,
            "small_answer": small_ans,
            "large_answer": large_ans,
            "answers_match": small_ans == large_ans if small_ans and large_ans else None,
            "judge_reasoning": judge_out.get("reasoning", ""),
            "judge_model": JUDGE_MODEL,
        }
        append_judge_cache(row)
        cache[pid] = row
        results.append(row)

        hard_flag = "  [HARD]" if is_hard else ""
        tok_flag = f" ({used_tokens} tok)" if used_tokens else ""
        print(f"[{i}/{len(common_ids)}] {pid} small={small_score} large={large_score}{hard_flag}{tok_flag}", flush=True)

        # Bail if we've used most of the daily budget
        if daily_tokens_used > JUDGE_DAILY_TOKEN_LIMIT * 0.9:
            print(f"Near daily token limit ({daily_tokens_used} used). Stopping; resume with --resume tomorrow.")
            break

    # Write final graded output
    with GRADED_OUTPUT.open("w", encoding="utf-8") as f:
        for row in results:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    # Summary
    n = len(results)
    hard = sum(1 for r in results if r["is_hard"])
    print(f"\n=== Grading Summary ===")
    print(f"Total graded: {n}")
    print(f"Hard (large passes, small fails): {hard} ({100*hard/n:.1f}%)" if n else "No results")
    print(f"Output: {GRADED_OUTPUT}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, help="Limit number of prompts")
    parser.add_argument("--no-resume", action="store_true", help="Ignore cached judge results")
    args = parser.parse_args()
    grade_all(limit=args.limit, resume=not args.no_resume)
