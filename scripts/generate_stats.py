#!/usr/bin/env python3
"""Generate custom neon dark/light GitHub stats & top languages SVG cards.

Zero third-party dependencies. Uses GitHub GraphQL API when GITHUB_TOKEN is set
(e.g. inside GitHub Actions) and gracefully falls back to the public REST API.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import pathlib
import urllib.error
import urllib.request

USERNAME = os.environ.get("GITHUB_USERNAME", "DPug888")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
ROOT = pathlib.Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

LANG_COLORS_DARK = {
    "Python": "#22d3ee",
    "Solidity": "#a855f7",
    "TypeScript": "#818cf8",
    "JavaScript": "#facc15",
    "Jupyter Notebook": "#f472b6",
    "Java": "#fb923c",
    "HTML": "#38bdf8",
    "CSS": "#c084fc",
    "C++": "#60a5fa",
    "Shell": "#34d399",
}

LANG_COLORS_LIGHT = {
    "Python": "#0891b2",
    "Solidity": "#7c3aed",
    "TypeScript": "#4f46e5",
    "JavaScript": "#ca8a04",
    "Jupyter Notebook": "#db2777",
    "Java": "#ea580c",
    "HTML": "#0284c7",
    "CSS": "#9333ea",
    "C++": "#2563eb",
    "Shell": "#059669",
}

FALLBACK_DARK = ["#22d3ee", "#a855f7", "#818cf8", "#f472b6", "#38bdf8", "#34d399"]
FALLBACK_LIGHT = ["#0891b2", "#7c3aed", "#4f46e5", "#db2777", "#0284c7", "#059669"]

THEMES = {
    "dark": {
        "bg1": "#090d1a",
        "bg2": "#11162b",
        "tile": "#0f162d",
        "tile_border": "#26335c",
        "border_a": "#22d3ee",
        "border_b": "#a855f7",
        "text": "#f1f5f9",
        "sub": "#94a3b8",
        "muted": "#64748b",
        "cyan": "#22d3ee",
        "violet": "#c084fc",
        "indigo": "#818cf8",
        "pink": "#f472b6",
        "track": "#1e293b",
        "glow_opacity": "0.18",
        "glow_filter": True,
    },
    "light": {
        "bg1": "#ffffff",
        "bg2": "#f1f5ff",
        "tile": "#f8faff",
        "tile_border": "#cbd5e1",
        "border_a": "#0891b2",
        "border_b": "#7c3aed",
        "text": "#0f172a",
        "sub": "#475569",
        "muted": "#64748b",
        "cyan": "#0891b2",
        "violet": "#7c3aed",
        "indigo": "#4f46e5",
        "pink": "#db2777",
        "track": "#e2e8f0",
        "glow_opacity": "0.11",
        "glow_filter": False,
    },
}


def http_json(url: str, method: str = "GET", payload: dict | None = None) -> dict | list:
    headers = {
        "User-Agent": f"{USERNAME}-profile-stats",
        "Accept": "application/vnd.github+json",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_graphql(username: str) -> dict:
    query = """
    query($login: String!) {
      user(login: $login) {
        followers { totalCount }
        repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC) {
          totalCount
          nodes {
            name
            isFork
            stargazerCount
            forkCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name }
              }
            }
          }
        }
        pullRequests(first: 1) { totalCount }
        issues(first: 1) { totalCount }
        contributionsCollection {
          contributionCalendar { totalContributions }
          totalCommitContributions
          restrictedContributionsCount
        }
      }
    }
    """
    res = http_json(
        "https://api.github.com/graphql",
        method="POST",
        payload={"query": query, "variables": {"login": username}},
    )
    if "errors" in res:
        raise RuntimeError(f"GraphQL errors: {res['errors']}")
    user = res["data"]["user"]
    repos = user["repositories"]["nodes"]
    own_repos = [r for r in repos if not r["isFork"]]
    fork_repos = [r for r in repos if r["isFork"]]

    lang_bytes: dict[str, int] = {}
    stars = 0
    for r in own_repos:
        stars += r["stargazerCount"]
        if r["name"].lower() == username.lower():
            continue
        for edge in r["languages"]["edges"]:
            name = edge["node"]["name"]
            lang_bytes[name] = lang_bytes.get(name, 0) + edge["size"]

    cc = user["contributionsCollection"]
    contributions = cc["contributionCalendar"]["totalContributions"]
    return {
        "public_repos": user["repositories"]["totalCount"],
        "own_repos": len(own_repos),
        "fork_repos": len(fork_repos),
        "followers": user["followers"]["totalCount"],
        "stars": stars,
        "contributions": contributions,
        "prs": user["pullRequests"]["totalCount"],
        "issues": user["issues"]["totalCount"],
        "languages": lang_bytes,
        "source": "graphql",
    }


def fetch_rest(username: str) -> dict:
    user = http_json(f"https://api.github.com/users/{username}")
    repos = http_json(f"https://api.github.com/users/{username}/repos?per_page=100&type=owner")
    own_repos = [r for r in repos if not r.get("fork")]
    fork_repos = [r for r in repos if r.get("fork")]

    lang_bytes: dict[str, int] = {}
    stars = 0
    for r in own_repos:
        stars += int(r.get("stargazers_count", 0))
        if r["name"].lower() == username.lower():
            continue
        try:
            langs = http_json(r["languages_url"])
            for k, v in langs.items():
                lang_bytes[k] = lang_bytes.get(k, 0) + int(v)
        except (urllib.error.HTTPError, urllib.error.URLError):
            continue

    return {
        "public_repos": int(user.get("public_repos", len(repos))),
        "own_repos": len(own_repos),
        "fork_repos": len(fork_repos),
        "followers": int(user.get("followers", 0)),
        "stars": stars,
        "contributions": None,
        "prs": None,
        "issues": None,
        "languages": lang_bytes,
        "source": "rest",
    }


def fmt_num(n: int) -> str:
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)


def render_stats_card(data: dict, mode: str) -> str:
    t = THEMES[mode]
    updated = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    if data["contributions"] is not None:
        fourth_label = "CONTRIBUTIONS"
        fourth_val = fmt_num(data["contributions"])
        fourth_sub = f'{data["prs"]} PRs · {data["issues"]} issues'
    else:
        fourth_label = "ORIGINAL REPOS"
        fourth_val = fmt_num(data["own_repos"])
        fourth_sub = "non-fork builds"

    tiles = [
        ("PUBLIC REPOS", fmt_num(data["public_repos"]), f'{data["own_repos"]} own · {data["fork_repos"]} OSS forks', t["cyan"]),
        ("FOLLOWERS", fmt_num(data["followers"]), "GitHub network", t["violet"]),
        ("STARS EARNED", fmt_num(data["stars"]), "across own repos", t["indigo"]),
        (fourth_label, fourth_val, fourth_sub, t["pink"]),
    ]

    glow_def = (
        """<filter id="glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="2.5" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>"""
        if t["glow_filter"]
        else ""
    )
    dot_filter = ' filter="url(#glow)"' if t["glow_filter"] else ""

    tile_svgs = []
    positions = [(22, 62), (226, 62), (22, 140), (226, 140)]
    for (label, value, sub, accent), (x, y) in zip(tiles, positions):
        tile_svgs.append(
            f"""  <rect x="{x}" y="{y}" width="192" height="66" rx="10" fill="{t['tile']}" stroke="{t['tile_border']}" stroke-width="1"/>
  <rect x="{x}" y="{y + 12}" width="3" height="42" rx="1.5" fill="{accent}"/>
  <text class="mono" x="{x + 14}" y="{y + 20}" font-size="9.5" font-weight="600" fill="{t['muted']}" letter-spacing="0.9">{html.escape(label)}</text>
  <text class="sans" x="{x + 14}" y="{y + 44}" font-size="23" font-weight="800" fill="{t['text']}">{html.escape(value)}</text>
  <text class="mono" x="{x + 14}" y="{y + 58}" font-size="9.5" fill="{t['sub']}">{html.escape(sub)}</text>"""
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 440 246" width="440" height="246" role="img" aria-label="GitHub statistics for {html.escape(USERNAME)}">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['bg1']}"/>
      <stop offset="100%" stop-color="{t['bg2']}"/>
    </linearGradient>
    <linearGradient id="border" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['border_a']}" stop-opacity="0.6"/>
      <stop offset="100%" stop-color="{t['border_b']}" stop-opacity="0.5"/>
    </linearGradient>
    <radialGradient id="spot" cx="12%" cy="8%" r="70%">
      <stop offset="0%" stop-color="{t['border_a']}" stop-opacity="{t['glow_opacity']}"/>
      <stop offset="100%" stop-color="{t['border_a']}" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="clip"><rect x="0" y="0" width="440" height="246" rx="16"/></clipPath>
    {glow_def}
  </defs>
  <style>
    .sans {{ font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, Helvetica, Arial, sans-serif; }}
    .mono {{ font-family: ui-monospace, 'Cascadia Code', 'SFMono-Regular', Menlo, Consolas, monospace; }}
    @keyframes blink {{ 0%, 100% {{ opacity: 0.45; }} 50% {{ opacity: 1; }} }}
    .led {{ animation: blink 2.8s ease-in-out infinite; }}
  </style>
  <g clip-path="url(#clip)">
    <rect x="0" y="0" width="440" height="246" fill="url(#bg)"/>
    <rect x="0" y="0" width="440" height="246" fill="url(#spot)"/>
    <rect x="0" y="0" width="440" height="3" fill="url(#border)"/>
  </g>
  <text class="sans" x="24" y="34" font-size="16" font-weight="700" fill="{t['text']}">GitHub Telemetry</text>
  <text class="mono" x="24" y="49" font-size="10" fill="{t['cyan']}" letter-spacing="0.8">@{html.escape(USERNAME.upper())} · LIVE SNAPSHOT</text>
  <circle class="led" cx="412" cy="30" r="3.5" fill="{t['cyan']}"{dot_filter}/>
{chr(10).join(tile_svgs)}
  <line x1="22" y1="220" x2="418" y2="220" stroke="{t['tile_border']}" stroke-width="0.8" stroke-opacity="0.7"/>
  <text class="mono" x="24" y="235" font-size="9.5" fill="{t['muted']}">auto-updated via GitHub Actions</text>
  <text class="mono" x="416" y="235" text-anchor="end" font-size="9.5" fill="{t['muted']}">sync {updated}</text>
  <rect x="0.75" y="0.75" width="438.5" height="244.5" rx="15.5" fill="none" stroke="url(#border)" stroke-width="1.4"/>
