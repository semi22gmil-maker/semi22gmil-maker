#!/usr/bin/env python3
"""Refresh the profile README with public GitHub API and achievement-page data."""

from __future__ import annotations

import html.parser
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USERNAME = os.environ.get("PROFILE_USERNAME", "semi22gmil-maker")
README = Path(__file__).resolve().parents[1] / "README.md"
API_ROOT = "https://api.github.com"
PROFILE_URL = f"https://github.com/{USERNAME}?tab=achievements"


class AchievementParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.achievements: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "img":
            return
        values = dict(attrs)
        alt = values.get("alt") or ""
        src = values.get("src") or ""
        prefix = "Achievement:"
        if alt.startswith(prefix) and src:
            name = alt[len(prefix) :].strip()
            if name:
                self.achievements[name] = urllib.parse.urljoin(PROFILE_URL, src)


def get(url: str, *, github_api: bool = False) -> bytes:
    headers = {"User-Agent": "profile-dashboard-refresh/1.0"}
    token = os.environ.get("GITHUB_TOKEN")
    if github_api:
        headers["Accept"] = "application/vnd.github+json"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    if token and github_api:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def fetch_stats() -> tuple[int, int, int, int]:
    repos: list[dict] = []
    page = 1
    while True:
        url = f"{API_ROOT}/users/{USERNAME}/repos?type=owner&per_page=100&page={page}&sort=updated"
        batch = json.loads(get(url, github_api=True))
        if not isinstance(batch, list):
            raise RuntimeError("GitHub repositories API returned an unexpected response")
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    public_count = len(repos)
    stars = sum(int(repo.get("stargazers_count", 0)) for repo in repos)
    forks = sum(int(repo.get("forks_count", 0)) for repo in repos)

    query = urllib.parse.urlencode({"q": f"is:pr is:merged author:{USERNAME}", "per_page": "1"})
    result = json.loads(get(f"{API_ROOT}/search/issues?{query}", github_api=True))
    merged_prs = int(result["total_count"])
    return public_count, stars, forks, merged_prs


def fetch_achievements() -> list[tuple[str, str]]:
    page = get(PROFILE_URL).decode("utf-8", errors="replace")
    parser = AchievementParser()
    parser.feed(page)
    if not parser.achievements:
        raise RuntimeError("No achievement entries found on the public profile page; leaving README unchanged")
    return sorted(parser.achievements.items(), key=lambda item: item[0].casefold())


def replace_block(text: str, name: str, body: str) -> str:
    start = f"<!-- {name}:START -->"
    end = f"<!-- {name}:END -->"
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.DOTALL)
    replacement = f"{start}\n{body.rstrip()}\n{end}"
    updated, count = pattern.subn(lambda _: replacement, text, count=1)
    if count != 1:
        raise RuntimeError(f"README must contain exactly one generated {name} section")
    return updated


def main() -> int:
    stats = fetch_stats()
    achievements = fetch_achievements()
    repo_count, stars, forks, merged_prs = stats
    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    stats_body = "\n".join(
        [
            "| Public GitHub metric | Current value |",
            "|---|---:|",
            f"| Public repositories | {repo_count:,} |",
            f"| Stars across public repositories | {stars:,} |",
            f"| Forks across public repositories | {forks:,} |",
            f"| Public merged pull requests authored by this account | {merged_prs:,} |",
            "",
            f"_Fetched from GitHub's public API on {updated_at}. Counts can change as repositories and activity change._",
        ]
    )
    image_links = "\n".join(
        f'<a href="{html.escape(PROFILE_URL, quote=True)}"><img src="{html.escape(src, quote=True)}" alt="Achievement: {html.escape(name, quote=True)}" width="72" /></a>'
        for name, src in achievements
    )
    achievement_names = "\n".join(f"- **{name}**" for name, _ in achievements)
    achievement_body = "\n".join(
        [
            '<p align="center">',
            image_links,
            "</p>",
            "",
            achievement_names,
            "",
            f"_Synced from the achievements currently visible on the [public GitHub achievements page]({PROFILE_URL}) on {updated_at}. Only achievements found on that page are listed._",
        ]
    )

    current = README.read_text(encoding="utf-8")
    updated = replace_block(current, "GITHUB_STATS", stats_body)
    updated = replace_block(updated, "GITHUB_ACHIEVEMENTS", achievement_body)
    if updated != current:
        README.write_text(updated, encoding="utf-8")
        print("README dashboard refreshed.")
    else:
        print("README dashboard is already current.")
    print(f"Achievements found: {', '.join(name for name, _ in achievements)}")
    print(f"Public metrics: repositories={repo_count}, stars={stars}, forks={forks}, merged PRs={merged_prs}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, urllib.error.URLError, json.JSONDecodeError, KeyError, RuntimeError) as error:
        print(f"Profile dashboard refresh failed: {error}", file=sys.stderr)
        raise SystemExit(1)
