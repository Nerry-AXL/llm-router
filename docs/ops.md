# Operations — monitoring, deploy, rollback

Everything here is free-tier. Commands assume the repo root unless noted.

## What runs where

| Component | Runtime | Free-tier ceiling |
|---|---|---|
| Worker API (`worker/`) | Cloudflare Workers | ~100k req/day, 10 ms CPU/req (VERIFY current docs) |
| UI (`web/`) | Cloudflare Pages | free static hosting |
| Counters | Workers KV | eventual consistency (ADR 0003) |
| Models | Groq API | 200k tokens/day, 30 req/min per model |
| Pipeline | local Python | n/a |

## Monitoring

- **Worker:** `wrangler tail` streams live logs; Workers observability is enabled
  in `wrangler.toml`. Errors are caught and returned as generic JSON, so watch
  the logs, not the response body, for causes.
- **Budget:** `GET /budget` returns remaining global and per-visitor quota for
  today; the UI shows it after each answer. The counter keys are
  `budget:global:<date>` and `budget:visitor:<hash>:<date>`.
- **Provider limits:** watch for 429s. The Worker degrades to the recorded-example
  fallback and reports `reason: "groq <status>"`; a rise in that reason means the
  free tier is being approached.
- **Pipeline:** graders print per-row progress; the judge caches every result to
  `evaluation/cache/judge_results.jsonl`, so a re-run resumes instead of
  re-spending tokens.

## Deploy

One command per component. The Worker:

```bash
cd worker
npx wrangler login                                  # browser auth, once
npx wrangler kv namespace create ROUTER_KV          # paste id into wrangler.toml
npx wrangler secret put GROQ_API_KEY                # paste the key (never committed)
node ../train/parity_check.mjs                      # gate: JS must match Python
npx wrangler deploy
```

The UI (Cloudflare Pages, static):

```bash
# via dashboard: connect the repo, set the build output dir to web/
# or via CLI:
npx wrangler pages deploy web --project-name llm-router
```

After deploy, put the Worker URL in `web/app.js` (`ROUTER_API`) and re-deploy Pages.

`docker compose up` (see `docker-compose.yml`) reproduces the offline pipeline:
parity check, inference benchmark, and the final report.

### Live deployment (2026-12-01, free plan)

| Item | Value |
|---|---|
| Worker | `https://llm-router.nerry-axl.workers.dev` |
| Pages UI | `https://llm-router-46z.pages.dev` (project `llm-router`, branch `main`) |
| KV namespace | `ROUTER_KV` — `4ae82dad744149bc8806f5706249c8dc` |
| Secret | `GROQ_API_KEY` set via `wrangler secret put` (never committed) |

Smoke-tested at deploy time: `GET /health` → `{"status":"ok"}`; `GET /budget` →
`global_cap 120` (= `floor(150 × 0.8)`) and `per_visitor_cap 5`; `POST /route`
returned `routed_to: "small"`, `hard_probability 0.1915`, `latency_ms 610`,
`tokens 299` and a decremented budget. The 6th request from the same visitor
returned `routed_to: "recorded-example"`, `reason: "per-visitor daily cap
reached"` with HTTP 200 — the cap and the fallback both work, and no raw error
page is ever returned.

## Rollback

- **Worker:** `wrangler rollback` reverts to the previous deployment; or
  `git revert <sha> && npx wrangler deploy`.
- **Pages:** redeploy the previous commit, or use the dashboard's rollback.
- **Model routing:** the classifier ships as `worker/weights.json`; reverting
  that file and redeploying reverts the routing decisions.
- **Kill switch:** unset the `GROQ_API_KEY` secret to make the Worker fall back
  to recorded examples entirely (no provider spend).

## Secrets

- Local: `.env` (git-ignored). Template: `.env.example`.
- Worker: `wrangler secret put GROQ_API_KEY`.
- Rotation: create a new key in the Groq console, `wrangler secret put` the new
  value, update `.env`, then revoke the old key. `gitleaks detect` must stay clean.

## Budget tuning

`config.py` holds limits and prices; `train/export_weights.py` regenerates
`worker/config.json` from it. To change the demo caps, edit
`demo_guardrails` in `export_weights.py`, re-run it, and redeploy. Keep
`global_daily_queries × (1 − reserve_fraction)` below the provider ceiling.

## Known operational limits (VERIFY before relying on them)

- Worker CPU ceiling (10 ms) and daily request cap.
- KV eventual consistency.
- Durable Objects free-plan availability (would give exact counters).
- Groq limits and prices are dated readings, not the console.
