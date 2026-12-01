// Front end for the Intelligent Multi-Tier LLM Router demo.
//
// Try it   -> POSTs to the Worker (/route).
// Results  -> renders web/results.json, which is generated from committed
//             benchmark data by evaluation/final_report.py. The Results tab
//             never calls the network model; it only reads committed numbers.

// Deployed Worker base URL (see docs/ops.md). If it is blank the Try-it tab
// explains that the API is not configured instead of showing a raw error
// (CLAUDE.md demo rule).
const ROUTER_API = "https://llm-router.nerry-axl.workers.dev";

const $ = (sel) => document.querySelector(sel);

// ---- Tabs -----------------------------------------------------------------

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    const name = tab.dataset.tab;
    $("#panel-try").hidden = name !== "try";
    $("#panel-results").hidden = name !== "results";
    if (name === "results") loadResults();
  });
});

// ---- Try it ---------------------------------------------------------------

const promptEl = $("#prompt");
const counterEl = $("#counter");
promptEl.addEventListener("input", () => {
  counterEl.textContent = `${promptEl.value.length} / 1200`;
});

function renderBudget(budget) {
  const box = $("#budget");
  box.hidden = false;
  box.innerHTML =
    `Budget today (approximate): <b>${budget.visitor_remaining}</b> of ` +
    `${budget.per_visitor_cap} for you, <b>${budget.global_remaining}</b> of ` +
    `${budget.global_cap} for everyone.`;
}

function renderOutput(data) {
  const box = $("#output");
  box.hidden = false;
  const routed = data.routed_to || "unknown";
  const cls = routed === "small" ? "small" : routed === "large" ? "large" : "fallback";
  const bits = [`<span class="badge ${cls}">${routed}</span>`];
  if (typeof data.hard_probability === "number") {
    bits.push(`<span class="muted">hard-probability ${data.hard_probability}</span>`);
  }
  if (typeof data.latency_ms === "number") {
    bits.push(`<span class="muted">${data.latency_ms} ms</span>`);
  }
  if (data.tokens) bits.push(`<span class="muted">${data.tokens} tokens</span>`);
  if (data.reason) bits.push(`<span class="muted">${data.reason}</span>`);

  box.innerHTML = `${bits.join(" &nbsp; ")}<pre></pre>`;
  box.querySelector("pre").textContent = data.answer || "(no answer)";
}

$("#ask").addEventListener("click", async () => {
  const box = $("#output");
  const btn = $("#ask");
  const prompt = promptEl.value.trim();
  if (!prompt) return;

  if (!ROUTER_API) {
    box.hidden = false;
    box.innerHTML =
      '<span class="badge fallback">offline</span><p class="notice">' +
      "The routing API is not configured on this deployment. The classifier " +
      "code, weights and guardrails live in the repository; see the Results tab " +
      "for the measured behaviour.</p>";
    return;
  }

  btn.disabled = true;
  box.hidden = false;
  box.textContent = "Routing…";
  try {
    const resp = await fetch(`${ROUTER_API}/route`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt }),
    });
    const data = await resp.json();
    if (data.budget) renderBudget(data.budget);
    if (!resp.ok) {
      box.innerHTML = `<span class="badge fallback">error</span><p class="notice"></p>`;
      box.querySelector(".notice").textContent = data.error || "Request failed.";
      return;
    }
    renderOutput(data);
  } catch {
    box.innerHTML =
      '<span class="badge fallback">unreachable</span><p class="notice">' +
      "Could not reach the routing API. Please try again later.</p>";
  } finally {
    btn.disabled = false;
  }
});

// ---- Results --------------------------------------------------------------

