from fastapi.testclient import TestClient
import httpx

from app.github_client import GitHubClient, summarize_checks
from app.main import app


def test_demo_endpoint_and_validation():
    client = TestClient(app)
    response = client.get("/api/demo")
    assert response.status_code == 200
    assert response.json()["rows"][0]["number"] == 101
    assert client.get("/api/github", params={"repo": "../unsafe"}).status_code == 400


def test_check_summary_distinguishes_failure_and_pending():
    assert summarize_checks({"check_runs": []}) == "none"
    assert summarize_checks({"check_runs": [{"status": "completed", "conclusion": "failure"}]}) == "failure"
    assert summarize_checks({"check_runs": [{"status": "in_progress", "conclusion": None}]}) == "pending"
    assert summarize_checks({"check_runs": [{"status": "completed", "conclusion": "success"}]}) == "success"


def test_repo_validation_happens_before_network():
    with GitHubClient() as client:
        try:
            client.fetch("invalid repo", 8)
        except ValueError:
            pass
        else:
            assert False, "invalid repository was accepted"


def test_github_adapter_reads_pr_files_and_ci_with_mock_transport():
    def responder(request):
        path = request.url.path
        if path.endswith("/pulls"):
            return httpx.Response(200, json=[{"number": 4}])
        if path.endswith("/pulls/4"):
            return httpx.Response(200, json={
                "number": 4, "title": "A change", "html_url": "https://github.com/o/r/pull/4",
                "user": {"login": "dev"}, "base": {"ref": "main"},
                "head": {"sha": "abc123"}, "changed_files": 1,
                "created_at": "2026-12-01T00:00:00Z", "updated_at": "2026-12-02T00:00:00Z",
                "draft": False, "mergeable": True, "labels": [{"name": "urgent"}],
            })
        if path.endswith("/pulls/4/files"):
            return httpx.Response(200, json=[{"filename": "src/auth/session.py"}])
        if path.endswith("/commits/abc123/check-runs"):
            return httpx.Response(200, json={"check_runs": [{"status": "completed", "conclusion": "success"}]})
        return httpx.Response(404, json={"message": "unexpected endpoint"})

    with GitHubClient(transport=httpx.MockTransport(responder)) as client:
        result = client.fetch("o/r", 1)
    assert result[0]["files"] == ["src/auth/session.py"]
    assert result[0]["checks"] == "success"
    assert result[0]["labels"] == ["urgent"]
    assert result[0]["files_complete"] is True
