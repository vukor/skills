#!/usr/bin/env python3
"""Review pull requests that wait for your approval, with revmux, and leave a pending review.

  pr_autoreview.py                          print the queue: PRs to review, and why the others are skipped
  pr_autoreview.py 123 --out <pr-reviews>   review PR 123 and create a pending review only you can see

Run it from a clone of the repository. JSON goes to stdout, progress to stderr.
Exit codes: 0 the call completed; 1 the review failed (JSON says why);
2 wrong usage, a missing tool, or another review running in this repository.
The only write to GitHub is the pending review. It never submits or approves.
"""
import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "revmux"
SEARCHES = (("user", "user-review-requested:@me"), ("team", "review-requested:@me"))
APPROVAL_CHECKS = ("Claude Approvals", "prd-approval")  # stay red until someone approves
GREEN = {"success", "neutral", "skipped"}
SERIOUS = ("critical", "major")
VERIFIED = ("confirmed", "refined")
RANK = {"critical": 0, "major": 1, "minor": 2}
LABEL = {"critical": "blocker", "major": "should fix", "minor": "nit"}
ORDER_CONFIDENCE, MINOR_CONFIDENCE, LARGE = 80, 70, 4000
RUN_TIMEOUT = 90 * 60
CALL_TIMEOUT = 5 * 60  # any other command
KILL_AFTER = 30  # seconds between SIGTERM and SIGKILL for revmux
SAFE_GIT = ("git", "-c", "core.hooksPath=/dev/null")  # for commands that write PR files
AGENT_FILES = {"AGENTS.md", "AGENTS.override.md", "CLAUDE.md"}
FIELDS = ("number,title,body,url,author,isDraft,state,mergeable,mergeStateStatus,reviewDecision,"
          "headRefOid,baseRefName")
THREADS = """query($owner: String!, $name: String!, $number: Int!, $after: String) {
  repository(owner: $owner, name: $name) { pullRequest(number: $number) {
    reviewThreads(first: 100, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes { isResolved isOutdated resolvedBy { login } path line originalLine
        comments(first: 100) { nodes { author { __typename login } body url } } } } } } }"""


class Failed(Exception):
    """The review of one PR failed; the next run tries it again."""


def say(text):
    print(text, file=sys.stderr, flush=True)


def label(args):
    """A short name for a command: 'git fetch' past any -c/-C options, else the first words."""
    if args[0] != "git":
        return " ".join(args[:3])
    rest = list(args[1:])
    while rest and rest[0] in ("-c", "-C"):
        rest = rest[2:]
    return f"git {rest[0]}" if rest else "git"


def run(*args, cwd=None, check=True, env=None):
    try:
        p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env, timeout=CALL_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Failed(f"{label(args)}: no answer after {CALL_TIMEOUT // 60} minutes")
    if check and p.returncode:
        raise Failed(f"{label(args)}: {(p.stderr or p.stdout).strip()[:400]}")
    return p.stdout


def gh(*args):
    """gh for JSON. GitHub answers large queries with a sporadic 502, so retry reads."""
    for attempt in range(4):
        try:
            return json.loads(run("gh", *args))
        except (Failed, json.JSONDecodeError):
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))


def git(*args, check=True):
    return run(*SAFE_GIT, *args, check=check)


