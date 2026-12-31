#!/usr/bin/env python3
"""Generate Obsidian/Cyan/Violet/Gold GitHub profile metric SVGs with zero external deps."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


USERNAME = os.environ.get("GITHUB_USERNAME", "Roshan-Panday")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
OUT_DIR = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dist")

LANG_COLORS: dict[str, str] = {
    "TypeScript": "#3178C6",
    "JavaScript": "#F7DF1E",
    "HTML": "#E34F26",
    "CSS": "#563D7C",
    "Python": "#3572A5",
    "PHP": "#777BB4",
    "Shell": "#89E051",
    "Visual Basic .NET": "#945DB7",
    "SCSS": "#C6538C",
    "C++": "#F34B7D",
    "Java": "#B07219",
    "Rust": "#DEA584",
}

REPO_FALLBACK_DESC: dict[str, str] = {
    "pulseyt-music": "Electron + Vite + React + TS client for YouTube Music",
    "pulse-pdf": "Tauri v2 + Rust + React offline Windows PDF Reader & Toolkit",
    "portfolio-website": "React + Vite + GSAP animated portfolio on GitHub Pages",
    "Juris-Global": "Corporate law firm website (jurisgloballegalsolution.com)",
    "Blue-Heaven": "Official website for Blue Heaven Camp in the Himalayas",
}

LANG_DISPLAY: dict[str, str] = {
    "Visual Basic .NET": "VB.NET",
}

FEATURED_ORDER = ["pulseyt-music", "pulse-pdf", "portfolio-website", "Juris-Global"]

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    followers { totalCount }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      totalCount
      nodes {
        name
        description
        stargazerCount
        forkCount
        url
        primaryLanguage { name color }
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
      }
    }
    pullRequests(first: 1) { totalCount }
    issues(first: 1) { totalCount }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalPullRequestReviewContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""


def http_json(url: str, method: str = "GET", payload: dict[str, Any] | None = None) -> Any:
    headers = {
        "User-Agent": "Roshan-Panday-Profile-Metrics",
        "Accept": "application/vnd.github+json",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def compute_streaks(days: list[dict[str, Any]]) -> tuple[int, int]:
    """Return (current_streak, longest_streak) from ordered contribution days."""
    if not days:
        return 0, 0
    longest = 0
    run = 0
    for d in days:
        if d.get("contributionCount", 0) > 0:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 0

    # Current streak allows today (last entry) to be 0 if yesterday had contributions
    idx = len(days) - 1
    if idx >= 0 and days[idx].get("contributionCount", 0) == 0:
        idx -= 1
    current = 0
    while idx >= 0 and days[idx].get("contributionCount", 0) > 0:
        current += 1
        idx -= 1
    return current, longest


def fetch_via_graphql() -> dict[str, Any] | None:
    if not GITHUB_TOKEN:
        return None
    try:
        res = http_json(
            "https://api.github.com/graphql",
            method="POST",
            payload={"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}},
        )
        user = (res.get("data") or {}).get("user")
        if not user:
            return None

        repos = user["repositories"]["nodes"]
        lang_bytes: dict[str, tuple[int, str]] = {}
        total_stars = 0
        for repo in repos:
            total_stars += repo.get("stargazerCount", 0)
            for edge in (repo.get("languages") or {}).get("edges", []):
                lname = edge["node"]["name"]
                lcolor = edge["node"].get("color") or LANG_COLORS.get(lname, "#40C1C8")
                prev_sz, _ = lang_bytes.get(lname, (0, lcolor))
                lang_bytes[lname] = (prev_sz + edge["size"], lcolor)

        cal = user["contributionsCollection"]["contributionCalendar"]
        days = [day for w in cal["weeks"] for day in w["contributionDays"]]
        curr_streak, long_streak = compute_streaks(days)

        return {
            "source": "graphql",
            "public_repos": user["repositories"]["totalCount"],
            "followers": user["followers"]["totalCount"],
            "stars": total_stars,
            "commits_1y": user["contributionsCollection"]["totalCommitContributions"],
            "total_contributions": cal["totalContributions"],
            "prs": user["pullRequests"]["totalCount"],
            "issues": user["issues"]["totalCount"],
            "curr_streak": curr_streak,
            "long_streak": long_streak,
            "days": days[-30:],
            "languages": lang_bytes,
            "repos": repos,
        }
    except Exception as exc:
        print(f"[warn] GraphQL fetch failed, falling back to REST: {exc}", file=sys.stderr)
        return None


def fetch_via_rest() -> dict[str, Any]:
    user = http_json(f"https://api.github.com/users/{USERNAME}")
    repos_raw = http_json(f"https://api.github.com/users/{USERNAME}/repos?per_page=100&sort=updated")
    repos_owned = [r for r in repos_raw if not r.get("fork")]

    lang_bytes: dict[str, tuple[int, str]] = {}
    total_stars = 0
    norm_repos: list[dict[str, Any]] = []

    for r in repos_owned:
        total_stars += r.get("stargazers_count", 0)
        try:
            langs = http_json(r["languages_url"])
        except Exception:
            langs = {}
        for lname, sz in langs.items():
            lcolor = LANG_COLORS.get(lname, "#40C1C8")
            prev_sz, _ = lang_bytes.get(lname, (0, lcolor))
            lang_bytes[lname] = (prev_sz + int(sz), lcolor)

        primary = r.get("language")
        norm_repos.append(
            {
                "name": r["name"],
                "description": r.get("description") or "",
                "stargazerCount": r.get("stargazers_count", 0),
                "forkCount": r.get("forks_count", 0),
                "url": r["html_url"],
                "primaryLanguage": (
                    {"name": primary, "color": LANG_COLORS.get(primary, "#40C1C8")}
                    if primary
                    else None
                ),
            }
        )

    # Approximate 30-day activity from public events when GraphQL token is absent
    today = dt.datetime.now(dt.timezone.utc).date()
    day_counts = {(today - dt.timedelta(days=i)).isoformat(): 0 for i in range(29, -1, -1)}
    try:
        events = http_json(f"https://api.github.com/users/{USERNAME}/events/public?per_page=100")
        for ev in events:
            d_str = (ev.get("created_at") or "")[:10]
            if d_str in day_counts:
                if ev.get("type") == "PushEvent":
                    size = (ev.get("payload") or {}).get("size") or len(
                        (ev.get("payload") or {}).get("commits") or []
                    ) or 1
                    day_counts[d_str] += int(size)
                else:
                    day_counts[d_str] += 1
    except Exception:
        pass

    days = [{"date": k, "contributionCount": v} for k, v in day_counts.items()]
    curr_streak, long_streak = compute_streaks(days)
    recent_sum = sum(d["contributionCount"] for d in days)

    return {
        "source": "rest",
        "public_repos": user.get("public_repos", len(repos_owned)),
        "followers": user.get("followers", 0),
        "stars": total_stars,
        "commits_1y": recent_sum,
        "total_contributions": recent_sum,
        "prs": 0,
        "issues": 0,
        "curr_streak": curr_streak,
        "long_streak": long_streak,
        "days": days,
        "languages": lang_bytes,
        "repos": norm_repos,
    }


def truncate(text: str, max_len: int) -> str:
    clean = " ".join(text.split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def render_stats_svg(data: dict[str, Any], updated: str) -> str:
    commits_label = "Commits (1y)" if data["source"] == "graphql" else "Activity (30d)"
    items = [
        (commits_label, str(data["commits_1y"]), "#40C1C8"),
        ("Contributions", str(data["total_contributions"]), "#9569EE"),
        ("Public Repos", str(data["public_repos"]), "#FBBF24"),
        ("Total Stars", str(data["stars"]), "#34D399"),
        ("PRs & Issues", f"{data['prs']} / {data['issues']}", "#9569EE"),
        ("Followers", str(data["followers"]), "#40C1C8"),
    ]

    cards_svg = []
    for idx, (label, val, accent) in enumerate(items):
        col = idx % 2
        row = idx // 2
        x = 24 + col * 164
        y = 58 + row * 40
        cards_svg.append(
            f'<rect x="{x}" y="{y}" width="152" height="32" rx="5" fill="#070D1B" stroke="#1E293B" stroke-width="1"/>'
            f'<rect x="{x}" y="{y + 6}" width="3" height="20" rx="1.5" fill="{accent}"/>'
            f'<text x="{x + 12}" y="{y + 20}" class="mono" font-size="10.5" fill="#94A3B8">{html.escape(label)}</text>'
            f'<text x="{x + 142}" y="{y + 20.5}" text-anchor="end" class="mono" font-size="12.5" font-weight="700" fill="#EEF9FB">{html.escape(val)}</text>'
        )

    curr_s = data["curr_streak"]
    long_s = data["long_streak"]

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 495 195" width="100%" role="img" aria-label="GitHub Stats for {html.escape(USERNAME)}">
  <defs>
    <linearGradient id="stBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#050811"/>
      <stop offset="100%" stop-color="#0D1426"/>
    </linearGradient>
    <linearGradient id="stBorder" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#40C1C8"/>
      <stop offset="50%" stop-color="#9569EE"/>
      <stop offset="100%" stop-color="#F59E0B"/>
    </linearGradient>
    <pattern id="stScan" width="4" height="4" patternUnits="userSpaceOnUse">
      <rect x="0" y="0" width="4" height="1.5" fill="#000000" fill-opacity="0.18"/>
    </pattern>
    <clipPath id="stClip">
      <rect x="1.5" y="1.5" width="492" height="192" rx="12"/>
    </clipPath>
    <style>
      .sans {{ font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, Helvetica, Arial, sans-serif; }}
      .mono {{ font-family: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    </style>
  </defs>

  <g clip-path="url(#stClip)">
    <rect x="0" y="0" width="495" height="195" fill="url(#stBg)"/>
    <rect x="0" y="0" width="495" height="44" fill="#091020"/>
    <circle cx="24" cy="24" r="3.5" fill="#34D399"/>
    <text x="36" y="28" class="mono" font-size="12.5" font-weight="700" fill="#EEF9FB" letter-spacing="0.8">[01] TELEMETRY.LOG</text>
    <text x="471" y="28" text-anchor="end" class="mono" font-size="10" fill="#64748B">UTC {html.escape(updated)}</text>
    <line x1="0" y1="44" x2="495" y2="44" stroke="#1E293B" stroke-width="1"/>

    {"".join(cards_svg)}

    <!-- Right Streak Dial -->
    <rect x="360" y="58" width="111" height="112" rx="8" fill="#070D1B" stroke="#1E293B" stroke-width="1"/>
    <circle cx="415.5" cy="100" r="28" fill="none" stroke="#1E293B" stroke-width="4.5"/>
    <circle cx="415.5" cy="100" r="28" fill="none" stroke="url(#stBorder)" stroke-width="4.5" stroke-dasharray="145 35" stroke-linecap="round"/>
    <text x="415.5" y="106" text-anchor="middle" class="mono" font-size="18" font-weight="700" fill="#FBBF24">{curr_s}d</text>
    <text x="415.5" y="144" text-anchor="middle" class="mono" font-size="10" font-weight="700" fill="#34D399">STREAK</text>
    <text x="415.5" y="159" text-anchor="middle" class="mono" font-size="9.5" fill="#94A3B8">BEST: {long_s}d</text>

    <rect x="0" y="0" width="495" height="195" fill="url(#stScan)"/>
  </g>
  <rect x="1.5" y="1.5" width="492" height="192" rx="12" fill="none" stroke="url(#stBorder)" stroke-opacity="0.7" stroke-width="1.4"/>
</svg>
"""


