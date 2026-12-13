"""Pure, explainable prioritization logic shared by demo and live data."""

from __future__ import annotations

from datetime import datetime, timezone
from fnmatch import fnmatch
from typing import Any


DEFAULT_RULES = {
    "high_labels": ["urgent", "priority:high", "p0", "p1"],
    "medium_labels": ["priority:medium", "p2"],
    "critical_paths": [
        "src/auth/*",
        "src/payments/*",
        "db/migrations/*",
        ".github/workflows/*",
    ],
    "weights": {"urgency": 0.35, "overlap": 0.25, "age": 0.20, "critical": 0.20},
    "age_cap_days": 7,
}

STATE_LABELS = {
    "ready": "Ready for review",
    "waiting": "Waiting for CI",
    "blocked": "Needs action",
    "draft": "Draft",
}


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def classify(pr: dict[str, Any]) -> tuple[str, str]:
    """Review readiness is separate from permission to merge."""
    if pr.get("draft"):
        return "draft", "The author marked this pull request as a draft"
    if pr.get("mergeable") is False:
        return "blocked", "GitHub currently reports this pull request as unmergeable"
    if pr.get("checks") == "failure":
        return "blocked", "CI checks failed"
    if pr.get("checks") == "pending":
        return "waiting", "CI checks are still running"
    return "ready", "Review can begin"


def _urgency(labels: list[str], rules: dict[str, Any]) -> tuple[float, str | None]:
    lowered = {x.casefold() for x in labels}
    high = lowered.intersection(x.casefold() for x in rules["high_labels"])
    medium = lowered.intersection(x.casefold() for x in rules["medium_labels"])
    if high:
        return 1.0, f"High-priority label: {sorted(high)[0]}"
    if medium:
        return 0.5, f"Medium-priority label: {sorted(medium)[0]}"
    return 0.0, None


def _critical_files(files: list[str], rules: dict[str, Any]) -> list[str]:
    return sorted({path for path in files if any(fnmatch(path, pat) for pat in rules["critical_paths"])})


def analyze(
    prs: list[dict[str, Any]],
    *,
    repo: str,
    source: str,
    now: datetime | None = None,
    rules: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a stable queue, blocked groups, and component-level explanations."""
    now = now or datetime.now(timezone.utc)
    rules = rules or DEFAULT_RULES
    rows: list[dict[str, Any]] = []

    for pr in prs:
        state, state_reason = classify(pr)
        files = sorted(set(pr.get("files") or []))
        peers = [
            other for other in prs
            if other["number"] != pr["number"]
            and other.get("base_ref") == pr.get("base_ref")
        ]
        overlap = []
        shared_union: set[str] = set()
        for other in peers:
            shared = sorted(set(files).intersection(other.get("files") or []))
            if shared:
                shared_union.update(shared)
                overlap.append({"number": other["number"], "files": shared})
        overlap.sort(key=lambda x: x["number"])

        urgency, urgency_reason = _urgency(pr.get("labels") or [], rules)
        overlap_value = len(shared_union) / max(1, len(files))
        ready_at = _dt(pr.get("ready_at")) or _dt(pr.get("created_at")) or now
        waiting_days = max(0.0, (now - ready_at).total_seconds() / 86400)
        age = min(1.0, waiting_days / rules["age_cap_days"])
        critical_files = _critical_files(files, rules)
        critical = float(bool(critical_files))
        weights = rules["weights"]
        score = round(100 * (
            weights["urgency"] * urgency
            + weights["overlap"] * overlap_value
            + weights["age"] * age
            + weights["critical"] * critical
        ), 1) if state == "ready" else None

        reasons = [state_reason]
        if urgency_reason:
            reasons.append(urgency_reason)
        if overlap:
            others = ", ".join(f"#{item['number']}" for item in overlap)
            reasons.append(f"Shared files with PR {others}")
        if state == "ready" and waiting_days >= 1:
            reasons.append(f"Waiting for review for about {waiting_days:.1f} days")
        if critical_files:
            reasons.append(f"Critical path: {critical_files[0]}")
        if pr.get("checks") in ("none", "unknown"):
            reasons.append("No CI result is visible; verify manually")
        if pr.get("mergeable") is None:
            reasons.append("Mergeability is not yet known")
        if not pr.get("files_complete", True):
            reasons.append("The file list is incomplete; some overlap may be missing")
        if pr.get("ready_at_estimated"):
            reasons.append("The review waiting time is estimated")

        rows.append({
            "number": pr["number"],
            "title": pr["title"],
            "url": pr["url"],
            "author": pr.get("author") or "unknown",
            "base_ref": pr.get("base_ref") or "",
            "created_at": pr.get("created_at"),
            "draft": bool(pr.get("draft")),
            "checks": pr.get("checks") or "unknown",
            "mergeable": pr.get("mergeable"),
            "labels": pr.get("labels") or [],
            "files": files,
            "files_complete": pr.get("files_complete", True),
            "overlap": overlap,
            "state": state,
            "state_label": STATE_LABELS[state],
            "score": score,
            "components": {"U": urgency, "O": round(overlap_value, 3), "A": round(age, 3), "C": critical},
            "waiting_days": round(waiting_days, 1),
            "reasons": reasons,
        })

    order = {"ready": 0, "waiting": 1, "blocked": 2, "draft": 3}
    rows.sort(key=lambda r: (order[r["state"]], -(r["score"] or 0), -r["waiting_days"], r["number"]))
    return {
        "repo": repo,
        "source": source,
        "generated_at": now.isoformat(),
        "rules": rules,
        "counts": {name: sum(r["state"] == name for r in rows) for name in order},
        "rows": rows,
    }