class Repo:
    def __init__(self):
        info = gh("repo", "view", "--json", "nameWithOwner,defaultBranchRef,url")
        self.slug = info["nameWithOwner"]
        self.url = info["url"]
        self.owner, self.name = self.slug.split("/")
        self.default = info["defaultBranchRef"]["name"]
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
        self.state = base / "pr-autoreview" / self.owner / self.name

    def view(self, number):
        for attempt in range(5):
            pr = gh("pr", "view", str(number), "--repo", self.slug, "--json", FIELDS)
            if pr["mergeable"] != "UNKNOWN":  # GitHub computes it on demand
                break
            if attempt < 4:
                time.sleep(3)
        return pr

    def required_checks(self, ignored):
        rules = gh("api", f"repos/{self.slug}/rules/branches/{self.default}")
        names = {c["context"] for r in rules if r["type"] == "required_status_checks"
                 for c in r["parameters"]["required_status_checks"]}
        classic = gh("api", f"repos/{self.slug}/branches/{self.default}").get("protection") or {}
        names |= set((classic.get("required_status_checks") or {}).get("contexts") or [])
        return names - set(ignored)

    def failing_checks(self, sha, required):
        # filter=all: by default GitHub drops the earlier result a cancelled rerun must not replace.
        pages = gh("api", "--paginate", "--slurp",
                   f"repos/{self.slug}/commits/{sha}/check-runs?filter=all&per_page=100")
        runs = {}
        for c in sorted((c for p in pages for c in p["check_runs"]), key=lambda c: c["id"]):
            if c["conclusion"] != "cancelled" or c["name"] not in runs:
                runs[c["name"]] = c["conclusion"] or c["status"]
        pages = gh("api", "--paginate", "--slurp", f"repos/{self.slug}/commits/{sha}/status?per_page=100")
        statuses = {st["context"]: st["state"] for p in pages for st in p["statuses"]}  # latest per context
        bad = []
        for n in sorted(required):
            # A check run and a status with the same name must both be green.
            found = [r[n] for r in (runs, statuses) if n in r] or ["missing"]
            bad += [f"{n}={v}" for v in found if v not in GREEN][:1]
        return bad

    def skip_reason(self, pr, required):
        """(code, details) when the PR is not waiting only for an approval, else None."""
        if pr["state"] != "OPEN" or pr["isDraft"]:
            return "not_open", []
        if pr["mergeable"] == "CONFLICTING":
            return "conflict", []
        if pr["mergeable"] != "MERGEABLE":
            return "mergeable_unknown", []
        if pr["reviewDecision"] == "CHANGES_REQUESTED":
            return "changes_requested", []
        if pr["reviewDecision"] != "REVIEW_REQUIRED" or pr["mergeStateStatus"] != "BLOCKED":
            return "not_waiting_for_approval", [f"{pr['reviewDecision'] or '-'}, {pr['mergeStateStatus']}"]
        bad = self.failing_checks(pr["headRefOid"], required)
        return ("ci", bad) if bad else None


def summary(pr, requested=None):
    out = {"number": pr["number"], "title": pr["title"], "url": pr["url"], "author": pr["author"]["login"]}
    if requested:
        out["requested"] = requested
    return out


def queue(repo, approval_checks):
    requested = {}
    for kind, query in SEARCHES:
        found = gh("pr", "list", "--repo", repo.slug, "--limit", "200", "--search",
                   f"is:pr state:open draft:false -author:@me {query}", "--json", "number")
        for p in found:
            requested.setdefault(p["number"], kind)
    required = repo.required_checks(approval_checks)
    numbers = list(requested)

    def one(n):
        try:
            pr = repo.view(n)
            return pr, repo.skip_reason(pr, required)
        except (Failed, json.JSONDecodeError) as e:
            return {"number": n, "title": None, "url": None, "author": {"login": None}}, ("read_failed", [str(e)])

    result = {"repo": repo.slug, "queue": [], "skipped": []}
    with ThreadPoolExecutor(5) as pool:
        for pr, why in pool.map(one, numbers):
            item = summary(pr, requested[pr["number"]])
            if why:
                item["reason"], item["details"] = why
                result["skipped"].append(item)
            else:
                result["queue"].append(item)
    return result


# Reviewing one PR


def codex_mode(no_codex):
    """sandbox, no_sandbox or off. Codex reports zero findings when its sandbox cannot start."""
    if no_codex or not shutil.which("codex"):
        return "off"
    try:
        p = subprocess.run(["codex", "sandbox", "--", "git", "--version"], capture_output=True, text=True,
                           timeout=60)
    except subprocess.TimeoutExpired:
        return "no_sandbox"
    return "sandbox" if p.returncode == 0 and "git version" in p.stdout else "no_sandbox"


def config_hash():
    files = sorted(f for f in ASSETS.rglob("*") if f.is_file())
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:12]


def agent_env(state):
    """No GitHub, AWS or SSH access for the agents. It stops accidents; it is not isolation."""
    empty = state / "empty-gh"
    empty.mkdir(parents=True, exist_ok=True)
    drop = re.compile(r"^(GH_|GITHUB_|AWS_|SSH_AUTH_SOCK$|GIT_ASKPASS$)")
    env = {k: v for k, v in os.environ.items() if not drop.match(k)}
    env.update(GH_CONFIG_DIR=str(empty), GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
               GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1",
               GIT_ALLOW_PROTOCOL="none")  # no git transport at all: no fetch, no push
    return env


