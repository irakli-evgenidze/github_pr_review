"""FastAPI application with a reproducible demo and live GitHub read path."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from .core import analyze
from .github_client import GitHubAPIError, GitHubClient, valid_repo
from .storage import ReadyStore


ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="PR Review Queue", version="0.1.0")


@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/app.css")
def css():
    return FileResponse(ROOT / "static" / "app.css", media_type="text/css")


@app.get("/app.js")
def javascript():
    return FileResponse(ROOT / "static" / "app.js", media_type="text/javascript")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/demo")
def demo():
    fixture = json.loads((ROOT / "data" / "demo_prs.json").read_text(encoding="utf-8"))
    now = datetime.fromisoformat(fixture["reference_time"].replace("Z", "+00:00"))
    return analyze(fixture["pull_requests"], repo=fixture["repo"], source="demo", now=now)


@app.get("/api/github")
def github(repo: str = Query(default="fastapi/fastapi"), limit: int = Query(default=8, ge=1, le=15)):
    repo = repo.strip()
    if not valid_repo(repo):
        raise HTTPException(400, "Enter the repository as owner/repo")
    try:
        with GitHubClient() as client:
            prs = client.fetch(repo, limit)
            remaining = client.rate_remaining
    except (GitHubAPIError, ValueError) as exc:
        raise HTTPException(502, str(exc)) from exc
    db_path = Path(os.environ.get("PR_REVIEW_DB", str(ROOT / "app_state" / "pr_review.sqlite")))
    ReadyStore(db_path).attach_ready_times(repo, prs)
    result = analyze(prs, repo=repo, source="github")
    result["api_rate_remaining"] = remaining
    return result
