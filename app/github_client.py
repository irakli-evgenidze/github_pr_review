"""Read-only GitHub REST adapter for public or token-accessible repositories."""

from __future__ import annotations

import os
import re
from typing import Any

import httpx


REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
FAILURES = {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}
PENDING = {"queued", "in_progress", "requested", "waiting", "pending"}


class GitHubAPIError(Exception):
    pass


def valid_repo(repo: str) -> bool:
    if not REPO_PATTERN.fullmatch(repo):
        return False
    owner, name = repo.split("/", 1)
    return owner not in (".", "..") and name not in (".", "..")


def summarize_checks(payload: dict[str, Any]) -> str:
    runs = payload.get("check_runs") or []
    if not runs:
        return "none"
    if any((run.get("conclusion") or "").lower() in FAILURES for run in runs):
        return "failure"
    if any((run.get("status") or "").lower() in PENDING for run in runs):
        return "pending"
    return "success"


class GitHubClient:
    def __init__(self, token: str | None = None, transport: httpx.BaseTransport | None = None):
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "review-queue-bachelor-prototype",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        token = token or os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.http = httpx.Client(
            base_url="https://api.github.com",
            headers=headers,
            timeout=20,
            follow_redirects=True,
            transport=transport,
        )
        self.rate_remaining: str | None = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.http.close()

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            response = self.http.get(path, params=params)
        except httpx.HTTPError as exc:
            raise GitHubAPIError(f"Could not connect to GitHub: {exc}") from exc
        self.rate_remaining = response.headers.get("x-ratelimit-remaining", self.rate_remaining)
        if response.status_code >= 400:
            if response.status_code in (403, 429) and self.rate_remaining == "0":
                raise GitHubAPIError("The GitHub API rate limit is exhausted; try again later or set GITHUB_TOKEN.")
            raise GitHubAPIError(f"GitHub API returned status {response.status_code}: {response.text[:180]}")
        return response.json()

    def fetch(self, repo: str, limit: int = 8) -> list[dict[str, Any]]:
        if not valid_repo(repo):
            raise ValueError("The repository format must be owner/repo")
        if not 1 <= limit <= 15:
            raise ValueError("The limit must be between 1 and 15")

        owner, name = repo.split("/", 1)
        base = f"/repos/{owner}/{name}"
        listed = self._get(f"{base}/pulls", {"state": "open", "per_page": limit, "sort": "created", "direction": "desc"})
        result = []
        for item in listed[:limit]:
            number = item["number"]
            detail = self._get(f"{base}/pulls/{number}")
            changed_count = int(detail.get("changed_files") or 0)
            files: list[str] = []
            page = 1
            # Cap work per PR: a very large diff remains explicitly incomplete.
            while page <= 3:
                batch = self._get(f"{base}/pulls/{number}/files", {"per_page": 100, "page": page})
                files.extend(f["filename"] for f in batch if f.get("filename"))
                if len(batch) < 100 or len(files) >= changed_count:
                    break
                page += 1

            checks = "unknown"
            sha = (detail.get("head") or {}).get("sha")
            if sha:
                try:
                    checks = summarize_checks(self._get(f"{base}/commits/{sha}/check-runs", {"per_page": 100}))
                except GitHubAPIError:
                    # Review remains possible; the dashboard displays an explicit warning.
                    checks = "unknown"

            result.append({
                "number": number,
                "title": detail.get("title") or f"PR #{number}",
                "url": detail.get("html_url") or item.get("html_url"),
                "author": (detail.get("user") or {}).get("login"),
                "base_ref": (detail.get("base") or {}).get("ref"),
                "created_at": detail.get("created_at"),
                "updated_at": detail.get("updated_at"),
                "draft": bool(detail.get("draft")),
                "mergeable": detail.get("mergeable"),
                "checks": checks,
                "labels": [label.get("name", "") for label in detail.get("labels") or []],
                "files": files,
                "files_complete": changed_count <= len(files) and changed_count <= 300,
            })
        return result