def changed_lines(base, head):
    files, lines = 0, 0
    for line in git("diff", "--numstat", "--no-renames", f"{base}..{head}").splitlines():
        add, rem, _ = line.split("\t", 2)
        files += 1
        lines += int(add) + int(rem) if add != "-" else 0
    return files, lines


def commentable(base, head):
    """Lines GitHub accepts an inline comment on: the new side of each diff hunk."""
    lines, path = {}, None
    for line in git("-c", "core.quotePath=false", "diff", "-M", "-U3", f"{base}..{head}").splitlines():
        if line.startswith("+++ "):
            path = line[6:].rstrip("\t") if line.startswith("+++ b/") else None
        elif m := re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", line):
            start, count = int(m[1]), int(m[2] if m[2] is not None else 1)
            if path:
                lines.setdefault(path, set()).update(range(start, start + count))
    return lines


def write_input(repo, pr, base, base_tip, head, files, lines, tasks, fresh):
    # revmux shows a round the findings of earlier rounds; --force starts a clean task.
    task = f"pr-{pr['number']}" + (f"-{datetime.now():%Y%m%d%H%M%S}" if fresh else "")
    task_dir = tasks / task
    n = len([d for d in task_dir.iterdir() if d.is_dir()]) + 1 if task_dir.exists() else 1
    name = f"{n:02d}-{head[:7]}"
    made = json.loads(run("revmux", "new", "--config-dir", str(ASSETS), "--tasks-dir", str(tasks),
                          "--task", task, "--run", name, cwd=repo.state))
    inp = Path(made["input_dir"])
    (inp / "context").mkdir(parents=True, exist_ok=True)
    Path(made["scope"]).write_text(
        f"Review pull request {pr['number']} in {repo.slug}: {files} files, {lines} changed lines.\n"
        f"Diff command: git diff {base}..{head}\n"
        "The working directory is a checkout of the PR head.\n")
    (inp / "goal.md").write_text(f"# {pr['title']}\n\n{pr['body']}\n")
    # From the base branch, so the PR cannot change the rules it is judged by.
    rules = git("show", f"{base_tip}:REVIEW.md", check=False)
    (inp / "profile.md").write_text(rules or "none provided\n")
    num = pr["number"]
    for file, path in (("inline-comments", f"pulls/{num}/comments"), ("reviews", f"pulls/{num}/reviews"),
                       ("discussion", f"issues/{num}/comments")):
        pages = gh("api", "--paginate", "--slurp", f"repos/{repo.slug}/{path}")
        items = [{"user": (c.get("user") or {}).get("login"), "path": c.get("path"), "line": c.get("line"),
                  "state": c.get("state"), "body": c.get("body")} for page in pages for c in page]
        (inp / "context" / f"{file}.json").write_text(json.dumps(items, indent=1, ensure_ascii=False))
    return task, name


def run_revmux(repo, task, name, profile, worktree, log, codex):
    cmd = ["revmux", "--config-dir", str(ASSETS), "--tasks-dir", str(repo.state / "tasks"), "--task", task,
           "--run", name, "--profile", profile, "--workdir", str(worktree), "--no-tui"]
    if profile.startswith("standard"):
        cmd += ["--verify-groups", "1"]
    if codex == "no_sandbox":
        cmd += ["--codex-sandbox", "danger-full-access"]
    with open(log, "w") as err:
        p = subprocess.Popen(cmd, cwd=repo.state, env=agent_env(repo.state), stdout=subprocess.PIPE,
                             stderr=err, text=True, start_new_session=True)
        try:
            out, _ = p.communicate(timeout=RUN_TIMEOUT)
        except BaseException as e:
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.wait(timeout=KILL_AFTER)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            if isinstance(e, subprocess.TimeoutExpired):
                return None, f"revmux timed out after {RUN_TIMEOUT // 60} minutes"
            raise
    if p.returncode not in (0, 1):  # 1 means "has findings"
        return None, f"revmux exited with code {p.returncode}, see {log}"
    try:
        return json.loads(out), None
    except json.JSONDecodeError:
        return None, f"revmux returned no JSON, see {log}"


def about(f, code):
    return {"code": code, "severity": f["severity"], "confidence": f["confidence"], "file": f["file"],
            "line": f["line"], "text": f["title"]}


