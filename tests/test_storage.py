from datetime import datetime, timedelta, timezone

from app.storage import ReadyStore


def test_ready_time_is_estimated_then_reset_after_a_blocker(tmp_path):
    store = ReadyStore(tmp_path / "state.sqlite")
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    pr = {
        "number": 7,
        "created_at": "2026-12-01T12:00:00Z",
        "draft": False,
        "mergeable": True,
        "checks": "success",
    }

    store.attach_ready_times("owner/repo", [pr], now)
    assert pr["ready_at"] == pr["created_at"]
    assert pr["ready_at_estimated"] is True

    pr["checks"] = "pending"
    store.attach_ready_times("owner/repo", [pr], now + timedelta(days=1))
    pr["checks"] = "success"
    store.attach_ready_times("owner/repo", [pr], now + timedelta(days=2))
    assert pr["ready_at"] == (now + timedelta(days=2)).isoformat()
    assert pr["ready_at_estimated"] is False
