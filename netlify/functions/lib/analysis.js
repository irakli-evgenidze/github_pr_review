const RULES = {
  high_labels: ["urgent", "priority:high", "p0", "p1"],
  medium_labels: ["priority:medium", "p2"],
  critical_paths: ["src/auth/*", "src/payments/*", "db/migrations/*", ".github/workflows/*"],
  weights: { urgency: 0.35, overlap: 0.25, age: 0.20, critical: 0.20 },
  age_cap_days: 7,
};
const LABELS = { ready: "Ready for review", waiting: "Waiting for CI", blocked: "Needs action", draft: "Draft" };
const ORDER = { ready: 0, waiting: 1, blocked: 2, draft: 3 };

function matchesPath(path, pattern) {
  const escaped = pattern.replace(/[|\\{}()[\]^$+?.]/g, "\\$&").replace(/\*/g, ".*");
  return new RegExp(`^${escaped}$`).test(path);
}

function classify(pr) {
  if (pr.draft) return ["draft", "The author marked this pull request as a draft"];
  if (pr.mergeable === false) return ["blocked", "GitHub currently reports this pull request as unmergeable"];
  if (pr.checks === "failure") return ["blocked", "CI checks failed"];
  if (pr.checks === "pending") return ["waiting", "CI checks are still running"];
  return ["ready", "Review can begin"];
}

function analyze(prs, { repo, source, now = new Date(), rules = RULES }) {
  const rows = prs.map((pr) => {
    const [state, stateReason] = classify(pr);
    const files = [...new Set(pr.files || [])].sort();
    const sharedUnion = new Set();
    const overlap = prs.filter((other) => other.number !== pr.number && other.base_ref === pr.base_ref)
      .map((other) => {
        const shared = files.filter((file) => (other.files || []).includes(file));
        shared.forEach((file) => sharedUnion.add(file));
        return { number: other.number, files: shared };
      }).filter((entry) => entry.files.length).sort((a, b) => a.number - b.number);
    const lowered = (pr.labels || []).map((label) => label.toLowerCase());
    const high = rules.high_labels.filter((label) => lowered.includes(label)).sort();
    const medium = rules.medium_labels.filter((label) => lowered.includes(label)).sort();
    const urgency = high.length ? 1 : medium.length ? 0.5 : 0;
    const urgencyReason = high.length ? `High-priority label: ${high[0]}` : medium.length ? `Medium-priority label: ${medium[0]}` : null;
    const overlapValue = sharedUnion.size / Math.max(1, files.length);
    const readyAt = pr.ready_at || pr.created_at || now.toISOString();
    const waitingDays = Math.max(0, (now.getTime() - new Date(readyAt).getTime()) / 86400000);
    const age = Math.min(1, waitingDays / rules.age_cap_days);
    const criticalFiles = files.filter((path) => rules.critical_paths.some((pattern) => matchesPath(path, pattern))).sort();
    const critical = criticalFiles.length ? 1 : 0;
    const w = rules.weights;
    const score = state === "ready" ? Math.round(1000 * (w.urgency * urgency + w.overlap * overlapValue + w.age * age + w.critical * critical)) / 10 : null;
    const reasons = [stateReason];
    if (urgencyReason) reasons.push(urgencyReason);
    if (overlap.length) reasons.push(`Shared files with PR ${overlap.map((item) => `#${item.number}`).join(", ")}`);
    if (state === "ready" && waitingDays >= 1) reasons.push(`Waiting for review for about ${waitingDays.toFixed(1)} days`);
    if (criticalFiles.length) reasons.push(`Critical path: ${criticalFiles[0]}`);
    if (["none", "unknown"].includes(pr.checks)) reasons.push("No CI result is visible; verify manually");
    if (pr.mergeable == null) reasons.push("Mergeability is not yet known");
    if (pr.files_complete === false) reasons.push("The file list is incomplete; some overlap may be missing");
    if (pr.ready_at_estimated) reasons.push("The review waiting time is estimated");
    return {
      number: pr.number, title: pr.title, url: pr.url, author: pr.author || "unknown",
      base_ref: pr.base_ref || "", created_at: pr.created_at || null, draft: !!pr.draft,
      checks: pr.checks || "unknown", mergeable: pr.mergeable ?? null, labels: pr.labels || [],
      files, files_complete: pr.files_complete !== false, overlap, state, state_label: LABELS[state], score,
      components: { U: urgency, O: Math.round(overlapValue * 1000) / 1000, A: Math.round(age * 1000) / 1000, C: critical },
      waiting_days: Math.round(waitingDays * 10) / 10, reasons,
    };
  });
  rows.sort((a, b) => ORDER[a.state] - ORDER[b.state] || (b.score || 0) - (a.score || 0) || b.waiting_days - a.waiting_days || a.number - b.number);
  return {
    repo, source, generated_at: now.toISOString().replace(".000Z", "+00:00"), rules,
    counts: Object.fromEntries(Object.keys(ORDER).map((name) => [name, rows.filter((row) => row.state === name).length])),
    rows,
  };
}

module.exports = { analyze, RULES };