</svg>
"""


def render_langs_card(data: dict, mode: str) -> str:
    t = THEMES[mode]
    cmap = LANG_COLORS_DARK if mode == "dark" else LANG_COLORS_LIGHT
    palette = FALLBACK_DARK if mode == "dark" else FALLBACK_LIGHT

    items = sorted(data["languages"].items(), key=lambda kv: kv[1], reverse=True)
    if not items:
        items = [("Python", 1)]

    top = items[:5]
    other_bytes = sum(v for _, v in items[5:])
    if other_bytes > 0:
        top.append(("Other", other_bytes))

    total = sum(v for _, v in top) or 1
    entries = []
    for idx, (name, size) in enumerate(top):
        pct = (size / total) * 100.0
        color = cmap.get(name, palette[idx % len(palette)])
        entries.append((name, pct, color))

    # Donut ring geometry
    cx, cy, r = 92, 134, 52
    circ = 2.0 * math.pi * r
    ring_segs = []
    offset = 0.0
    gap = 2.4 if len(entries) > 1 else 0.0
    for name, pct, color in entries:
        seg_len = max(0.0, (pct / 100.0) * circ - gap)
        ring_segs.append(
            f'  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" stroke-width="13" '
            f'stroke-dasharray="{seg_len:.2f} {circ - seg_len:.2f}" stroke-dashoffset="{-offset:.2f}" '
            f'stroke-linecap="butt" transform="rotate(-90 {cx} {cy})"/>'
        )
        offset += (pct / 100.0) * circ

    # Right-side legend + progress bars
    legend_svgs = []
    start_y = 74
    step_y = 26
    bar_x = 178
    bar_w = 236
    for i, (name, pct, color) in enumerate(entries):
        y = start_y + i * step_y
        fill_w = max(4.0, (pct / 100.0) * bar_w)
        label = name if len(name) <= 18 else name[:16] + "…"
        legend_svgs.append(
            f"""  <circle cx="{bar_x + 4}" cy="{y + 1}" r="3.8" fill="{color}"/>
  <text class="sans" x="{bar_x + 14}" y="{y + 5}" font-size="11.5" font-weight="600" fill="{t['text']}">{html.escape(label)}</text>
  <text class="mono" x="{bar_x + bar_w}" y="{y + 5}" text-anchor="end" font-size="10.5" fill="{t['sub']}">{pct:.1f}%</text>
  <rect x="{bar_x}" y="{y + 10}" width="{bar_w}" height="4.5" rx="2.25" fill="{t['track']}"/>
  <rect x="{bar_x}" y="{y + 10}" width="{fill_w:.2f}" height="4.5" rx="2.25" fill="{color}"/>"""
        )

    glow_def = (
        """<filter id="glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="2.5" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>"""
        if t["glow_filter"]
        else ""
    )
    dot_filter = ' filter="url(#glow)"' if t["glow_filter"] else ""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 440 246" width="440" height="246" role="img" aria-label="Top programming languages for {html.escape(USERNAME)}">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['bg1']}"/>
      <stop offset="100%" stop-color="{t['bg2']}"/>
    </linearGradient>
    <linearGradient id="border" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['border_b']}" stop-opacity="0.6"/>
      <stop offset="100%" stop-color="{t['border_a']}" stop-opacity="0.5"/>
    </linearGradient>
    <radialGradient id="spot" cx="88%" cy="10%" r="72%">
      <stop offset="0%" stop-color="{t['border_b']}" stop-opacity="{t['glow_opacity']}"/>
      <stop offset="100%" stop-color="{t['border_b']}" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="clip"><rect x="0" y="0" width="440" height="246" rx="16"/></clipPath>
    {glow_def}
  </defs>
  <style>
    .sans {{ font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, Helvetica, Arial, sans-serif; }}
    .mono {{ font-family: ui-monospace, 'Cascadia Code', 'SFMono-Regular', Menlo, Consolas, monospace; }}
    @keyframes blink {{ 0%, 100% {{ opacity: 0.45; }} 50% {{ opacity: 1; }} }}
    .led {{ animation: blink 3.2s ease-in-out infinite; }}
  </style>
  <g clip-path="url(#clip)">
    <rect x="0" y="0" width="440" height="246" fill="url(#bg)"/>
    <rect x="0" y="0" width="440" height="246" fill="url(#spot)"/>
    <rect x="0" y="0" width="440" height="3" fill="url(#border)"/>
  </g>
  <text class="sans" x="24" y="34" font-size="16" font-weight="700" fill="{t['text']}">Language Matrix</text>
  <text class="mono" x="24" y="49" font-size="10" fill="{t['violet']}" letter-spacing="0.8">OWN REPOS · BY CODE VOLUME</text>
  <circle class="led" cx="412" cy="30" r="3.5" fill="{t['violet']}"{dot_filter}/>
  <!-- Ring background -->
  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{t['track']}" stroke-width="13"/>
{chr(10).join(ring_segs)}
  <text class="sans" x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="20" font-weight="800" fill="{t['text']}">{len(items)}</text>
  <text class="mono" x="{cx}" y="{cy + 14}" text-anchor="middle" font-size="9" fill="{t['muted']}" letter-spacing="0.8">LANGS</text>
{chr(10).join(legend_svgs)}
  <line x1="22" y1="220" x2="418" y2="220" stroke="{t['tile_border']}" stroke-width="0.8" stroke-opacity="0.7"/>
  <text class="mono" x="24" y="235" font-size="9.5" fill="{t['muted']}">forks &amp; profile repo excluded</text>
  <text class="mono" x="416" y="235" text-anchor="end" font-size="9.5" fill="{t['muted']}">top {len(entries)} shown</text>
  <rect x="0.75" y="0.75" width="438.5" height="244.5" rx="15.5" fill="none" stroke="url(#border)" stroke-width="1.4"/>
</svg>
"""


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    data = None
    if TOKEN:
        try:
            data = fetch_graphql(USERNAME)
        except Exception as exc:
            print(f"GraphQL fetch failed ({exc}); falling back to REST API.")
    if data is None:
        data = fetch_rest(USERNAME)

    print(f"Fetched stats for {USERNAME} via {data['source']}: "
          f"{data['public_repos']} repos, {data['followers']} followers, "
          f"{data['stars']} stars, {len(data['languages'])} languages.")

    for mode in ("dark", "light"):
        (ASSETS / f"stats-{mode}.svg").write_text(render_stats_card(data, mode), encoding="utf-8")
        (ASSETS / f"langs-{mode}.svg").write_text(render_langs_card(data, mode), encoding="utf-8")

    print("Wrote stats-dark.svg, stats-light.svg, langs-dark.svg, langs-light.svg.")


if __name__ == "__main__":
    main()