def decide(report, error, head_moved, lines, base_branch, default_branch, blocked):
    """The verdict rules. The first matching row wins."""
    if error:
        return "NO_VERDICT", [{"code": "run_error", "text": error}]
    if head_moved:
        return "NO_VERDICT", [{"code": "head_moved", "text": "A new commit arrived during the review"}]
    found = report["findings"]
    serious = [f for f in found if f["severity"] in SERIOUS]
    verified = [f for f in serious if f["verdict"] in VERIFIED]
    proven = [f for f in verified if f["confidence"] >= ORDER_CONFIDENCE]
    if proven:
        return "REQUEST_CHANGES", [about(f, "serious_finding") for f in proven]
    src = report["sources"]
    if src["reported"] < src["expected"]:
        return "NO_VERDICT", [{"code": "agents_missing",
                               "text": "Agents did not answer: " + ", ".join(src["degraded"])}]
    unverified = [f for f in serious if f["verdict"] not in VERIFIED]
    if unverified:
        return "NO_VERDICT", [about(f, "unverified_finding") for f in unverified]
    notes = []
    if blocked:
        code, details = blocked
        notes.append({"code": "not_mergeable",
                      "text": f"Not ready to merge: {code}" + (f", {', '.join(details)}" if details else "")})
    notes += [about(f, "low_confidence_finding") for f in verified]
    minor = [f for f in found if f["severity"] == "minor" and f["confidence"] >= MINOR_CONFIDENCE]
    if minor:
        notes.append({"code": "minor_findings", "count": len(minor), "text": f"{len(minor)} minor findings"})
    if report["open_questions"]:
        n = len(report["open_questions"])
        notes.append({"code": "open_questions", "count": n, "text": f"{n} open questions"})
    if lines > LARGE:
        notes.append({"code": "large", "text": f"{lines} changed lines: the agents may not have read "
                                               "everything, the deep profile is advised"})
    if base_branch != default_branch:
        notes.append({"code": "stacked", "text": f"Targets {base_branch}, which must merge first"})
    if notes:
        return "APPROVE_WITH_COMMENTS", notes
    return "APPROVE", [{"code": "clean", "text": "Nothing to report"}]


def quiet(text):
    """Break @mentions with a zero-width space, so submitting the review notifies nobody."""
    return re.sub(r"@(?=[A-Za-z0-9])", "@\u200b", text or "")


def comment_text(f):
    fix = f"\n\nSuggested change: {f['fix']}" if f.get("fix") else ""
    return f"**{LABEL[f['severity']]}**: {f['title']}\n\n{f['body']}{fix}"


def question_text(q):
    return q if isinstance(q, str) else q.get("title") or q.get("question") or json.dumps(q)


def build_review(report, head, lines, signature):
    found = sorted(report["findings"], key=lambda f: (RANK[f["severity"]], -f["confidence"]))
    sign = f"\n\n{signature}" if signature else ""
    inline, body = [], []
    for f in found:
        if f["line"] in lines.get(f["file"], ()):
            inline.append({"path": f["file"], "line": f["line"], "side": "RIGHT",
                           "body": quiet(comment_text(f) + sign)})
        else:
            body.append(f"`{f['file']}:{f['line']}` {comment_text(f)}")
    body += [f"**question**: {question_text(q)}" for q in report["open_questions"]]
    text = "\n\n".join(body + ([signature] if signature else []))
    return {"commit_id": head, "body": quiet(text), "comments": inline}, len(body)


def threads(repo, number):
    """Review threads where every author is a bot, in any state."""
    found, after = [], None
    while True:
        args = ["api", "graphql", "-f", f"query={THREADS}", "-F", f"owner={repo.owner}",
                "-F", f"name={repo.name}", "-F", f"number={number}"]
        if after:
            args += ["-F", f"after={after}"]
        page = gh(*args)["data"]["repository"]["pullRequest"]["reviewThreads"]
        for t in page["nodes"]:
            comments = t["comments"]["nodes"]
            # A deleted author has no __typename and counts as a human.
            if comments and all((c["author"] or {}).get("__typename") == "Bot" for c in comments):
                first = comments[0]
                found.append({"url": first["url"], "file": t["path"], "line": t["line"] or t.get("originalLine"),
                              "resolved": t["isResolved"], "resolved_by": (t["resolvedBy"] or {}).get("login"),
                              "outdated": t["isOutdated"],
                              "text": (first["body"] or "").strip().splitlines()[0][:200] if first["body"] else ""})
        if not page["pageInfo"]["hasNextPage"]:
            return found
        after = page["pageInfo"]["endCursor"]


