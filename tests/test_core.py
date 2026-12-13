import json
from datetime import datetime
from pathlib import Path

from app.core import analyze, classify


FIXTURE = json.loads((Path(__file__).resolve().parents[1] / "data" / "demo_prs.json").read_text(encoding="utf-8"))
NOW = datetime.fromisoformat(FIXTURE["reference_time"].replace("Z", "+00:00"))


def test_demo_queue_is_explainable_and_deterministic():
    result = analyze(FIXTURE["pull_requests"], repo=FIXTURE["repo"], source="demo", now=NOW)
    assert result["counts"] == {"ready": 6, "waiting": 0, "blocked": 2, "draft": 1}
    ready = [row for row in result["rows"] if row["state"] == "ready"]
    assert [row["number"] for row in ready] == [101, 105, 107, 106, 108, 102]
    assert ready[0]["score"] == 78.9
    assert ready[0]["components"] == {"U": 1.0, "O": 0.5, "A": 0.571, "C": 1.0}
    assert any("#106" in reason for reason in ready[0]["reasons"])


def test_branch_boundary_prevents_false_overlap():
    prs = [dict(x) for x in FIXTURE["pull_requests"]]
    prs[1]["files"] = ["src/auth/session.py"]
    prs[1]["base_ref"] = "release"
    result = analyze(prs, repo="demo/review-queue", source="demo", now=NOW)
    row = next(x for x in result["rows"] if x["number"] == 102)
    assert row["components"]["O"] == 0
    assert row["overlap"] == []


def test_non_ready_prs_never_receive_a_score():
    for number, state in [(103, "blocked"), (104, "draft"), (109, "blocked")]:
        pr = next(x for x in FIXTURE["pull_requests"] if x["number"] == number)
        assert classify(pr)[0] == state
    result = analyze(FIXTURE["pull_requests"], repo="demo/review-queue", source="demo", now=NOW)
    assert all(row["score"] is None for row in result["rows"] if row["state"] != "ready")


def test_pending_ci_is_waiting_not_failed():
    pr = dict(FIXTURE["pull_requests"][0], checks="pending")
    assert classify(pr)[0] == "waiting"
