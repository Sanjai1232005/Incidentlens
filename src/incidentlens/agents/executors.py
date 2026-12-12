"""The real actions behind the approval step: a GitHub issue and a postmortem file.

They only ever run from the workflow's `execute` node, after a human approved that exact
proposal (see agents/actions.py for the rules). Extra safety here:

- The issue goes to the one repository in GITHUB_DEMO_REPO; nothing in a proposal can pick
  another one. Without both GITHUB_TOKEN and GITHUB_DEMO_REPO it stays a dry run.
- Each action runs at most once per investigation. The issue body ends with a hidden marker
  naming the run, which is looked up first; the postmortem is one file per run.
- Proposal text derives from telemetry, so it is untrusted: @mentions are defused before
  posting, otherwise a log line could notify strangers.
- Postmortems are written outside knowledge/: the knowledge base is train-split only.
"""

import re
from pathlib import Path
from typing import Any

import httpx

from incidentlens.agents.actions import ActionExecutor, ActionResult, DryRunExecutor
from incidentlens.agents.schemas import ActionProposal
from incidentlens.config import Settings
from incidentlens.data.paths import ROOT

POSTMORTEM_DIR = ROOT / "var" / "postmortems"
REPO_PATTERN = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")
RUN_ID_PATTERN = re.compile(r"[A-Za-z0-9-]{1,80}")
ZERO_WIDTH_SPACE = "​"


class ActionError(RuntimeError):
    pass


def defuse_mentions(text: str) -> str:
    """'@name' -> '@<zero-width space>name': reads the same, notifies nobody."""
    return re.sub(r"@(?=[A-Za-z0-9])", "@" + ZERO_WIDTH_SPACE, text)


class GitHubIssueExecutor:
    def __init__(
        self,
        token: str,
        repo: str,
        base_url: str = "https://api.github.com",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not REPO_PATTERN.fullmatch(repo):
            raise ValueError("GITHUB_DEMO_REPO must look like owner/name")
        self.repo = repo
        self._client = httpx.Client(
            base_url=base_url, timeout=15, transport=transport,
            headers={"Authorization": f"Bearer {token}", "User-Agent": "incident-rca-agent",
                     "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"},
        )  # fmt: skip

    def _call(self, method: str, **kw: Any) -> Any:
        r = self._client.request(method, f"/repos/{self.repo}/issues", **kw)
        if not r.is_success:  # GitHub's message only: never echo request headers
            try:
                message = r.json().get("message", "")
            except ValueError:
                message = ""
            raise ActionError(f"GitHub answered {r.status_code}: {message}"[:300])
        return r.json()

    def execute(self, run_id: str, proposal: ActionProposal) -> ActionResult:
        marker = f"<!-- incidentlens-run: {run_id} -->"
        # List, not search: GitHub's search index lags by seconds to minutes.
        recent = self._call("GET", params={"state": "all", "per_page": 100})
        issue = next((i for i in recent if marker in (i.get("body") or "")), None)
        existing = issue is not None
        if issue is None:
            # Not retried on failure: a timed-out POST may still have created the issue.
            body = f"{defuse_mentions(proposal.body)}\n\n{marker}"
            issue = self._call("POST", json={"title": defuse_mentions(proposal.title),
                                             "body": body})  # fmt: skip
        return ActionResult(
            kind=proposal.kind, title=proposal.title, status="executed",
            detail={"url": issue["html_url"], "number": issue["number"], "repo": self.repo,
                    "already_existed": existing},
        )  # fmt: skip


class PostmortemExecutor:
    def __init__(self, directory: Path = POSTMORTEM_DIR) -> None:
        self.directory = directory

    def path(self, run_id: str) -> Path:
        if not RUN_ID_PATTERN.fullmatch(run_id):
            raise ActionError("invalid run ID")
        return self.directory / f"{run_id}.md"

    def read(self, run_id: str) -> str | None:
        try:
            return self.path(run_id).read_text(encoding="utf-8")
        except (ActionError, FileNotFoundError):
            return None

    def execute(self, run_id: str, proposal: ActionProposal) -> ActionResult:
        path = self.path(run_id)
        self.directory.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8", newline="\n") as f:  # "x": never overwrite
                f.write(proposal.body)
            existing = False
        except FileExistsError:
            existing = True
        return ActionResult(
            kind=proposal.kind, title=proposal.title, status="executed",
            detail={"file": path.name, "already_existed": existing},
        )  # fmt: skip


class ActionRouter:
    """Sends each approved proposal to the executor for its kind; a kind without one is a
    dry run."""

    def __init__(self, handlers: dict[str, ActionExecutor]) -> None:
        self.handlers = handlers
        self._dry_run = DryRunExecutor()

    def execute(self, run_id: str, proposal: ActionProposal) -> ActionResult:
        return self.handlers.get(proposal.kind, self._dry_run).execute(run_id, proposal)


def build_executor(s: Settings, postmortems: PostmortemExecutor) -> ActionRouter:
    handlers: dict[str, ActionExecutor] = {"postmortem_draft": postmortems}
    if s.github_token and s.github_demo_repo:
        handlers["github_issue"] = GitHubIssueExecutor(s.github_token, s.github_demo_repo)
    return ActionRouter(handlers)


def describe_actions(executor: Any) -> dict[str, str]:
    """What approving each kind will really do, for the approval form."""
    handlers = getattr(executor, "handlers", {})
    github = handlers.get("github_issue")
    return {
        "github_issue": f"Creates a real issue in {github.repo}" if github else "dry run",
        "postmortem_draft": "Saves a Markdown file on the server"
        if "postmortem_draft" in handlers
        else "dry run",
    }
