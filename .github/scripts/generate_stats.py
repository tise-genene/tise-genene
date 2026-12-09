"""Generate self-hosted GitHub stats and top-languages SVGs via GraphQL."""

from collections import defaultdict
import json
import os
import sys
import urllib.request
from xml.sax.saxutils import escape

GRAPHQL_URL = "https://api.github.com/graphql"

STATS_QUERY = """
query($login: String!, $cursor: String) {
  user(login: $login) {
    followers { totalCount }
    repositories(
      first: 100
      after: $cursor
      ownerAffiliations: OWNER
      isFork: false
      privacy: PUBLIC
    ) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        stargazerCount
        forkCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      restrictedContributionsCount
    }
    repositoriesContributedTo(
      first: 1
      contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]
    ) {
      totalCount
    }
  }
}
"""


def graphql_request(query: str, variables: dict, token: str) -> dict:
    """Execute a GitHub GraphQL query and return the parsed data object."""
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "profile-stats-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    if body.get("errors"):
        raise RuntimeError(f"GraphQL errors: {body['errors']}")
    return body["data"]


def fetch_user_metrics(login: str, token: str) -> dict:
    """Fetch aggregate profile metrics and language byte counts for a user."""
    cursor = None
    stars = 0
    forks = 0
    public_repos = 0
    followers = 0
    commits = 0
    prs = 0
    contributed_to = 0
    lang_bytes: dict[str, int] = defaultdict(int)
    lang_colors: dict[str, str] = {}

    while True:
        data = graphql_request(STATS_QUERY, {"login": login, "cursor": cursor}, token)
        user = data["user"]
        if user is None:
            raise RuntimeError(f"GitHub user '{login}' not found")

        repos = user["repositories"]
        public_repos = repos["totalCount"]
        followers = user["followers"]["totalCount"]
        contrib = user["contributionsCollection"]
        commits = contrib["totalCommitContributions"] + contrib["restrictedContributionsCount"]
        prs = contrib["totalPullRequestContributions"]
        contributed_to = user["repositoriesContributedTo"]["totalCount"]

        for repo in repos["nodes"]:
            stars += repo["stargazerCount"]
            forks += repo["forkCount"]
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                lang_bytes[name] += edge["size"]
                if edge["node"].get("color"):
                    lang_colors[name] = edge["node"]["color"]

        page_info = repos["pageInfo"]
        if not page_info["hasNextPage"]:
            break
        cursor = page_info["endCursor"]

    top_langs = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)
    return {
        "login": login,
        "stars": stars,
        "forks": forks,
        "public_repos": public_repos,
        "followers": followers,
        "commits": commits,
        "prs": prs,
        "contributed_to": contributed_to,
        "top_langs": [(n, b, lang_colors.get(n, "#8b949e")) for n, b in top_langs],
    }


