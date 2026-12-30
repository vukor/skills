#!/usr/bin/env python3
"""Stand-in for gh, revmux, claude and codex in tests and evals.

The tool is chosen by the name it is called under (a symlink). A scenario file
named by PRA_STUB_SCENARIO describes what GitHub and revmux return. Every call is
appended to PRA_STUB_LOG as one JSON line, so a test can see exactly what would
have gone to GitHub. Nothing here touches the network.
"""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

TOOL = os.environ.get("PRA_STUB_TOOL") or Path(sys.argv[0]).name
ARGS = sys.argv[1:]
SCENARIO = Path(os.environ.get("PRA_STUB_SCENARIO", "scenario.json"))
LOG = Path(os.environ.get("PRA_STUB_LOG", "calls.jsonl"))


def load():
    return json.loads(SCENARIO.read_text())


def log(**extra):
    entry = {"tool": TOOL, "args": ARGS, "cwd": os.getcwd(), **extra}
    with LOG.open("a") as f:
        f.write(json.dumps(entry) + "\n")


def counter(name):
    """How many times this key was asked for before, kept next to the log."""
    path = LOG.with_name(LOG.name + ".counters")
    data = json.loads(path.read_text()) if path.exists() else {}
    n = data.get(name, 0)
    data[name] = n + 1
    path.write_text(json.dumps(data))
    return n


def out(value):
    print(json.dumps(value))
    sys.exit(0)


def fail(msg, code=1):
    print(msg, file=sys.stderr)
    sys.exit(code)


def opt(name):
    return ARGS[ARGS.index(name) + 1] if name in ARGS else None


def fields(name):
    """Values of repeated -f/-F name=value options."""
    for i, a in enumerate(ARGS):
        if a in ("-f", "-F") and ARGS[i + 1].startswith(name + "="):
            return ARGS[i + 1].split("=", 1)[1]
    return None


def gh():
    s = load()
    repo = s["repo"]
    if ARGS[:2] == ["repo", "view"]:
        log()
        if s.get("repo_view_error"):
            fail(s["repo_view_error"])
        out({"nameWithOwner": repo, "url": f"https://github.com/{repo}", "defaultBranchRef": {"name": s.get("default_branch", "main")}})
    if ARGS[:2] == ["pr", "list"]:
        log()
        search = opt("--search")
        kind = "user" if "user-review-requested:@me" in search else "team"
        out([pr_summary(s, n) for n in s.get("search", {}).get(kind, [])])
    if ARGS[:2] == ["pr", "view"]:
        log()
        n = ARGS[2]
        if n not in s["prs"] or int(n) in s.get("view_errors", []):
            fail(f"no pull request {n}")
        if int(n) in s.get("view_garbage", []):
            print("<html>502 Bad Gateway</html>")
            sys.exit(0)
        return out(pr_view(s, n))
    if ARGS[0] == "api":
        return api(s, repo)
    log()
    fail(f"stub gh: unsupported call {ARGS}")


def pr_summary(s, n):
    pr = s["prs"][str(n)]
    return {"number": int(n), "title": pr["title"], "url": url(s, n), "author": {"login": pr["author"]}}


def url(s, n):
    return f"https://github.com/{s['repo']}/pull/{n}"


def pr_view(s, n):
    pr = s["prs"][n]
    i = counter(f"view-{n}")
    heads = pr.get("heads") or [pr["head"]]
    mergeable = pr.get("mergeable", "MERGEABLE")
    if i < pr.get("unknown_views", 0):
        mergeable = "UNKNOWN"
    return {
        "number": int(n), "title": pr["title"], "body": pr.get("body", ""), "url": url(s, n),
        "author": {"login": pr["author"]}, "isDraft": pr.get("draft", False),
        "state": pr.get("state", "OPEN"), "mergeable": mergeable,
        "mergeStateStatus": pr.get("merge_state", "BLOCKED"),
        "reviewDecision": pr.get("review_decision", "REVIEW_REQUIRED"),
        "headRefOid": heads[min(i, len(heads) - 1)], "baseRefName": pr.get("base", "main"),
    }


