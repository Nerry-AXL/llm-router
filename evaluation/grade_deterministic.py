#!/usr/bin/env python3
"""Grade math and code from derived answers. Do not invent scores.

Math prompts are five synthetic templates. The expected number is derived
from the prompt text and checked against the response with exact arithmetic.

Code prompts are eight synthetic tasks. The first fenced Python block is
executed inside a throwaway Docker container with --network=none, no volumes,
a read-only root filesystem, capped memory and PIDs, and a fixed hidden test
suite. Model-generated code never runs on the host. A response with no fenced
block is a fail. Requires a running Docker daemon.

Reasoning prompts are scored by answer-letter exact match against the ARC
answer key. Chat rows already judged are copied through and are not re-scored.

Constraint 5 in CLAUDE.md is why the code path uses a container: "Never run
model-generated or untrusted code on the host."
"""

import ast
import json
import re
import subprocess
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).parent
CACHE = ROOT / "cache"
PROMPTS = ROOT.parent / "datasets" / "prompts.jsonl"
OUT = ROOT / "graded_results.jsonl"
UNGRADED = ROOT / "ungraded_reasoning.jsonl"

PASS_THRESHOLD = 3

# Isolation settings for untrusted, model-generated code (CLAUDE.md constraint 5).
DOCKER_IMAGE = "python:3.12-alpine"
DOCKER_TIMEOUT_SECONDS = 60  # includes container start-up; the harness itself is fast
DOCKER_COMMAND = [
    "docker", "run", "--rm", "--interactive",  # --interactive: forward the program on stdin
    "--network=none",          # no network
    "--read-only",             # root filesystem read-only
    "--tmpfs", "/tmp:size=16m",
    "--memory=128m",
    "--cpus=0.5",
    "--pids-limit=64",
    "--user=nobody",
    DOCKER_IMAGE,
    "python", "-I", "-",       # read the program from stdin
]


def load_jsonl(path):
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def load_by_id(path):
    return {row["id"]: row for row in load_jsonl(path)}


def expected_math(prompt):
    apples = re.fullmatch(
        r"If (\d+) apples cost \$(\d+), how much do (\d+) apples cost\?",
        prompt,
    )
    if apples:
        count_a, cost_a, count_b = map(int, apples.groups())
        if count_a == 0:
            return None
        return Fraction(cost_a, count_a) * count_b

    train = re.fullmatch(
        r"A train travels (\d+) km in (\d+) hours\. What is its average speed\?",
        prompt,
    )
    if train:
        distance, hours = map(int, train.groups())
        if hours == 0:
            return None
        return Fraction(distance, hours)

    percent = re.fullmatch(r"Calculate (\d+)% of (\d+)\.", prompt)
    if percent:
        rate, base = map(int, percent.groups())
        return Fraction(rate, 100) * base

    equation = re.fullmatch(r"Solve for x: (\d+)x \+ (\d+) = (\d+)", prompt)
    if equation:
        coefficient, added, total = map(int, equation.groups())
        if coefficient == 0:
            return None
        return Fraction(total - added, coefficient)

    area = re.fullmatch(
        r"What is the area of a rectangle with length (\d+)m and width (\d+)m\?",
        prompt,
    )
    if area:
        length, width = map(int, area.groups())
        return Fraction(length * width)

    return None


def number_tokens(text):
    values = []
    for raw in re.findall(r"-?\$?\d[\d,]*(?:\.\d+)?", text):
        cleaned = raw.replace("$", "").replace(",", "")
        if cleaned in {"", "-", "."}:
            continue
        try:
            values.append(Fraction(cleaned))
        except (ValueError, ZeroDivisionError):
            continue
    return values


def grade_math(response, expected):
    if expected is None or not response:
        return False, None
    found = number_tokens(response)
    matched = expected in found
    shown = None if not found else str(found[-1])
    return matched, shown


