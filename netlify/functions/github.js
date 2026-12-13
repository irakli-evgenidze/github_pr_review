const { analyze } = require("./lib/analysis");
const { json } = require("./lib/http");

const FAILURES = new Set(["failure", "timed_out", "cancelled", "action_required", "startup_failure"]);
const PENDING = new Set(["queued", "in_progress", "requested", "waiting", "pending"]);

function validRepo(value) {
  if (!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(value)) return false;
  return value.split("/").every((part) => part !== "." && part !== "..");
}

function summarizeChecks(payload) {
  const runs = payload.check_runs || [];
  if (!runs.length) return "none";
  if (runs.some((run) => FAILURES.has((run.conclusion || "").toLowerCase()))) return "failure";
  if (runs.some((run) => PENDING.has((run.status || "").toLowerCase()))) return "pending";
  return "success";
}

class GitHubError extends Error {}

async function fetchPullRequests(repo, limit, fetcher = fetch) {
  let rateRemaining = null;
  const headers = {
    Accept: "application/vnd.github+json",
    "User-Agent": "review-queue-bachelor-prototype",
    "X-GitHub-Api-Version": "2022-11-28",
  };
  if (process.env.GITHUB_TOKEN) headers.Authorization = `Bearer ${process.env.GITHUB_TOKEN}`;
  async function get(path, query = {}) {
    const url = new URL(`https://api.github.com${path}`);
    for (const [key, value] of Object.entries(query)) url.searchParams.set(key, String(value));
    let response;
    try { response = await fetcher(url, { headers, signal: AbortSignal.timeout(20000) }); }
    catch (error) { throw new GitHubError(`Could not connect to GitHub: ${error.message}`); }
    rateRemaining = response.headers.get("x-ratelimit-remaining") ?? rateRemaining;
    if (!response.ok) {
      if ([403, 429].includes(response.status) && rateRemaining === "0") {
        throw new GitHubError("The GitHub API rate limit is exhausted; try again later or set GITHUB_TOKEN.");
      }
      throw new GitHubError(`GitHub API returned status ${response.status}`);
    }
    return response.json();
  }

  const base = `/repos/${repo}`;
  const listed = await get(`${base}/pulls`, { state: "open", per_page: limit, sort: "created", direction: "desc" });
  const result = [];
  for (const item of listed.slice(0, limit)) {
    const number = item.number;
    const detail = await get(`${base}/pulls/${number}`);
    const changedCount = Number(detail.changed_files || 0);
    const files = [];
    for (let page = 1; page <= 3; page++) {
      const batch = await get(`${base}/pulls/${number}/files`, { per_page: 100, page });
      files.push(...batch.map((entry) => entry.filename).filter(Boolean));
      if (batch.length < 100 || files.length >= changedCount) break;
    }
    let checks = "unknown";
    const sha = detail.head?.sha;
    if (sha) {
      try { checks = summarizeChecks(await get(`${base}/commits/${sha}/check-runs`, { per_page: 100 })); }
      catch (error) { if (!(error instanceof GitHubError)) throw error; }
    }
    result.push({
      number, title: detail.title || `PR #${number}`, url: detail.html_url || item.html_url,
      author: detail.user?.login || "unknown", base_ref: detail.base?.ref || "",
      created_at: detail.created_at, updated_at: detail.updated_at, draft: !!detail.draft,
      mergeable: detail.mergeable ?? null, checks, labels: (detail.labels || []).map((label) => label.name || ""),
      files, files_complete: changedCount <= files.length && changedCount <= 300,
      ready_at_estimated: true,
    });
  }
  return { result, rateRemaining };
}

exports.handler = async (event) => {
  const repo = (event.queryStringParameters?.repo || "fastapi/fastapi").trim();
  const limit = Number(event.queryStringParameters?.limit || 8);
  if (!validRepo(repo)) return json(400, { detail: "Enter the repository as owner/repo" });
  if (!Number.isInteger(limit) || limit < 1 || limit > 15) return json(400, { detail: "The limit must be between 1 and 15" });
  try {
    const { result, rateRemaining } = await fetchPullRequests(repo, limit);
    return json(200, { ...analyze(result, { repo, source: "github" }), api_rate_remaining: rateRemaining });
  } catch (error) {
    return json(502, { detail: error instanceof GitHubError ? error.message : "Could not load GitHub data" });
  }
};

module.exports.fetchPullRequests = fetchPullRequests;
module.exports.validRepo = validRepo;
module.exports.summarizeChecks = summarizeChecks;
