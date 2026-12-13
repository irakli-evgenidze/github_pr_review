const $ = (selector) => document.querySelector(selector);
const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[ch]));

function safeGithubUrl(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" && parsed.hostname === "github.com" ? parsed.href : null;
  } catch { return null; }
}

function setMessage(text, kind = "error") {
  const box = $("#message");
  box.textContent = text;
  box.className = `message ${kind === "info" ? "info" : ""}`;
  box.hidden = !text;
}

function setBusy(busy) {
  $("#load-github").disabled = busy;
  $("#load-demo").disabled = busy;
  $("#load-github").textContent = busy ? "Loading…" : "Load from GitHub";
}

function titleMarkup(row, source) {
  const title = escapeHtml(row.title);
  const href = source === "github" ? safeGithubUrl(row.url) : null;
  return href
    ? `<a class="pr-title" href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${title}</a>`
    : `<span class="pr-title plain">${title}</span>`;
}

function renderReady(row, position, source) {
  const reasons = row.reasons.slice(1).filter((x) => !x.startsWith("Mergeability is not yet known"));
  const relevant = reasons.length ? reasons : ["No additional priority signals"];
  const details = relevant.map((reason) => `<li>${escapeHtml(reason)}</li>`).join("");
  const c = row.components;
  return `<tr>
    <td class="pr-number">${position}</td>
    <td>${titleMarkup(row, source)}<span class="pr-meta">#${row.number} · ${escapeHtml(row.author)} · ${escapeHtml(row.base_ref)}</span></td>
    <td><span class="score" aria-label="Score ${row.score}">${Number(row.score).toFixed(1)}</span></td>
    <td><ul class="reason-list">${details}</ul><div class="components">U ${c.U} · O ${c.O} · A ${c.A} · C ${c.C}</div></td>
  </tr>`;
}

function renderOther(row, source) {
  return `<article class="other-card">
    <span class="badge ${escapeHtml(row.state)}">${escapeHtml(row.state_label)}</span>
    <h3>${titleMarkup(row, source)}</h3>
    <p>#${row.number} · ${escapeHtml(row.author)} · ${escapeHtml(row.reasons[0])}</p>
  </article>`;
}

function render(data) {
  for (const state of ["ready", "waiting", "blocked", "draft"]) {
    $(`#count-${state}`).textContent = data.counts[state] ?? 0;
  }
  const ready = data.rows.filter((x) => x.state === "ready");
  const other = data.rows.filter((x) => x.state !== "ready");
  $("#ready-body").innerHTML = ready.length
    ? ready.map((row, i) => renderReady(row, i + 1, data.source)).join("")
    : `<tr><td colspan="4">No pull requests are ready for review.</td></tr>`;
  $("#other-list").innerHTML = other.length
    ? other.map((row) => renderOther(row, data.source)).join("")
    : `<div class="empty">No pull requests are waiting or blocked.</div>`;
  const source = data.source === "demo" ? "Sample demo data" : "Live GitHub data";
  const limit = data.api_rate_remaining != null ? ` · API requests remaining: ${data.api_rate_remaining}` : "";
  $("#source-note").textContent = `${source} · ${data.repo} · ${data.rows.length} PR${limit}`;
}

async function load(url) {
  setBusy(true);
  setMessage("");
  try {
    const response = await fetch(url, { headers: { "Accept": "application/json" } });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
    render(data);
    if (data.source === "github" && data.rows.length === 0) setMessage("No open pull requests were found in this repository.", "info");
  } catch (error) {
    setMessage(`Could not load data: ${error.message}`);
  } finally {
    setBusy(false);
  }
}

$("#repo-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const repo = $("#repo").value.trim();
  const limit = $("#limit").value;
  load(`/api/github?repo=${encodeURIComponent(repo)}&limit=${encodeURIComponent(limit)}`);
});
$("#load-demo").addEventListener("click", () => load("/api/demo"));
load("/api/demo");