function esc(s) {
  return String(s).replace(/[&<>"]/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}
const pct = (x) => `${(x * 100).toFixed(1)}%`;

function policyTable(rows) {
  const head =
    "<tr><th>Policy</th><th class='num'>Escalated</th><th class='num'>Pass rate</th>" +
    "<th class='num'>95% interval</th><th class='num'>Retention</th>" +
    "<th class='num'>Hard caught</th><th class='num'>USD / 1K</th></tr>";
  const body = rows.map((r) => {
    const ci = `${pct(r.quality_ci_low)}–${pct(r.quality_ci_high)}`;
    const hard = r.hard_total ? `${r.hard_caught} / ${r.hard_total}` : "—";
    return `<tr class="${r.on_pareto_frontier ? "frontier" : ""}">
      <td>${esc(r.policy)}</td>
      <td class="num">${pct(r.escalated_share)}</td>
      <td class="num">${pct(r.quality_pass_rate)}</td>
      <td class="num">${ci}</td>
      <td class="num">${pct(r.quality_retention)}</td>
      <td class="num">${hard}</td>
      <td class="num">$${r.usd_per_1k_queries.toFixed(4)}</td>
    </tr>`;
  }).join("");
  return `<table>${head}${body}</table>`;
}

function mixesTable(rows) {
  const head =
    "<tr><th>Easy/hard mix</th><th class='num'>Escalated</th>" +
    "<th class='num'>USD / 1K</th><th class='num'>Saving vs always-large</th>" +
    "<th class='num'>Retention</th></tr>";
  const body = rows.map((r) => `<tr>
      <td>${esc(r.mix)}</td>
      <td class="num">${pct(r.escalated_share)}</td>
      <td class="num">$${r.usd_per_1k_queries.toFixed(4)}</td>
      <td class="num">${pct(r.saving_vs_always_large)}</td>
      <td class="num">${pct(r.quality_retention)}</td>
    </tr>`).join("");
  return `<table>${head}${body}</table>`;
}

async function loadResults() {
  const body = $("#results-body");
  if (body.dataset.loaded) return;
  try {
    const resp = await fetch("./results.json", { cache: "no-cache" });
    const r = await resp.json();
    body.classList.remove("muted");
    body.innerHTML = `
      <p class="verdict">${esc(r.verdict)}</p>
      <h2>Cost vs quality</h2>
      <p class="muted">${r.scored_prompts} prompts scored,
        ${r.hard_positives} of them hard (small fails, large passes). Rows
        highlighted are on the Pareto frontier.</p>
      ${policyTable(r.policies)}
      <p class="muted">70/30 held-out subset, shown on its own per-1K basis and
        kept out of the frontier above (a smaller subset is not comparable
        row-for-row with the full set):</p>
      ${policyTable([r.holdout])}
      <h2>Saving by difficulty mix</h2>
      <p class="muted">Replayed offline against the cached answers; no extra API
        calls. The price ratio is exactly 2.0, so no policy can exceed a 50% saving.</p>
      ${mixesTable(r.mixes)}
      <h2>Classifier and overhead</h2>
      <table>
        <tr><th>Metric</th><th class="num">Value</th></tr>
        <tr><td>PR-AUC, 5-fold out-of-fold</td><td class="num">${r.classifier.pr_auc_cv_oof.toFixed(4)}</td></tr>
        <tr><td>PR-AUC, 70/30 holdout</td><td class="num">${r.classifier.pr_auc_holdout.toFixed(4)}</td></tr>
        <tr><td>Base rate (hard share)</td><td class="num">${r.classifier.base_rate.toFixed(4)}</td></tr>
        <tr><td>Router inference p50</td><td class="num">${r.latency.p50_ms.toFixed(4)} ms</td></tr>
        <tr><td>Router inference p95</td><td class="num">${r.latency.p95_ms.toFixed(4)} ms</td></tr>
      </table>
      <h2>Prices</h2>
      <p class="muted">Read ${esc(r.prices.read_on)}; the Groq console is authoritative.</p>
      <table>
        <tr><th>Model</th><th class="num">Input / 1M</th><th class="num">Output / 1M</th></tr>
        <tr><td>${esc(r.prices.small_model)}</td><td class="num">$${r.prices.small_input.toFixed(3)}</td><td class="num">$${r.prices.small_output.toFixed(3)}</td></tr>
        <tr><td>${esc(r.prices.large_model)}</td><td class="num">$${r.prices.large_input.toFixed(3)}</td><td class="num">$${r.prices.large_output.toFixed(3)}</td></tr>
      </table>
      <p class="notice">${esc(r.caveat)}</p>`;
    body.dataset.loaded = "1";
  } catch {
    body.textContent = "Results could not be loaded.";
  }
}
