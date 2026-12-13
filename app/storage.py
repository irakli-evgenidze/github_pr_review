"""Persist first observed review-ready times without storing source code."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .core import classify


class ReadyStore:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS pr_state (
                    repo TEXT NOT NULL,
                    number INTEGER NOT NULL,
                    state TEXT NOT NULL,
                    ready_at TEXT,
                    estimated INTEGER NOT NULL DEFAULT 0,
                    last_seen_at TEXT NOT NULL,
                    PRIMARY KEY (repo, number)
                )
            """)

    def attach_ready_times(self, repo: str, prs: list[dict[str, Any]], now: datetime | None = None) -> None:
        now = now or datetime.now(timezone.utc)
        timestamp = now.isoformat()
        with sqlite3.connect(self.path) as db:
            for pr in prs:
                state, _ = classify(pr)
                old = db.execute(
                    "SELECT state, ready_at, estimated FROM pr_state WHERE repo=? AND number=?",
                    (repo, pr["number"]),
                ).fetchone()
                if state == "ready":
                    if old and old[0] == "ready" and old[1]:
                        ready_at, estimated = old[1], old[2]
                    elif old:
                        ready_at, estimated = timestamp, 0
                    else:
                        ready_at = pr.get("created_at") or timestamp
                        estimated = 1
                    pr["ready_at"] = ready_at
                    pr["ready_at_estimated"] = bool(estimated)
                else:
                    ready_at, estimated = None, 0
                db.execute(
                    """INSERT INTO pr_state(repo, number, state, ready_at, estimated, last_seen_at)
                    VALUES(?, ?, ?, ?, ?, ?)
                    ON CONFLICT(repo, number) DO UPDATE SET state=excluded.state,
                    ready_at=excluded.ready_at, estimated=excluded.estimated,
                    last_seen_at=excluded.last_seen_at""",
                    (repo, pr["number"], state, ready_at, estimated, timestamp),
                )
