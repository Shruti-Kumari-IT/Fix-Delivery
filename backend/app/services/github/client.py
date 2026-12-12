"""Minimal GitHub REST client. Uses a user-supplied token (fine-grained PAT or OAuth token); never passwords.

Required token permissions for a fine-grained PAT on the selected repositories:
  Contents: Read and write, Pull requests: Read and write, Metadata: Read.
"""
from __future__ import annotations

import base64
import re
from pathlib import Path

import httpx

from ...config import get_settings

settings = get_settings()
REPO_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,100}/[A-Za-z0-9_.\-]{1,100}$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9_.\-/]{1,200}$")


class GitHubError(RuntimeError):
    pass


class GitHubClient:
    def __init__(self, token: str):
        self.http = httpx.Client(
            base_url=settings.github_api_url, timeout=30, follow_redirects=True,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "FixDelivery/1.0"},
        )

    def _req(self, method: str, url: str, **kw) -> httpx.Response:
        try:
            r = self.http.request(method, url, **kw)
        except httpx.HTTPError as e:
            raise GitHubError(f"GitHub request failed: {e}") from e
        if r.status_code >= 400:
            msg = r.json().get("message", r.text[:200]) if "json" in r.headers.get("content-type", "") else r.text[:200]
            raise GitHubError(f"GitHub {r.status_code}: {msg}")
        return r

    @staticmethod
    def check_repo(full_name: str) -> str:
        if not REPO_RE.match(full_name or ""):
            raise GitHubError("Repository must look like owner/name")
        return full_name

    def user(self) -> dict:
        r = self._req("GET", "/user")
        return {"login": r.json()["login"], "scopes": r.headers.get("x-oauth-scopes", "fine-grained")}

    def repos(self) -> list[dict]:
        r = self._req("GET", "/user/repos", params={"per_page": 100, "sort": "updated"})
        return [{"full_name": x["full_name"], "private": x["private"], "default_branch": x["default_branch"],
                 "language": x.get("language"), "updated_at": x.get("updated_at"), "html_url": x["html_url"]}
                for x in r.json()]

    def repo(self, full_name: str) -> dict:
        return self._req("GET", f"/repos/{self.check_repo(full_name)}").json()

    def download_zip(self, full_name: str, ref: str, dest: Path) -> None:
        if not BRANCH_RE.match(ref):
            raise GitHubError("Invalid branch name")
        r = self._req("GET", f"/repos/{self.check_repo(full_name)}/zipball/{ref}")
        if len(r.content) > settings.max_upload_mb * 1024 * 1024 * 4:
            raise GitHubError("Repository archive is too large")
        dest.write_bytes(r.content)

    def create_pull_request(self, full_name: str, base: str, branch: str, files: dict[str, str], title: str,
                            body: str, commit_message: str) -> dict:
        full_name = self.check_repo(full_name)
        if not BRANCH_RE.match(base) or not BRANCH_RE.match(branch):
            raise GitHubError("Invalid branch name")
        base_sha = self._req("GET", f"/repos/{full_name}/git/ref/heads/{base}").json()["object"]["sha"]
        self._req("POST", f"/repos/{full_name}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": base_sha})
        last_commit = base_sha
        for path, content in files.items():
            existing = self.http.get(f"/repos/{full_name}/contents/{path}", params={"ref": branch})
            payload = {"message": commit_message, "branch": branch,
                       "content": base64.b64encode(content.encode()).decode()}
            if existing.status_code == 200:
                payload["sha"] = existing.json()["sha"]
            res = self._req("PUT", f"/repos/{full_name}/contents/{path}", json=payload).json()
            last_commit = res["commit"]["sha"]
        pr = self._req("POST", f"/repos/{full_name}/pulls",
                       json={"title": title, "head": branch, "base": base, "body": body, "maintainer_can_modify": True}).json()
        return {"number": pr["number"], "url": pr["html_url"], "state": pr["state"], "commit_sha": last_commit}

    def pull_request(self, full_name: str, number: int) -> dict:
        pr = self._req("GET", f"/repos/{self.check_repo(full_name)}/pulls/{int(number)}").json()
        return {"state": "merged" if pr.get("merged") else pr["state"], "url": pr["html_url"],
                "mergeable_state": pr.get("mergeable_state"), "head_sha": pr["head"]["sha"]}