def render_languages_svg(data: dict[str, Any]) -> str:
    langs: dict[str, tuple[int, str]] = data["languages"]
    sorted_langs = sorted(langs.items(), key=lambda kv: kv[1][0], reverse=True)[:6]
    total = sum(v[0] for _, v in sorted_langs) or 1

    bar_x = 24.0
    bar_w = 447.0
    bar_segments = []
    legend_items = []

    for idx, (name, (sz, color)) in enumerate(sorted_langs):
        pct = (sz / total) * 100.0
        seg_w = max(4.0, (sz / total) * bar_w)
        if idx == len(sorted_langs) - 1:
            seg_w = max(2.0, (24.0 + bar_w) - bar_x)
        bar_segments.append(
            f'<rect x="{bar_x:.2f}" y="62" width="{seg_w:.2f}" height="12" fill="{html.escape(color)}"/>'
        )
        bar_x += seg_w

        col = idx % 2
        row = idx // 2
        lx = 24 + col * 230
        ly = 104 + row * 28
        disp_name = LANG_DISPLAY.get(name, name)
        legend_items.append(
            f'<circle cx="{lx + 6}" cy="{ly - 4}" r="4.5" fill="{html.escape(color)}"/>'
            f'<text x="{lx + 18}" y="{ly}" class="mono" font-size="11.5" font-weight="600" fill="#CBD5E1">{html.escape(truncate(disp_name, 16))}</text>'
            f'<text x="{lx + 214}" y="{ly}" text-anchor="end" class="mono" font-size="11.5" font-weight="700" fill="#EEF9FB">{pct:.1f}%</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 495 195" width="100%" role="img" aria-label="Top Languages for {html.escape(USERNAME)}">
  <defs>
    <linearGradient id="lgBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#050811"/>
      <stop offset="100%" stop-color="#0D1426"/>
    </linearGradient>
    <linearGradient id="lgBorder" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#9569EE"/>
      <stop offset="50%" stop-color="#40C1C8"/>
      <stop offset="100%" stop-color="#F59E0B"/>
    </linearGradient>
    <clipPath id="lgBarClip">
      <rect x="24" y="62" width="447" height="12" rx="4"/>
    </clipPath>
    <clipPath id="lgClip">
      <rect x="1.5" y="1.5" width="492" height="192" rx="12"/>
    </clipPath>
    <pattern id="lgScan" width="4" height="4" patternUnits="userSpaceOnUse">
      <rect x="0" y="0" width="4" height="1.5" fill="#000000" fill-opacity="0.18"/>
    </pattern>
    <style>
      .mono {{ font-family: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    </style>
  </defs>

  <g clip-path="url(#lgClip)">
    <rect x="0" y="0" width="495" height="195" fill="url(#lgBg)"/>
    <rect x="0" y="0" width="495" height="44" fill="#091020"/>
    <circle cx="24" cy="24" r="3.5" fill="#40C1C8"/>
    <text x="36" y="28" class="mono" font-size="12.5" font-weight="700" fill="#EEF9FB" letter-spacing="0.8">[02] LANG_MATRIX.BIN</text>
    <text x="471" y="28" text-anchor="end" class="mono" font-size="10" fill="#FBBF24">REPO BYTES</text>
    <line x1="0" y1="44" x2="495" y2="44" stroke="#1E293B" stroke-width="1"/>

    <rect x="24" y="62" width="447" height="12" rx="4" fill="#0F172A"/>
    <g clip-path="url(#lgBarClip)">
      {"".join(bar_segments)}
    </g>

    {"".join(legend_items)}
    <rect x="0" y="0" width="495" height="195" fill="url(#lgScan)"/>
  </g>
  <rect x="1.5" y="1.5" width="492" height="192" rx="12" fill="none" stroke="url(#lgBorder)" stroke-opacity="0.7" stroke-width="1.4"/>
</svg>
"""


def render_activity_svg(data: dict[str, Any], updated: str) -> str:
    days = data["days"]
    if not days:
        days = [{"date": "", "contributionCount": 0} for _ in range(30)]
    counts = [int(d["contributionCount"]) for d in days]
    max_c = max(counts) if max(counts) > 0 else 1
    total_30 = sum(counts)

    x0, y0 = 48.0, 58.0
    w, h = 916.0, 114.0
    n = len(counts)
    step = w / max(1, n - 1)

    pts: list[tuple[float, float, int, str]] = []
    for i, d in enumerate(days):
        px = x0 + i * step
        c = int(d["contributionCount"])
        py = y0 + h - (c / max_c) * (h - 14)
        pts.append((px, py, c, d.get("date", "")))

    poly_points = " ".join(f"{px:.1f},{py:.1f}" for px, py, _, _ in pts)
    area_d = (
        f"M {pts[0][0]:.1f} {y0 + h:.1f} "
        + " ".join(f"L {px:.1f} {py:.1f}" for px, py, _, _ in pts)
        + f" L {pts[-1][0]:.1f} {y0 + h:.1f} Z"
    )

    peak_idx = counts.index(max(counts))
    peak_x, peak_y, peak_c, peak_date = pts[peak_idx]

    dots = []
    for i, (px, py, c, _) in enumerate(pts):
        if i == peak_idx and c > 0:
            dots.append(
                f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="#F59E0B" stroke="#050811" stroke-width="1.8"/>'
            )
        elif c > 0:
            dots.append(
                f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3" fill="#40C1C8" stroke="#050811" stroke-width="1.2"/>'
            )

    grid_lines = []
    for frac in (0.0, 0.5, 1.0):
        gy = y0 + h - frac * (h - 14)
        val = int(round(frac * max_c))
        grid_lines.append(
            f'<line x1="{x0}" y1="{gy:.1f}" x2="{x0 + w}" y2="{gy:.1f}" stroke="#1E293B" stroke-dasharray="3 4" stroke-width="1"/>'
            f'<text x="{x0 - 8}" y="{gy + 3.5:.1f}" text-anchor="end" class="mono" font-size="9.5" fill="#64748B">{val}</text>'
        )

    first_date = days[0].get("date", "")[5:]
    mid_date = days[len(days) // 2].get("date", "")[5:]
    last_date = days[-1].get("date", "")[5:]

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 220" width="100%" role="img" aria-label="30-Day Contribution Activity for {html.escape(USERNAME)}">
  <defs>
    <linearGradient id="acBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#050811"/>
      <stop offset="100%" stop-color="#0D1426"/>
    </linearGradient>
    <linearGradient id="acBorder" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#40C1C8"/>
      <stop offset="50%" stop-color="#9569EE"/>
      <stop offset="100%" stop-color="#F59E0B"/>
    </linearGradient>
    <linearGradient id="acLine" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#34D399"/>
      <stop offset="45%" stop-color="#40C1C8"/>
      <stop offset="78%" stop-color="#9569EE"/>
      <stop offset="100%" stop-color="#F59E0B"/>
    </linearGradient>
    <linearGradient id="acArea" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#40C1C8" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="#9569EE" stop-opacity="0.02"/>
    </linearGradient>
    <pattern id="acScan" width="4" height="4" patternUnits="userSpaceOnUse">
      <rect x="0" y="0" width="4" height="1.5" fill="#000000" fill-opacity="0.18"/>
    </pattern>
    <clipPath id="acClip">
      <rect x="1.5" y="1.5" width="997" height="217" rx="12"/>
    </clipPath>
    <style>
      .mono {{ font-family: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    </style>
  </defs>

  <g clip-path="url(#acClip)">
    <rect x="0" y="0" width="1000" height="220" fill="url(#acBg)"/>
    <rect x="0" y="0" width="1000" height="42" fill="#091020"/>
    <circle cx="26" cy="22" r="3.5" fill="#34D399"/>
    <text x="38" y="26" class="mono" font-size="13" font-weight="700" fill="#EEF9FB" letter-spacing="0.8">[03] PULSE_30D.CRT</text>
    <text x="974" y="26" text-anchor="end" class="mono" font-size="11" fill="#94A3B8">
      30D: <tspan fill="#40C1C8" font-weight="700">{total_30}</tspan>  ·  PEAK: <tspan fill="#FBBF24" font-weight="700">{peak_c}</tspan> ({html.escape(peak_date[5:] or "n/a")})  ·  UTC {html.escape(updated)}
    </text>
    <line x1="0" y1="42" x2="1000" y2="42" stroke="#1E293B" stroke-width="1"/>

    {"".join(grid_lines)}
    <path d="{area_d}" fill="url(#acArea)"/>
    <polyline fill="none" stroke="url(#acLine)" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round" points="{poly_points}"/>
    {"".join(dots)}

    <text x="{x0}" y="198" class="mono" font-size="10" fill="#64748B">{html.escape(first_date)}</text>
    <text x="{x0 + w / 2:.1f}" y="198" text-anchor="middle" class="mono" font-size="10" fill="#64748B">{html.escape(mid_date)}</text>
    <text x="{x0 + w:.1f}" y="198" text-anchor="end" class="mono" font-size="10" fill="#64748B">{html.escape(last_date)}</text>
    <rect x="0" y="0" width="1000" height="220" fill="url(#acScan)"/>
  </g>
  <rect x="1.5" y="1.5" width="997" height="217" rx="12" fill="none" stroke="url(#acBorder)" stroke-opacity="0.7" stroke-width="1.4"/>
</svg>
"""


def render_featured_repos_svg(data: dict[str, Any]) -> str:
    by_name = {r["name"]: r for r in data["repos"]}
    chosen: list[dict[str, Any]] = []
    for name in FEATURED_ORDER:
        if name in by_name:
            chosen.append(by_name[name])
    for r in data["repos"]:
        if len(chosen) >= 4:
            break
        if r["name"] not in {c["name"] for c in chosen} and r["name"] != USERNAME:
            chosen.append(r)

    cards = []
    accents = ["#40C1C8", "#9569EE", "#F59E0B", "#34D399"]
    for idx, r in enumerate(chosen[:4]):
        col = idx % 2
        row = idx // 2
        x = 24 + col * 484
        y = 56 + row * 82
        accent = accents[idx % len(accents)]
        name = r["name"]
        raw_desc = (r.get("description") or "").strip()
        desc = REPO_FALLBACK_DESC[name] if name in REPO_FALLBACK_DESC else (raw_desc or "Open-source project by Roshan Panday")
        lang_obj = r.get("primaryLanguage") or {}
        lang_name = lang_obj.get("name") or "Code"
        lang_col = lang_obj.get("color") or LANG_COLORS.get(lang_name, "#40C1C8")
        stars = r.get("stargazerCount", 0)
        forks = r.get("forkCount", 0)

        cards.append(
            f'<rect x="{x}" y="{y}" width="468" height="70" rx="7" fill="#070D1B" stroke="#1E293B" stroke-width="1.1"/>'
            f'<rect x="{x}" y="{y + 10}" width="3.5" height="50" rx="1.8" fill="{accent}"/>'
            f'<text x="{x + 16}" y="{y + 24}" class="mono" font-size="12.5" font-weight="700" fill="#EEF9FB">ROM_0{idx + 1} // {html.escape(truncate(name, 18))}</text>'
            f'<circle cx="{x + 286}" cy="{y + 20}" r="4" fill="{html.escape(lang_col)}"/>'
            f'<text x="{x + 296}" y="{y + 24}" class="mono" font-size="10.5" fill="#CBD5E1">{html.escape(truncate(lang_name, 11))}</text>'
            f'<text x="{x + 454}" y="{y + 24}" text-anchor="end" class="mono" font-size="10.5" fill="#FBBF24">★ {stars} · ⑂ {forks}</text>'
            f'<text x="{x + 16}" y="{y + 49}" class="sans" font-size="11.5" fill="#94A3B8">{html.escape(truncate(desc, 64))}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 226" width="100%" role="img" aria-label="Featured Repositories for {html.escape(USERNAME)}">
  <defs>
    <linearGradient id="frBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#050811"/>
      <stop offset="100%" stop-color="#0D1426"/>
    </linearGradient>
    <linearGradient id="frBorder" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#F59E0B"/>
      <stop offset="50%" stop-color="#9569EE"/>
      <stop offset="100%" stop-color="#40C1C8"/>
    </linearGradient>
    <pattern id="frScan" width="4" height="4" patternUnits="userSpaceOnUse">
      <rect x="0" y="0" width="4" height="1.5" fill="#000000" fill-opacity="0.18"/>
    </pattern>
    <clipPath id="frClip">
      <rect x="1.5" y="1.5" width="997" height="223" rx="12"/>
    </clipPath>
    <style>
      .sans {{ font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, Helvetica, Arial, sans-serif; }}
      .mono {{ font-family: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    </style>
  </defs>

  <g clip-path="url(#frClip)">
    <rect x="0" y="0" width="1000" height="226" fill="url(#frBg)"/>
    <rect x="0" y="0" width="1000" height="42" fill="#091020"/>
    <circle cx="24" cy="22" r="3.5" fill="#FBBF24"/>
    <text x="36" y="26" class="sans" font-size="13" font-weight="800" fill="#EEF9FB" letter-spacing="0.6">LIVE REPOSITORY TELEMETRY</text>
    <text x="976" y="26" text-anchor="end" class="mono" font-size="10.5" fill="#40C1C8">github.com/{html.escape(USERNAME)}</text>
    <line x1="0" y1="42" x2="1000" y2="42" stroke="#1E293B" stroke-width="1"/>

    {"".join(cards)}
    <rect x="0" y="0" width="1000" height="226" fill="url(#frScan)"/>
  </g>
  <rect x="1.5" y="1.5" width="997" height="223" rx="12" fill="none" stroke="url(#frBorder)" stroke-opacity="0.7" stroke-width="1.4"/>
</svg>
"""


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    updated = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M")

    data = fetch_via_graphql()
    if data is None:
        data = fetch_via_rest()

    outputs = {
        "github-stats.svg": render_stats_svg(data, updated),
        "top-languages.svg": render_languages_svg(data),
        "activity-graph.svg": render_activity_svg(data, updated),
        "featured-repos.svg": render_featured_repos_svg(data),
    }

    for fname, content in outputs.items():
        (OUT_DIR / fname).write_text(content, encoding="utf-8")
        print(f"Generated {OUT_DIR / fname} ({len(content)} bytes) via {data['source']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
