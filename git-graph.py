#!/usr/bin/env python3
"""
git-graph.py — render a git repo's commit DAG as an image

Usage:
    python git-graph.py [OPTIONS] [REPO_PATH]

Options:
    -o, --output FILE       Output file (default: git-graph.svg)
    -f, --format FORMAT     Output format: svg, png, pdf (default: svg)
    -n, --max-commits INT   Max commits to show (default: 50, 0 = all)
    -b, --branches LIST     Comma-separated branches to include (default: all)
    --no-tags               Hide tags
    --no-remote             Hide remote-tracking branches
    --dark                  Dark background theme (default: dark)
    --light                 Light background theme

Example:
    python git-graph.py ~/projects/myrepo -o graph.png -f png -n 100
    python git-graph.py . --light -o out.svg
"""

import argparse
import sys
import hashlib
from pathlib import Path

try:
    import git
except ImportError:
    print("Error: gitpython not installed. Run: sudo pacman -S python-gitpython")
    sys.exit(1)

try:
    import graphviz
except ImportError:
    print("Error: python-graphviz not installed. Run: sudo pacman -S python-graphviz")
    sys.exit(1)


# ── Colour palettes ────────────────────────────────────────────────────────────

THEMES = {
    "dark": {
        "bg":          "#0d1117",
        "node_fill":   "#1c2128",
        "node_border": "#30363d",
        "node_font":   "#e6edf3",
        "edge":        "#484f58",
        "merge_edge":  "#6e7681",
        # branch label colours (cycling)
        "branches": [
            ("#79c0ff", "#0d1117"),  # blue
            ("#56d364", "#0d1117"),  # green
            ("#f78166", "#0d1117"),  # red/orange
            ("#d2a8ff", "#0d1117"),  # purple
            ("#ffa657", "#0d1117"),  # orange
            ("#39d353", "#0d1117"),  # bright green
            ("#58a6ff", "#0d1117"),  # lighter blue
            ("#ff7b72", "#0d1117"),  # salmon
        ],
        "tag_fill":    "#b08800",
        "tag_font":    "#0d1117",
        "head_fill":   "#1f6feb",
        "head_font":   "#ffffff",
    },
    "light": {
        "bg":          "#ffffff",
        "node_fill":   "#f6f8fa",
        "node_border": "#d0d7de",
        "node_font":   "#1f2328",
        "edge":        "#8c959f",
        "merge_edge":  "#6e7781",
        "branches": [
            ("#0969da", "#ffffff"),
            ("#1a7f37", "#ffffff"),
            ("#cf222e", "#ffffff"),
            ("#8250df", "#ffffff"),
            ("#953800", "#ffffff"),
            ("#116329", "#ffffff"),
            ("#0550ae", "#ffffff"),
            ("#a40e26", "#ffffff"),
        ],
        "tag_fill":    "#9a6700",
        "tag_font":    "#ffffff",
        "head_fill":   "#0969da",
        "head_font":   "#ffffff",
    },
}


def short_sha(sha: str) -> str:
    return sha[:7]


def assign_branch_colours(repo, refs, theme):
    """Map branch names → (fill, font) colour pair."""
    palette = theme["branches"]
    colour_map = {}
    for i, ref in enumerate(refs):
        colour_map[ref] = palette[i % len(palette)]
    return colour_map


def get_commits(repo, branches, max_commits, include_remote):
    """Walk commits reachable from selected refs."""
    if branches:
        heads = []
        for b in branches:
            try:
                heads.append(repo.commit(b))
            except Exception:
                print(f"Warning: branch/ref '{b}' not found, skipping.")
    else:
        heads = [h.commit for h in repo.heads]
        if include_remote:
            for r in repo.remotes:
                for ref in r.refs:
                    heads.append(ref.commit)

    seen = {}
    stack = list(heads)
    order = []

    while stack:
        c = stack.pop()
        if c.hexsha in seen:
            continue
        seen[c.hexsha] = c
        order.append(c)
        if max_commits and len(order) >= max_commits:
            break
        stack.extend(c.parents)

    return order, seen


def build_ref_map(repo, include_remote, no_tags):
    """Map commit sha → list of (label, kind) tuples."""
    ref_map: dict[str, list] = {}

    def add(sha, label, kind):
        ref_map.setdefault(sha, []).append((label, kind))

    # HEAD
    try:
        head_sha = repo.head.commit.hexsha
        if repo.head.is_detached:
            add(head_sha, "HEAD", "head")
        else:
            add(head_sha, f"HEAD → {repo.active_branch.name}", "head")
    except Exception:
        pass

    # Local branches
    for ref in repo.heads:
        add(ref.commit.hexsha, ref.name, "branch")

    # Remote branches
    if include_remote:
        for remote in repo.remotes:
            for ref in remote.refs:
                add(ref.commit.hexsha, ref.name, "remote")

    # Tags
    if not no_tags:
        for tag in repo.tags:
            try:
                sha = tag.commit.hexsha
            except Exception:
                continue
            add(sha, tag.name, "tag")

    return ref_map


