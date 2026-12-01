// Cloudflare Worker: route each prompt to a small or large Groq model.
//
// Routes by a TF-IDF + logistic-regression classifier trained in Python and
// exported to weights.json (see worker/classifier.js and train/export_weights.py).
// Model ids, prices and free-tier limits come from worker/config.json, which
// train/export_weights.py generates from config.py (no provider values here).
//
// Guardrails (CLAUDE.md "Demo guardrails"):
//   - input length limit
//   - per-visitor daily cap and global daily cap with a reserved headroom
//   - KV counters are eventually consistent, so budgets are approximate
//   - recorded-examples fallback when the budget is spent or Groq errors
//   - privacy notice on every response, no raw IP stored (hashed only)
//
// Endpoints:
//   GET  /            info + privacy notice
//   GET  /health      liveness
//   GET  /budget      remaining budget for this visitor today
//   POST /route       { prompt } -> routed answer + routing metadata
//
// Bindings (see wrangler.toml):
//   GROQ_API_KEY  secret
//   ROUTER_KV     KV namespace for daily counters

import weights from "./weights.json";
import config from "./config.json";
import examples from "./fallback_examples.json";
import { Classifier } from "./classifier.js";

const GROQ_URL = "https://api.groq.com/openai/v1/chat/completions";
const MAX_OUTPUT_TOKENS = 512;
const MODEL_TIMEOUT_MS = 25_000;
const TTL_SECONDS = 60 * 60 * 48; // counters self-expire after 2 days
const classifier = new Classifier(weights);
const g = config.demo_guardrails;

const PRIVACY_NOTICE =
  "This is a research demo. Prompts are sent to Groq to be answered and are " +
  "not stored by this service. A one-way hash of your IP is used only to count " +
  "your daily quota. Do not submit personal, confidential, or sensitive data.";

function cors(origin) {
  return {
    "Access-Control-Allow-Origin": origin || "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Max-Age": "86400",
  };
}

function json(body, status, origin) {
  return new Response(JSON.stringify(body, null, 2), {
    status: status || 200,
    headers: { "Content-Type": "application/json", ...cors(origin) },
  });
}

async function sha256Hex(text) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function visitorId(request, body) {
  const supplied = body && typeof body.visitor_id === "string" ? body.visitor_id.trim() : "";
  const raw = supplied || request.headers.get("cf-connecting-ip") || "anonymous";
  return sha256Hex(raw);
}

function today() {
  return new Date().toISOString().slice(0, 10);
}

async function readCounter(kv, key) {
  const value = await kv.get(key);
  return value ? parseInt(value, 10) || 0 : 0;
}

async function bumpCounter(kv, key) {
  // Read-modify-write; KV is eventually consistent, so counts are approximate.
  const next = (await readCounter(kv, key)) + 1;
  await kv.put(key, String(next), { expirationTtl: TTL_SECONDS });
  return next;
}

function pickExample(prompt) {
  // Deterministic pick so the same prompt gets the same fallback.
  let h = 0;
  for (let i = 0; i < prompt.length; i++) h = (h * 31 + prompt.charCodeAt(i)) >>> 0;
  return examples[h % examples.length];
}