def render_stats_svg(metrics: dict) -> str:
    """Render the GitHub stats card SVG."""
    rows = [
        ("Commits (12 mo)", f"{metrics['commits']:,}", "M8 1.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 0 0 0-13ZM0 8a8 8 0 1 1 16 0A8 8 0 0 1 0 8Zm8-3.5a.75.75 0 0 1 .75.75v2.69l1.78 1.03a.75.75 0 1 1-.75 1.3l-2.15-1.24a.75.75 0 0 1-.38-.65V5.25A.75.75 0 0 1 8 4.5Z"),
        ("Pull Requests", f"{metrics['prs']:,}", "M1.5 3.25a2.25 2.25 0 1 1 3 2.122v5.256a2.251 2.251 0 1 1-1.5 0V5.372A2.25 2.25 0 0 1 1.5 3.25Zm5.677-.177L9.573.677A.25.25 0 0 1 10 .854V2.5h1A2.5 2.5 0 0 1 13.5 5v5.628a2.251 2.251 0 1 1-1.5 0V5a1 1 0 0 0-1-1h-1v1.646a.25.25 0 0 1-.427.177L7.177 3.427a.25.25 0 0 1 0-.354Z"),
        ("Public Repos", f"{metrics['public_repos']:,}", "M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 0-1.5h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 0 0-1 1v6.708A2.486 2.486 0 0 1 4.5 9h8Z"),
        ("Total Stars", f"{metrics['stars']:,}", "M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.75.75 0 0 1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Z"),
        ("Followers", f"{metrics['followers']:,}", "M2 5.5a3.5 3.5 0 1 1 5.898 2.549 5.508 5.508 0 0 1 3.034 4.084.75.75 0 1 1-1.482.235 4 4 0 0 0-7.9 0 .75.75 0 0 1-1.482-.236A5.507 5.507 0 0 1 3.102 8.05 3.493 3.493 0 0 1 2 5.5ZM11 4a3.001 3.001 0 0 1 2.22 5.018 5.01 5.01 0 0 1 2.56 3.012.749.749 0 0 1-.885.954.752.752 0 0 1-.549-.514 3.507 3.507 0 0 0-2.522-2.372.75.75 0 0 1-.574-.73v-.352a.75.75 0 0 1 .416-.672A1.5 1.5 0 0 0 11 5.5.75.75 0 0 1 11 4Z"),
    ]

    row_svg = []
    for idx, (label, val, icon_path) in enumerate(rows):
        y = 58 + idx * 25
        row_svg.append(
            f'  <g transform="translate(24, {y})">\n'
            f'    <g transform="translate(0, -12) scale(0.9375)" fill="#22d3ee"><path d="{icon_path}"/></g>\n'
            f'    <text x="24" y="0" class="lbl">{escape(label)}</text>\n'
            f'    <text x="240" y="0" class="val">{escape(val)}</text>\n'
            f'  </g>'
        )

    login = escape(metrics["login"])
    commits_fmt = escape(f"{metrics['commits']:,}")
    return (
        f'<svg width="430" height="185" viewBox="0 0 430 185" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{login} GitHub Stats">\n'
        f'  <defs>\n'
        f'    <linearGradient id="acc" x1="0" y1="0" x2="1" y2="1">\n'
        f'      <stop offset="0" stop-color="#22d3ee"/>\n'
        f'      <stop offset="0.5" stop-color="#a78bfa"/>\n'
        f'      <stop offset="1" stop-color="#f472b6"/>\n'
        f'    </linearGradient>\n'
        f'    <style>\n'
        f'      text {{ font-family: "Segoe UI", Helvetica, Arial, sans-serif; }}\n'
        f'      .ttl {{ font-size: 16px; font-weight: 700; fill: #a78bfa; }}\n'
        f'      .lbl {{ font-size: 13px; font-weight: 600; fill: #cbd5e1; }}\n'
        f'      .val {{ font-size: 13px; font-weight: 700; fill: #f8fafc; text-anchor: end; }}\n'
        f'      .sub {{ font-size: 11px; fill: #94a3b8; text-anchor: middle; }}\n'
        f'      .big {{ font-size: 20px; font-weight: 800; fill: #f8fafc; text-anchor: middle; }}\n'
        f'    </style>\n'
        f'  </defs>\n'
        f'  <rect x="0.5" y="0.5" width="429" height="184" rx="10" fill="#0d1117" stroke="#a78bfa" stroke-opacity="0.28"/>\n'
        f'  <text x="24" y="31" class="ttl">GitHub Stats</text>\n'
        f'  <rect x="24" y="38" width="60" height="2" rx="1" fill="url(#acc)"/>\n'
        + "\n".join(row_svg) + "\n"
        f'  <g transform="translate(345, 102)">\n'
        f'    <circle r="38" fill="none" stroke="#1e293b" stroke-width="7"/>\n'
        f'    <circle r="38" fill="none" stroke="url(#acc)" stroke-width="7" stroke-linecap="round" stroke-dasharray="185 240" transform="rotate(-90)"/>\n'
        f'    <text y="4" class="big">{commits_fmt}</text>\n'
        f'    <text y="20" class="sub">commits</text>\n'
        f'  </g>\n'
        f'</svg>\n'
    )


