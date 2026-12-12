"""The real action executors, against a fake GitHub ($0, no network)."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from incidentlens.agents.actions import run_approved
from incidentlens.agents.executors import (
    ActionError,
    GitHubIssueExecutor,
    PostmortemExecutor,
    build_executor,
    defuse_mentions,
    describe_actions,
)
from incidentlens.agents.schemas import ActionProposal
from incidentlens.config import Settings
from incidentlens.data.paths import ROOT

ISSUE = ActionProposal(kind="github_issue", title="cpu in x", body="ping @octocat now")
DRAFT = ActionProposal(kind="postmortem_draft", title="Draft", body="# Draft\n")
TOKEN = "github_pat_fake"


class FakeGitHub:
    def __init__(self) -> None:
        self.issues: list[dict[str, Any]] = []
        self.requests: list[httpx.Request] = []
        self.fail: int | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail:
            return httpx.Response(self.fail, json={"message": "Resource not accessible"})
        if request.method == "GET":
            return httpx.Response(200, json=self.issues)
        n = len(self.issues) + 1
        issue = {**json.loads(request.content), "number": n, "html_url": f"https://gh/i/{n}"}
        self.issues.append(issue)
        return httpx.Response(201, json=issue)


def github(fake: FakeGitHub) -> GitHubIssueExecutor:
    return GitHubIssueExecutor(TOKEN, "me/demo", transport=httpx.MockTransport(fake))


def test_creates_one_issue_per_run() -> None:
    fake = FakeGitHub()
    first = github(fake).execute("multi-1", ISSUE)
    again = github(fake).execute("multi-1", ISSUE)  # e.g. the step is re-run after a crash
    other = github(fake).execute("multi-12", ISSUE)
    assert first.status == "executed" and first.detail["url"] == "https://gh/i/1"
    assert again.detail["already_existed"] and again.detail["number"] == 1
    assert other.detail["number"] == 2 and len(fake.issues) == 2
    assert {r.url.path for r in fake.requests} == {"/repos/me/demo/issues"}


def test_mentions_are_defused() -> None:
    fake = FakeGitHub()
    github(fake).execute("multi-1", ISSUE)
    assert "@octocat" not in fake.issues[0]["body"]
    assert defuse_mentions("a @ b") == "a @ b"


def test_github_errors_are_reported_without_the_token() -> None:
    fake = FakeGitHub()
    fake.fail = 403
    [r] = run_approved(github(fake), "multi-1", [ISSUE])
    assert r.status == "failed" and "403: Resource not accessible" in r.detail["error"]
    assert TOKEN not in r.model_dump_json()


@pytest.mark.parametrize("repo", ["demo", "a/b/c", "../x", "https://github.com/a/b", "a/b?x"])
def test_bad_repo_is_refused(repo: str) -> None:
    with pytest.raises(ValueError):
        GitHubIssueExecutor(TOKEN, repo)


def test_postmortem_is_one_file_per_run_and_never_overwritten(tmp_path: Path) -> None:
    ex = PostmortemExecutor(tmp_path / "pm")
    assert ex.read("multi-1") is None
    assert ex.execute("multi-1", DRAFT).detail == {"file": "multi-1.md", "already_existed": False}
    changed = DRAFT.model_copy(update={"body": "other"})
    assert ex.execute("multi-1", changed).detail["already_existed"]
    assert ex.read("multi-1") == "# Draft\n"
    with pytest.raises(ActionError):
        ex.execute("../escape", DRAFT)
    assert ex.read("../escape") is None


def test_postmortems_stay_out_of_the_knowledge_base() -> None:
    assert not PostmortemExecutor().directory.is_relative_to(ROOT / "knowledge")


def test_github_needs_both_settings(tmp_path: Path) -> None:
    pm = PostmortemExecutor(tmp_path)

    def build(token: str, repo: str) -> Any:
        return build_executor(
            Settings(_env_file=None, github_token=token, github_demo_repo=repo), pm
        )

    assert build("", "me/demo").execute("multi-1", ISSUE).status == "dry_run"
    assert build(TOKEN, "").execute("multi-1", ISSUE).status == "dry_run"
    assert "me/demo" in describe_actions(build(TOKEN, "me/demo"))["github_issue"]
    assert describe_actions(build("", ""))["github_issue"] == "dry run"