def first_python_block(text):
    fenced = re.findall(r"```python\s*\n(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        return fenced[0]
    plain = re.findall(r"```\s*\n(.*?)```", text, flags=re.DOTALL)
    for block in plain:
        try:
            ast.parse(block)
        except SyntaxError:
            continue
        return block
    return None


def task_name(prompt):
    match = re.search(r"(?:that |to )(.+?)(?: and return the result)?\.$", prompt)
    return match.group(1) if match else None


HARNESS_HEADER = (
    "import ast\n"
    "snippet = __SNIPPET__\n"
    "task = __TASK__\n"
    "tree = ast.parse(snippet)\n"
    "defined = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]\n"
    "if len(defined) != 1:\n"
    '    raise SystemExit("expected exactly one top-level function")\n'
    "ns = {}\n"
    'exec(compile(tree, "snippet.py", "exec"), ns, ns)\n'
    "fn = ns[defined[0]]\n"
    "failures = []\n"
)

HARNESS_CHECKS = r'''
def check(name, got, expected):
    if got != expected:
        failures.append(f"{name}: got {got!r}, expected {expected!r}")

if task == "reverse a string":
    check("hello", fn("hello"), "olleh")
    check("empty", fn(""), "")
    check("unicode", fn("a b"), "b a")
elif task == "find the maximum element in a list":
    check("nums", fn([3, 1, 4]), 4)
    check("neg", fn([-5, -1, -9]), -1)
    check("single", fn([7]), 7)
elif task == "check if a number is prime":
    check("2", bool(fn(2)), True)
    check("1", bool(fn(1)), False)
    check("9", bool(fn(9)), False)
    check("29", bool(fn(29)), True)
    check("0", bool(fn(0)), False)
elif task == "calculate factorial of n":
    check("0", fn(0), 1)
    check("1", fn(1), 1)
    check("5", fn(5), 120)
elif task == "merge two sorted lists":
    check("basic", list(fn([1, 3], [2, 4])), [1, 2, 3, 4])
    check("left-empty", list(fn([], [1])), [1])
    check("dupes", list(fn([1, 1], [1])), [1, 1, 1])
elif task == "count vowels in a string":
    check("basic", fn("Hello"), 2)
    check("none", fn("rhythm"), 0)
    check("upper", fn("AEIOU"), 5)
elif task == "find the sum of digits in a number":
    check("123", fn(123), 6)
    check("0", fn(0), 0)
    check("905", fn(905), 14)
elif task == "remove duplicates from a list":
    check("basic", list(fn([1, 2, 2, 3])), [1, 2, 3])
    check("empty", list(fn([])), [])
    check("order", list(fn([3, 1, 3, 2])), [3, 1, 2])
else:
    raise SystemExit("unknown task")

if failures:
    print("\n".join(failures))
    raise SystemExit(1)
print("pass")
'''


def build_program(block, task):
    header = HARNESS_HEADER.replace("__SNIPPET__", repr(block)).replace("__TASK__", repr(task))
    return header + HARNESS_CHECKS


def grade_code(response, task):
    block = first_python_block(response or "")
    if not block or not task:
        return False, "no fenced python block"
    program = build_program(block, task)
    try:
        completed = subprocess.run(
            DOCKER_COMMAND,
            input=program,
            capture_output=True,
            text=True,
            timeout=DOCKER_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return False, "timeout"
    except FileNotFoundError:
        return False, "docker not installed"
    if "cannot connect to the docker daemon" in completed.stderr.lower():
        return False, "docker daemon not running"
    detail = (completed.stdout + completed.stderr).strip().splitlines()
    tail = detail[-1] if detail else f"exit {completed.returncode}"
    return completed.returncode == 0, tail[:300]


def grade_reasoning(response, expected):
    if expected not in {"A", "B", "C", "D"} or not response:
        return False, None
    match = re.search(r"\b([ABCD])\b", response)
    shown = match.group(1) if match else None
    return shown == expected, shown


def main():
    prompts = load_by_id(PROMPTS)
    small = load_by_id(CACHE / "groq-20b_responses.jsonl")
    large = load_by_id(CACHE / "groq-120b_responses.jsonl")
    judged = load_by_id(CACHE / "judge_results.jsonl")

    graded = []
    ungraded = []
    counts = {
        "math_pass_small": 0,
        "math_pass_large": 0,
        "code_pass_small": 0,
        "code_pass_large": 0,
        "chat_copied": 0,
        "reasoning_ungraded": 0,
        "unknown_math": 0,
        "unknown_code": 0,
    }

    for prompt_id, prompt_row in prompts.items():
        category = prompt_row["category"]
        if category == "chat":
            row = judged.get(prompt_id)
            if row:
                graded.append(row)
                counts["chat_copied"] += 1
            continue
        if category == "reasoning":
            expected = prompt_row.get("answer")
            if expected not in {"A", "B", "C", "D"} or prompt_id not in small or prompt_id not in large:
                ungraded.append({
                    "id": prompt_id,
                    "category": category,
                    "reason": "No answer letter or no cached response for both models.",
                })
                counts["reasoning_ungraded"] += 1
                continue
            small_pass, small_answer = grade_reasoning(small[prompt_id]["response"], expected)
            large_pass, large_answer = grade_reasoning(large[prompt_id]["response"], expected)
            counts["reasoning_pass_small"] = counts.get("reasoning_pass_small", 0) + int(small_pass)
            counts["reasoning_pass_large"] = counts.get("reasoning_pass_large", 0) + int(large_pass)
            graded.append({
                "id": prompt_id,
                "category": category,
                "prompt": prompt_row["prompt"],
                "small_score": 5 if small_pass else 1,
                "large_score": 5 if large_pass else 1,
                "small_pass": small_pass,
                "large_pass": large_pass,
                "is_hard": large_pass and not small_pass,
                "small_answer": small_answer,
                "large_answer": large_answer,
                "answers_match": small_pass == large_pass,
                "expected": expected,
                "judge_reasoning": None,
                "judge_model": None,
                "grader": "arc_letter_exact_match",
                "pass_threshold": PASS_THRESHOLD,
            })
            continue

        small_row = small[prompt_id]
        large_row = large[prompt_id]
        if category == "math":
            expected = expected_math(prompt_row["prompt"])
            if expected is None:
                counts["unknown_math"] += 1
                continue
            small_pass, small_answer = grade_math(small_row["response"], expected)
            large_pass, large_answer = grade_math(large_row["response"], expected)
            counts["math_pass_small"] += int(small_pass)
            counts["math_pass_large"] += int(large_pass)
            grader = "deterministic_exact_arithmetic"
            expected_value = str(expected)
        elif category == "code":
            task = task_name(prompt_row["prompt"])
            if task is None:
                counts["unknown_code"] += 1
                continue
            small_pass, small_answer = grade_code(small_row["response"], task)
            large_pass, large_answer = grade_code(large_row["response"], task)
            counts["code_pass_small"] += int(small_pass)
            counts["code_pass_large"] += int(large_pass)
            grader = "hidden_tests_docker_network_none"
            expected_value = task
        else:
            continue

        graded.append({
            "id": prompt_id,
            "category": category,
            "prompt": prompt_row["prompt"],
            "small_score": 5 if small_pass else 1,
            "large_score": 5 if large_pass else 1,
            "small_pass": small_pass,
            "large_pass": large_pass,
            "is_hard": large_pass and not small_pass,
            "small_answer": small_answer,
            "large_answer": large_answer,
            "answers_match": small_pass == large_pass,
            "expected": expected_value,
            "judge_reasoning": None,
            "judge_model": None,
            "grader": grader,
            "pass_threshold": PASS_THRESHOLD,
        })

    order = {row["id"]: index for index, row in enumerate(prompts.values())}
    graded.sort(key=lambda row: order[row["id"]])
    with OUT.open("w", encoding="utf-8") as handle:
        for row in graded:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    if ungraded:
        with UNGRADED.open("w", encoding="utf-8") as handle:
            for row in ungraded:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    elif UNGRADED.exists():
        UNGRADED.unlink()

    print(json.dumps({
        "graded_rows": len(graded),
        "ungraded_rows": len(ungraded),
        "counts": counts,
        "hard": sum(1 for row in graded if row.get("is_hard")),
    }, indent=2))


if __name__ == "__main__":
    main()
