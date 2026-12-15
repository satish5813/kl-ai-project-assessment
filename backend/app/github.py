"""Read-only GitHub access: who the user is, their repositories, branches and head commits."""
import os
import re
import subprocess

import httpx

from . import config

API = "https://api.github.com"
LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")


class GitHubError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _headers(token: str | None) -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "project-assessment-platform"}
    use = token or config.GITHUB_TOKEN
    if use:
        headers["Authorization"] = f"Bearer {use}"
    return headers


def _get(path: str, token: str | None = None, params: dict | None = None):
    try:
        response = httpx.get(f"{API}{path}", headers=_headers(token), params=params, timeout=20)
    except httpx.HTTPError as exc:
        raise GitHubError(503, "GitHub could not be reached. Try again in a few minutes.") from exc
    if response.status_code == 404:
        raise GitHubError(404, "Not found on GitHub. Check the name, and that the repository is public.")
    if response.status_code in (403, 429) and response.headers.get("x-ratelimit-remaining") == "0":
        raise GitHubError(429, "GitHub's hourly request limit was reached. Try again later.")
    if response.status_code >= 400:
        raise GitHubError(502, f"GitHub answered with an error ({response.status_code}).")
    return response.json()


def get_user(login: str) -> dict:
    if not LOGIN_RE.match(login):
        raise GitHubError(400, "That is not a valid GitHub username.")
    data = _get(f"/users/{login}")
    return {"login": data["login"], "name": data.get("name")}


def token_user(token: str) -> dict:
    data = _get("/user", token)
    return {"login": data["login"], "name": data.get("name")}


def list_repos(login: str, token: str | None = None) -> list[dict]:
    if token:
        items = _get("/user/repos", token, {"per_page": 100, "sort": "pushed", "affiliation": "owner"})
    else:
        items = _get(f"/users/{login}/repos", None, {"per_page": 100, "sort": "pushed"})
    return [
        {
            "full_name": item["full_name"],
            "description": item.get("description") or "",
            "default_branch": item.get("default_branch"),
            "pushed_at": item.get("pushed_at"),
            "language": item.get("language"),
            "size_kb": item.get("size", 0),
            "private": item.get("private", False),
            "fork": item.get("fork", False),
        }
        for item in items
    ]


def repo_info(full_name: str, token: str | None = None) -> dict:
    if not REPO_RE.match(full_name):
        raise GitHubError(400, "That is not a valid repository name.")
    try:
        item = _get(f"/repos/{full_name}", token)
    except GitHubError as exc:
        if exc.status != 429:
            raise
        _ls_remote(full_name)  # still proves the repository exists and is readable
        return {"full_name": full_name, "default_branch": None, "size_kb": 0, "private": False, "fork": False,
                "parent": None}
    return {
        "full_name": item["full_name"],
        "default_branch": item.get("default_branch"),
        "size_kb": item.get("size", 0),
        "private": item.get("private", False),
        "fork": item.get("fork", False),
        "parent": (item.get("parent") or {}).get("full_name"),
    }


def has_code(full_name: str, token: str | None = None) -> bool:
    """False only when GitHub says the repository has no code in any language. Unknown counts as code."""
    try:
        return bool(_get(f"/repos/{full_name}/languages", token))
    except GitHubError as exc:
        if exc.status == 429:
            return True
        raise


def list_branches(full_name: str, token: str | None = None) -> list[dict]:
    if not REPO_RE.match(full_name):
        raise GitHubError(400, "That is not a valid repository name.")
    if not token:
        return _ls_remote(full_name)  # plain git: no hourly API limit for public repositories
    items = _get(f"/repos/{full_name}/branches", token, {"per_page": 100})
    return [{"name": item["name"], "sha": item["commit"]["sha"]} for item in items]


def _ls_remote(full_name: str) -> list[dict]:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    try:
        done = subprocess.run(["git", "ls-remote", "--heads", f"https://github.com/{full_name}.git"],
                              capture_output=True, text=True, timeout=40, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitHubError(503, "GitHub could not be reached. Try again in a few minutes.") from exc
    if done.returncode != 0:
        raise GitHubError(404, "Not found on GitHub. Check the name, and that the repository is public.")
    rows = [line.split("\t", 1) for line in done.stdout.splitlines() if "\trefs/heads/" in line]
    return [{"name": ref.removeprefix("refs/heads/"), "sha": sha} for sha, ref in rows][:200]


def commit_author_login(full_name: str, sha: str, token: str | None = None) -> str | None:
    try:
        item = _get(f"/repos/{full_name}/commits/{sha}", token)
    except GitHubError:
        return None
    return (item.get("author") or {}).get("login")


def exchange_code(code: str) -> str:
    try:
        response = httpx.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={"client_id": config.GITHUB_CLIENT_ID, "client_secret": config.GITHUB_CLIENT_SECRET, "code": code},
            timeout=20,
        )
    except httpx.HTTPError as exc:
        raise GitHubError(503, "GitHub could not be reached. Try again in a few minutes.") from exc
    token = response.json().get("access_token")
    if not token:
        raise GitHubError(400, "GitHub did not accept the sign-in. Try connecting again.")
    return token