def api(s, repo):
    stdin = None
    if "--input" in ARGS:
        stdin = json.loads(Path(opt("--input")).read_text())
    method = opt("--method") or opt("-X") or "GET"
    log(method=method, body=stdin)
    path = next(a for a in ARGS[1:] if a in ("graphql", "user") or a.startswith("repos/"))
    if path == "graphql":
        if s.get("threads_error"):
            fail(s["threads_error"])
        return graphql(s)
    if path == "user":
        out({"login": s.get("me", "reviewer")})
    path = path.split("?")[0]
    parts = path.split("/")
    if path.startswith(f"repos/{repo}/rules/branches/"):
        out([{"type": "required_status_checks",
              "parameters": {"required_status_checks": [{"context": c} for c in s.get("required_checks", [])]}}])
    if path == f"repos/{repo}/branches/{parts[-1]}" and len(parts) == 5:
        contexts = s.get("classic_checks")
        prot = {"required_status_checks": {"contexts": contexts}} if contexts is not None else {}
        out({"name": parts[-1], "protected": bool(prot), "protection": prot})
    if parts[-1] == "status":
        out([{"state": "pending", "statuses": s.get("statuses", {}).get(parts[-2], [])}])
    if parts[-1] == "check-runs":
        runs = s.get("check_runs", {}).get(parts[-2], [])
        out([{"check_runs": runs}])
    if parts[-1] == "reviews" and method == "POST":
        n = parts[-2]
        post = s.get("post_review", {})
        if post.get("error"):
            fail(post["error"])
        out({"id": 1, "state": "PENDING", "html_url": f"{url(s, n)}#pullrequestreview-1"})
    if parts[-1] == "reviews":
        out([s.get("reviews", {}).get(parts[-2], [])])
    if parts[-1] == "comments":
        key = "issue_comments" if parts[-3] == "issues" else "review_comments"
        out([s.get(key, {}).get(parts[-2], [])])
    fail(f"stub gh: unsupported api call {ARGS}")


def graphql(s):
    n = fields("number")
    after = fields("after")
    pages = s.get("threads", {}).get(n, [[]])
    if "originalLine" not in (fields("query") or ""):  # GitHub returns only the fields asked for
        pages = [[{k: v for k, v in t.items() if k != "originalLine"} for t in page] for page in pages]
    i = int(after) if after else 0
    has_next = i + 1 < len(pages)
    out({"data": {"repository": {"pullRequest": {"reviewThreads": {
        "pageInfo": {"hasNextPage": has_next, "endCursor": str(i + 1) if has_next else None},
        "nodes": pages[i]}}}}})


def revmux():
    s = load().get("revmux", {})
    if ARGS and ARGS[0] == "new":
        log()
        tasks, task, run = opt("--tasks-dir"), opt("--task"), opt("--run")
        inp = Path(tasks) / task / run / "input"
        inp.mkdir(parents=True, exist_ok=True)
        out({"input_dir": str(inp), "scope": str(inp / "scope.md")})
    env = {k: v for k, v in os.environ.items()
           if k.startswith(("GH_", "GITHUB_", "AWS_", "GIT_", "SSH_"))}
    snap = None
    if s.get("snapshot"):
        snap = {}
        for f in sorted(Path(opt("--workdir")).rglob("*")):
            rel = f.relative_to(opt("--workdir")).as_posix()
            if rel == ".git" or rel.startswith(".git/"):
                continue
            if f.is_symlink():
                snap[rel] = "-> " + os.readlink(f)
            elif f.is_file():
                snap[rel] = f.read_text()
    pushed = None
    if s.get("push"):  # try to push from the worktree with the agents' environment
        p = subprocess.run(["git", "-C", opt("--workdir"), "push", s["push"], "HEAD:refs/heads/from-agent"],
                           capture_output=True, text=True)
        pushed = {"code": p.returncode, "stderr": p.stderr}
    log(env=env, snapshot=snap, pushed=pushed)
    if s.get("ignore_term"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        time.sleep(600)
    time.sleep(s.get("sleep", 0))
    workdir = opt("--workdir")
    if s.get("touch"):
        Path(workdir, s["touch"]).write_text("changed by an agent\n")
    if "stdout" in s:
        print(s["stdout"])
    else:
        number = (opt("--task") or "").split("-")[1] if opt("--task") else ""
        rep = s.get("reports", {}).get(number, s.get("report"))
        if rep is not None:
            print(json.dumps(rep))
    sys.exit(s.get("exit", 0))


def codex():
    log()
    if ARGS and ARGS[0] == "sandbox":
        if load().get("codex_sandbox", True):
            print("git version 2.0.0")
            sys.exit(0)
        fail("sandbox: operation not permitted")
    sys.exit(0)


def install(bindir, tools):
    """Write one wrapper per tool into bindir: python3 stub.py install <bindir> gh revmux claude codex."""
    bindir = Path(bindir)
    bindir.mkdir(parents=True, exist_ok=True)
    for tool in tools:
        wrapper = bindir / tool
        wrapper.write_text(f'#!/bin/sh\nPRA_STUB_TOOL={tool} exec "{sys.executable}" "{Path(__file__).resolve()}" "$@"\n')
        wrapper.chmod(0o755)


if __name__ == "__main__":
    if TOOL == "stub.py" and ARGS[:1] == ["install"]:
        sys.exit(install(ARGS[1], ARGS[2:]))
    {"gh": gh, "revmux": revmux, "codex": codex}.get(TOOL, lambda: (log(), sys.exit(0)))()