def render_langs_svg(metrics: dict) -> str:
    """Render the Top Languages card SVG."""
    top = metrics["top_langs"][:6]
    total = sum(b for _, b, _ in top) or 1

    bar_x = 0.0
    bar_width = 382.0
    segments = []
    legend = []

    for idx, (name, size, color) in enumerate(top):
        pct = (size / total) * 100
        seg_w = (size / total) * bar_width
        segments.append(
            f'    <rect x="{bar_x:.2f}" y="0" width="{max(seg_w, 1.0):.2f}" height="10" fill="{escape(color)}"/>'
        )
        bar_x += seg_w

        col = idx % 2
        row = idx // 2
        lx = 24 + col * 195
        ly = 90 + row * 28
        legend.append(
            f'  <g transform="translate({lx}, {ly})">\n'
            f'    <circle cx="5" cy="-4" r="5" fill="{escape(color)}"/>\n'
            f'    <text x="16" y="0" class="lang">{escape(name)} <tspan class="pct">{pct:.1f}%</tspan></text>\n'
            f'  </g>'
        )

    login = escape(metrics["login"])
    commits_fmt = escape(f"{metrics['commits']:,}")
    return (
        f'<svg width="430" height="185" viewBox="0 0 430 185" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{login} Top Languages">\n'
        f'  <defs>\n'
        f'    <linearGradient id="acc" x1="0" y1="0" x2="1" y2="0">\n'
        f'      <stop offset="0" stop-color="#22d3ee"/>\n'
        f'      <stop offset="0.5" stop-color="#a78bfa"/>\n'
        f'      <stop offset="1" stop-color="#f472b6"/>\n'
        f'    </linearGradient>\n'
        f'    <clipPath id="bar-clip"><rect x="0" y="0" width="382" height="10" rx="5"/></clipPath>\n'
        f'    <style>\n'
        f'      text {{ font-family: "Segoe UI", Helvetica, Arial, sans-serif; }}\n'
        f'      .ttl {{ font-size: 16px; font-weight: 700; fill: #a78bfa; }}\n'
        f'      .lang {{ font-size: 13px; font-weight: 600; fill: #e2e8f0; }}\n'
        f'      .pct {{ font-size: 12px; font-weight: 500; fill: #94a3b8; }}\n'
        f'    </style>\n'
        f'  </defs>\n'
        f'  <rect x="0.5" y="0.5" width="429" height="184" rx="10" fill="#0d1117" stroke="#a78bfa" stroke-opacity="0.28"/>\n'
        f'  <text x="24" y="31" class="ttl">Most Used Languages</text>\n'
        f'  <rect x="24" y="38" width="60" height="2" rx="1" fill="url(#acc)"/>\n'
        f'  <g transform="translate(24, 54)" clip-path="url(#bar-clip)">\n'
        + "\n".join(segments) + "\n"
        f'  </g>\n'
        + "\n".join(legend) + "\n"
        f'</svg>\n'
    )


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("GITHUB_TOKEN environment variable is required", file=sys.stderr)
        return 1

    login = os.environ.get("GITHUB_USER") or os.environ.get("GITHUB_REPOSITORY_OWNER")
    if not login:
        print("GITHUB_USER or GITHUB_REPOSITORY_OWNER is required", file=sys.stderr)
        return 1

    out_dir = os.environ.get("OUT_DIR", "dist")
    os.makedirs(out_dir, exist_ok=True)

    metrics = fetch_user_metrics(login, token)
    with open(os.path.join(out_dir, "github-stats.svg"), "w", encoding="utf-8") as f:
        f.write(render_stats_svg(metrics))
    with open(os.path.join(out_dir, "top-langs.svg"), "w", encoding="utf-8") as f:
        f.write(render_langs_svg(metrics))

    print(f"Generated github-stats.svg and top-langs.svg for {login} in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