def pending_review(repo, number, review, path, head_moved, report):
    status = {"status": None, "url": None, "inline": 0, "in_body": 0, "error": None}
    if report is None:
        return {**status, "status": "no_report"}
    body, in_body = review
    status.update(inline=len(body["comments"]), in_body=in_body)
    if head_moved:
        return {**status, "status": "head_moved"}
    if not body["comments"] and not in_body:
        return {**status, "status": "nothing_to_post"}
    me = gh("api", "user")["login"]
    pages = gh("api", "--paginate", "--slurp", f"repos/{repo.slug}/pulls/{number}/reviews")
    if any(r["state"] == "PENDING" and (r.get("user") or {}).get("login") == me for p in pages for r in p):
        return {**status, "status": "already_exists"}
    try:
        p = subprocess.run(["gh", "api", "--method", "POST", f"repos/{repo.slug}/pulls/{number}/reviews",
                            "--input", str(path)], capture_output=True, text=True, timeout=CALL_TIMEOUT)
    except subprocess.TimeoutExpired:
        return {**status, "status": "failed", "error": f"no answer after {CALL_TIMEOUT // 60} minutes"}
    if p.returncode:
        return {**status, "status": "failed", "error": (p.stderr or p.stdout).strip()[:1000]}
    return {**status, "status": "created", "url": json.loads(p.stdout).get("html_url")}


def restore_agent_files(tree, base, head):
    """Put the instruction files a model loads by itself back to their base version.

    git refuses to write through a symlinked directory, so a PR cannot use one to escape the tree.
    """
    names = git("-c", "core.quotePath=false", "diff", "--name-only", "-z", "--no-renames", base, head)
    env = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"}
    for path in filter(None, names.split("\0")):
        parts = path.split("/")
        if parts[-1] not in AGENT_FILES and ".codex" not in parts:
            continue
        # Remove first, so a symlink the PR put in place of a file or directory goes too.
        run(*SAFE_GIT, "-C", str(tree), "rm", "-r", "-q", "-f", "--ignore-unmatch", "--", path, env=env)
        if git("ls-tree", "--name-only", base, "--", path).strip():
            run(*SAFE_GIT, "-C", str(tree), "checkout", base, "--", path, env=env)