async function callGroq(model, prompt, env) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), MODEL_TIMEOUT_MS);
  try {
    const resp = await fetch(GROQ_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${env.GROQ_API_KEY}`,
      },
      body: JSON.stringify({
        model,
        messages: [{ role: "user", content: prompt }],
        max_tokens: MAX_OUTPUT_TOKENS,
        temperature: 0.2,
      }),
      signal: controller.signal,
    });
    if (!resp.ok) {
      return { error: `groq ${resp.status}` };
    }
    const data = await resp.json();
    const answer = data?.choices?.[0]?.message?.content ?? "";
    const usage = data?.usage ?? {};
    return { answer, usage };
  } catch (err) {
    return { error: err.name === "AbortError" ? "groq timeout" : "groq unreachable" };
  } finally {
    clearTimeout(timer);
  }
}

function fallbackResponse(prompt, reason, budget, origin, startedAt) {
  const example = pickExample(prompt);
  return json(
    {
      answer: example.answer,
      routed_to: "recorded-example",
      reason,
      source_prompt: example.prompt,
      latency_ms: Date.now() - startedAt,
      // Kept on the fallback paths so the "budget left today" indicator does
      // not disappear exactly when the visitor needs it most.
      budget,
      notice: PRIVACY_NOTICE,
    },
    200,
    origin,
  );
}

async function handleRoute(request, env, origin) {
  const startedAt = Date.now();

  let body;
  try {
    body = await request.json();
  } catch {
    return json({ error: "Body must be JSON with a 'prompt' string." }, 400, origin);
  }

  const prompt = typeof body.prompt === "string" ? body.prompt.trim() : "";
  if (!prompt) {
    return json({ error: "Please provide a non-empty 'prompt'." }, 400, origin);
  }
  if (prompt.length > g.max_prompt_chars) {
    return json(
      { error: `Prompt too long. Limit is ${g.max_prompt_chars} characters.` },
      413,
      origin,
    );
  }

  const vid = await visitorId(request, body);
  const day = today();
  const globalKey = `budget:global:${day}`;
  const visitorKey = `budget:visitor:${vid}:${day}`;
  const globalCap = Math.floor(g.global_daily_queries * (1 - g.reserve_fraction));

  const globalUsed = await readCounter(env.ROUTER_KV, globalKey);
  const visitorUsed = await readCounter(env.ROUTER_KV, visitorKey);
  const budget = {
    global_remaining: Math.max(0, globalCap - globalUsed),
    visitor_remaining: Math.max(0, g.per_visitor_daily_queries - visitorUsed),
  };

  if (globalUsed >= globalCap) {
    return fallbackResponse(prompt, "global daily budget spent", budget, origin, startedAt);
  }
  if (visitorUsed >= g.per_visitor_daily_queries) {
    return fallbackResponse(prompt, "per-visitor daily cap reached", budget, origin, startedAt);
  }

  const { probability, hard } = classifier.predict(prompt);
  const modelKey = hard ? "large" : "small";
  const modelId = config.models[modelKey];

  const result = await callGroq(modelId, prompt, env);
  if (result.error) {
    return fallbackResponse(prompt, result.error, budget, origin, startedAt);
  }

  const globalAfter = await bumpCounter(env.ROUTER_KV, globalKey);
  const visitorAfter = await bumpCounter(env.ROUTER_KV, visitorKey);

  return json(
    {
      answer: result.answer,
      routed_to: modelKey,
      model: modelId,
      hard_probability: Number(probability.toFixed(4)),
      reason: hard ? "classifier flagged this as hard" : "classifier flagged this as easy",
      latency_ms: Date.now() - startedAt,
      tokens: result.usage?.total_tokens ?? null,
      budget: {
        global_remaining: Math.max(0, globalCap - globalAfter),
        visitor_remaining: Math.max(0, g.per_visitor_daily_queries - visitorAfter),
      },
      notice: PRIVACY_NOTICE,
    },
    200,
    origin,
  );
}

async function handleBudget(request, env, origin) {
  const vid = await visitorId(request, null);
  const day = today();
  const globalCap = Math.floor(g.global_daily_queries * (1 - g.reserve_fraction));
  const globalUsed = await readCounter(env.ROUTER_KV, `budget:global:${day}`);
  const visitorUsed = await readCounter(env.ROUTER_KV, `budget:visitor:${vid}:${day}`);
  return json(
    {
      date: day,
      global_remaining: Math.max(0, globalCap - globalUsed),
      global_cap: globalCap,
      visitor_remaining: Math.max(0, g.per_visitor_daily_queries - visitorUsed),
      per_visitor_cap: g.per_visitor_daily_queries,
      approximate: true,
      notice: PRIVACY_NOTICE,
    },
    200,
    origin,
  );
}

export default {
  async fetch(request, env) {
    const origin = request.headers.get("Origin") || "*";
    const url = new URL(request.url);

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: cors(origin) });
    }

    try {
      if (url.pathname === "/health") {
        return json({ status: "ok" }, 200, origin);
      }
      if (url.pathname === "/budget" && request.method === "GET") {
        return handleBudget(request, env, origin);
      }
      if (url.pathname === "/route" && request.method === "POST") {
        return handleRoute(request, env, origin);
      }
      if (url.pathname === "/" || url.pathname === "") {
        return json(
          {
            service: "intelligent-multi-tier-llm-router",
            endpoints: ["GET /health", "GET /budget", "POST /route {prompt}"],
            routing: "TF-IDF + logistic regression -> small (openai/gpt-oss-20b) or large (openai/gpt-oss-120b)",
            notice: PRIVACY_NOTICE,
          },
          200,
          origin,
        );
      }
      return json({ error: "Not found" }, 404, origin);
    } catch (err) {
      // Never leak a raw error page (demo rule).
      return json({ error: "Unexpected error. Please try again." }, 500, origin);
    }
  },
};