def make_graph(commits, seen, ref_map, branch_colours, theme, fmt):
    t = theme

    dot = graphviz.Digraph(
        name="git",
        format=fmt,
        graph_attr={
            "bgcolor":    t["bg"],
            "rankdir":    "LR",
            "splines":    "ortho",
            "nodesep":    "0.4",
            "ranksep":    "0.7",
            "fontname":   "monospace",
            "pad":        "0.5",
        },
        node_attr={
            "shape":     "box",
            "style":     "filled,rounded",
            "fillcolor": t["node_fill"],
            "color":     t["node_border"],
            "fontcolor": t["node_font"],
            "fontname":  "monospace",
            "fontsize":  "11",
            "margin":    "0.15,0.08",
        },
        edge_attr={
            "color":     t["edge"],
            "arrowsize": "0.6",
        },
    )

    truncated = len(commits) < len(seen)

    for commit in commits:
        sha = commit.hexsha
        short = short_sha(sha)
        msg = commit.message.split("\n")[0][:48]
        author = commit.author.name[:20]
        label = f"{short}  {msg}\n{author}"

        refs = ref_map.get(sha, [])

        # Node for commit
        dot.node(sha, label=label)

        # Ref labels
        for ref_label, kind in refs:
            node_id = f"ref_{hashlib.md5(ref_label.encode()).hexdigest()[:8]}"
            if kind == "head":
                dot.node(node_id, label=ref_label,
                         shape="box", style="filled,rounded",
                         fillcolor=t["head_fill"], color=t["head_fill"],
                         fontcolor=t["head_font"], fontsize="10",
                         margin="0.1,0.05")
            elif kind == "tag":
                dot.node(node_id, label=f"🏷 {ref_label}",
                         shape="box", style="filled",
                         fillcolor=t["tag_fill"], color=t["tag_fill"],
                         fontcolor=t["tag_font"], fontsize="10",
                         margin="0.1,0.05")
            elif kind == "remote":
                fill, font = t["branches"][0]  # use first colour, dimmed
                dot.node(node_id, label=ref_label,
                         shape="box", style="filled,dashed",
                         fillcolor=fill, color=fill,
                         fontcolor=font, fontsize="10",
                         margin="0.1,0.05")
            else:  # local branch
                fill, font = branch_colours.get(ref_label, t["branches"][0])
                dot.node(node_id, label=ref_label,
                         shape="box", style="filled,rounded",
                         fillcolor=fill, color=fill,
                         fontcolor=font, fontsize="10",
                         margin="0.1,0.05")

            dot.edge(node_id, sha, arrowhead="none", style="dashed",
                     color=t["node_border"], constraint="false")

        # Edges to parents
        for i, parent in enumerate(commit.parents):
            if parent.hexsha not in seen:
                continue
            color = t["merge_edge"] if i > 0 else t["edge"]
            style = "dashed" if i > 0 else "solid"
            dot.edge(sha, parent.hexsha, color=color, style=style)

    # Ellipsis node if truncated
    if truncated:
        dot.node("__truncated__", label="…", shape="plaintext",
                 fontcolor=t["node_font"], fontsize="14")
        # connect any commit with no parents in our set to the ellipsis
        for commit in commits:
            if all(p.hexsha not in seen for p in commit.parents) and commit.parents:
                dot.edge(commit.hexsha, "__truncated__",
                         color=t["edge"], style="dotted", arrowhead="none")

    return dot


def main():
    parser = argparse.ArgumentParser(
        description="Render a git repo commit DAG as an image.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("repo", nargs="?", default=".",
                        help="Path to git repo (default: current dir)")
    parser.add_argument("-o", "--output", default="git-graph",
                        help="Output filename without extension (default: git-graph)")
    parser.add_argument("-f", "--format", default="svg",
                        choices=["svg", "png", "pdf"], dest="fmt")
    parser.add_argument("-n", "--max-commits", type=int, default=50,
                        metavar="N",
                        help="Max commits (0 = unlimited, default: 50)")
    parser.add_argument("-b", "--branches", default="",
                        help="Comma-separated branches to include (default: all)")
    parser.add_argument("--no-tags", action="store_true")
    parser.add_argument("--no-remote", action="store_true")
    parser.add_argument("--light", action="store_true",
                        help="Use light theme")
    parser.add_argument("--dark", action="store_true",
                        help="Use dark theme (default)")
    args = parser.parse_args()

    theme_name = "light" if args.light else "dark"
    theme = THEMES[theme_name]

    try:
        repo = git.Repo(args.repo, search_parent_directories=True)
    except git.InvalidGitRepositoryError:
        print(f"Error: '{args.repo}' is not a git repository.")
        sys.exit(1)

    branches = [b.strip() for b in args.branches.split(",") if b.strip()]
    max_commits = args.max_commits if args.max_commits > 0 else 0
    include_remote = not args.no_remote

    print(f"Repo:    {repo.working_dir}")
    print(f"Theme:   {theme_name}")
    print(f"Format:  {args.fmt}")
    print(f"Limit:   {'unlimited' if not max_commits else max_commits} commits")

    commits, seen = get_commits(repo, branches, max_commits, include_remote)
    print(f"Found:   {len(commits)} commits")

    ref_map = build_ref_map(repo, include_remote, args.no_tags)

    # Collect branch names for colour assignment
    branch_names = [h.name for h in repo.heads]
    branch_colours = assign_branch_colours(repo, branch_names, theme)

    dot = make_graph(commits, seen, ref_map, branch_colours, theme, args.fmt)

    out_path = Path(args.output)
    # graphviz appends the format extension automatically
    rendered = dot.render(filename=str(out_path), cleanup=True)
    print(f"Output:  {rendered}")


if __name__ == "__main__":
    main()