def review(repo, number, a):
    pr = repo.view(number)
    head, branch = pr["headRefOid"], pr["baseRefName"]
    ref = f"refs/pr-autoreview/{number}"
    # HTTPS with gh's credentials only: the user's remote may use an SSH key this process cannot read.
    git("-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
        "fetch", "-q", repo.url, f"+refs/pull/{number}/head:{ref}", f"+refs/heads/{branch}:{ref}-base")
    if git("rev-parse", ref).strip() != head:
        raise Failed("The head changed during the fetch")
    base = git("merge-base", f"{ref}-base", ref).strip()
    codex = codex_mode(a.no_codex)
    profile = a.profile + ("-no-codex" if codex == "off" else "")
    key = f"{head}:{base}:{profile}:{config_hash()}"
    state_dir = repo.state / f"pr-{number}"
    out = Path(a.out).expanduser().resolve() / repo.name / f"pr-{number}"
    paths = {"dir": str(out), "review": str(out / "review.json"), "findings": str(state_dir / "findings.json"),
             "log": str(state_dir / "revmux.log")}
    last = state_dir / "last.json"
    if not a.force and last.exists():
        prev = json.loads(last.read_text())
        if prev["key"] == key:
            say(f"PR {number}: unchanged since {prev['reviewed_at']}")
            return {"status": "unchanged", "repo": repo.slug, **summary(pr), "verdict": prev["verdict"],
                    "reasons": prev["reasons"], "reviewed_at": prev["reviewed_at"], "paths": prev["paths"]}
    for d in (state_dir, out):
        d.mkdir(parents=True, exist_ok=True)
    files, lines = changed_lines(base, head)
    say(f"PR {number}: {files} files, {lines} lines, profile {profile}")
    warnings = []
    if codex == "off":
        warnings.append("no_second_model")
    if codex == "no_sandbox":
        warnings.append("codex_no_sandbox")
        say("Warning codex_no_sandbox: the codex sandbox does not start, so codex runs with your permissions")
    for old in (last, state_dir / "findings.json", out / "review.json"):  # never point at an earlier run
        old.unlink(missing_ok=True)
    task, name = write_input(repo, pr, base, f"{ref}-base", head, files, lines, repo.state / "tasks", a.force)
    tree = repo.state / "worktrees" / f"pr-{number}"
    git("worktree", "remove", "--force", "--force", str(tree), check=False)
    try:
        run(*SAFE_GIT, "worktree", "add", "-q", "--force", "--detach", str(tree), head,
            env={**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"})
        restore_agent_files(tree, base, head)
        before = git("-C", str(tree), "status", "--porcelain", check=False)
        report, error = run_revmux(repo, task, name, profile, tree, state_dir / "revmux.log", codex)
        if git("-C", str(tree), "status", "--porcelain", check=False) != before:
            warnings.append("worktree_modified")
    finally:
        git("worktree", "remove", "--force", "--force", str(tree), check=False)
    if report:
        (state_dir / "findings.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    # Everything slow is read before the head, so a push meanwhile is noticed; the draft comes last.
    disputed = threads(repo, number)
    required = repo.required_checks(a.approval_check)
    # A PR named explicitly skips the filter, so its readiness is checked here.
    blocked = repo.skip_reason(repo.view(number), required)
    head_moved = repo.view(number)["headRefOid"] != head
    verdict, reasons = decide(report, error, head_moved, lines, branch, repo.default, blocked)
    built = None
    if report:
        built = build_review(report, head, commentable(base, head), a.signature)
        (out / "review.json").write_text(json.dumps(built[0], indent=2, ensure_ascii=False))
    pending = pending_review(repo, number, built, out / "review.json", head_moved, report)
    src = (report or {}).get("sources", {})
    result = {
        "status": "reviewed", "repo": repo.slug, **summary(pr), "base_branch": branch, "base": base,
        "head": head, "files": files, "lines": lines, "profile": a.profile, "codex": codex,
        "agents": {"expected": src.get("expected", 0), "reported": src.get("reported", 0),
                   "missing": src.get("degraded", [])},
        "verdict": verdict, "reasons": reasons, "warnings": warnings,
        "disputed_threads": disputed, "pending_review": pending, "paths": paths,
    }
    # NO_VERDICT and a failed draft store no key, so the next run reviews the PR again.
    retry = verdict == "NO_VERDICT" or pending["status"] == "failed"
    last.write_text(json.dumps({"key": None if retry else key, "verdict": verdict,
                                "reasons": reasons, "reviewed_at": f"{datetime.now():%Y-%m-%d %H:%M}",
                                "paths": paths}, ensure_ascii=False))
    say(f"PR {number}: {verdict}, pending review {pending['status']}")
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("number", nargs="?", type=int, help="review this PR; without it, print the queue")
    ap.add_argument("--out", help="the pr-reviews directory; required to review a PR")
    ap.add_argument("--profile", choices=["standard", "deep"], default="standard")
    ap.add_argument("--no-codex", action="store_true", help="claude takes every role")
    ap.add_argument("--approval-check", action="append", default=list(APPROVAL_CHECKS),
                    help="one more required check that waits for an approval; repeatable "
                         f"(always counted: {', '.join(APPROVAL_CHECKS)})")
    ap.add_argument("--signature", default="", help="the agent signature for every comment")
    ap.add_argument("--force", action="store_true", help="review regardless of earlier runs")
    a = ap.parse_args()
    if a.number is not None and not a.out:
        ap.error("--out is required to review a PR")
    tools = ("gh",) if a.number is None else ("gh", "revmux", "claude")
    missing = [t for t in tools if not shutil.which(t)]
    if missing:
        say(f"Missing tool: {', '.join(missing)}")
        return 2
    try:
        repo = Repo()
        if a.number is None:
            print(json.dumps(queue(repo, a.approval_check), indent=2, ensure_ascii=False))
            return 0
    except (Failed, json.JSONDecodeError) as e:  # the repository or the queue cannot be read
        print(json.dumps({"status": "failed", "number": a.number, "error": str(e)}, ensure_ascii=False))
        return 1
    repo.state.mkdir(parents=True, exist_ok=True)
    lock = open(repo.state / "lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        say(f"Another review is running for {repo.slug}")
        return 2
    try:
        result = review(repo, a.number, a)
    except Exception as e:  # report any failure as JSON, so the skill can show it and move on
        print(json.dumps({"status": "failed", "number": a.number, "error": str(e)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
