# ADR 0002 — Grade untrusted model code inside a network-less container

- **Status:** Accepted
- **Date:** 2026-12-01
- **Deciders:** repo owner

## Context

The code category grades model-written Python by running it against hidden
tests. That code is untrusted and can be hostile: it may `os.system`, open
sockets, read files, fork, or loop forever. CLAUDE.md hard constraint 5 says:
never run model-generated or untrusted code on the host — use an isolated
container with no network.

## Options

1. **Run the snippet in the host Python process** (`exec`/`subprocess` on the
   host). Fastest, and what an earlier version of the grader did — but a hostile
   snippet runs with the developer's privileges and network access. Rejected.
2. **Docker container with no network, read-only root, user `nobody`, and
   resource caps.** Untrusted code runs in a throwaway sandbox.
3. **A dedicated sandbox service** (gVisor, Firecracker, a hosted judge). More
   isolation, but a paid dependency or an external service. Rejected for the
   free-tier constraint.

## Decision

Option 2. `evaluation/grade_deterministic.py` runs each snippet with:

```
docker run --rm --interactive \
  --network=none --read-only --tmpfs /tmp:size=16m \
  --memory=128m --cpus=0.5 --pids-limit=64 --user=nobody \
  python:3.12-alpine python -I -
```

The program is fed on stdin (`--interactive` + `python -I -`), so no host file
is written. The harness is inlined into the program because `python -` already
owns stdin. No network, no writable root filesystem, a small tmpfs, capped CPU,
memory and process count, and an unprivileged user.

## Consequences and cost

- **Cost:** $0; Docker Desktop is required locally to grade the code category.
- **Isolation:** a hostile snippet cannot reach the network, the host filesystem
  or the network of other processes, and cannot exhaust the host.
- **Verification:** re-grading with isolation reproduced the previous host-run
  counts exactly (368 rows, 12 hard), which shows the grading never depended on
  network access — the isolation changed nothing about the labels.
- If the grader cannot reach the Docker daemon it returns a grading error for
  that row rather than silently falling back to the host.
