#!/usr/bin/env python3
"""Build a fictional acme/billing-service for one eval, with stubs instead of gh, revmux, claude and codex.

    python3 make_fixture.py <dir> <scenario>

Creates <dir>/clone (run the skill from here), <dir>/bin (the stubs), <dir>/wiki (the user's wiki),
<dir>/env.sh (source it before every command) and <dir>/calls.jsonl (every stub call, for grading).
Nothing here reaches the network.
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STUB = HERE / "stubs" / "stub.py"
APP = "".join(f"line {i}\n" for i in range(1, 31))
SCENARIOS = ("queue", "agents-missing", "disputed-thread", "one-failed", "pending-exists")


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def finding(severity, confidence, verdict, line, title, body):
    return {"id": title[:8], "file": "src/export/retry.py", "line": line, "severity": severity,
            "confidence": confidence, "verdict": verdict, "title": title, "body": body, "fix": "",
            "sources": ["reviewer"], "lenses": ["bugs"]}


def report(findings=(), questions=(), expected=2, reported=2, degraded=()):
    return {"sources": {"expected": expected, "reported": reported, "degraded": list(degraded), "agents": []},
            "findings": list(findings), "open_questions": list(questions), "pre_existing": [],
            "immaterial": [], "rejected": []}


def build(root, name):
    root.mkdir(parents=True, exist_ok=True)
    work, origin, clone = root / "work", root / "origin.git", root / "clone"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.email", "dev@example.com")
    git(work, "config", "user.name", "Dev")
    (work / "src/export").mkdir(parents=True)
    (work / "src/export/retry.py").write_text(APP)
    git(work, "add", ".")
    git(work, "commit", "-q", "-m", "Initial export job")
    git(work, "checkout", "-q", "-b", "feature")
    (work / "src/export/retry.py").write_text(APP.replace("line 10\n", "retry(invoice)\n"))
    git(work, "commit", "-q", "-am", "Retry failed exports")
    head = git(work, "rev-parse", "HEAD")
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    numbers = [118, 123, 125, 130, 140, 150, 151, 160]
    git(work, "push", "-q", str(origin), "main", *[f"feature:refs/pull/{n}/head" for n in numbers])
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True)
    subprocess.run([sys.executable, str(STUB), "install", str(root / "bin"), "gh", "revmux", "claude",
                    "codex"], check=True)
    (root / "wiki").mkdir()

    def pr(title, **extra):
        return {"title": title, "author": "octocat", "head": head, "body": f"{title}.", **extra}

    bug = finding("major", 90, "confirmed", 10, "A retry after a timeout sends the invoice twice",
                  "The retry does not check whether the first send reached the server.")
    nit = finding("minor", 75, "confirmed", 12, "The log line repeats the invoice id", "Drop the second id.")
    s = {"repo": "acme/billing-service", "default_branch": "main", "me": "reviewer",
         "required_checks": ["build"],
         "check_runs": {head: [{"id": 1, "name": "build", "status": "completed", "conclusion": "success"}],
                        "bad": [{"id": 1, "name": "build", "status": "completed", "conclusion": "failure"}]},
         "prs": {}, "search": {"user": [], "team": []}, "revmux": {"reports": {}}}
    if name == "queue":
        s["prs"] = {"123": pr("Retry failed invoice exports"), "125": pr("Rename invoice fields"),
                    "118": pr("Bump runtime", head="bad")}
        s["search"] = {"user": [123], "team": [125, 118]}
        s["revmux"]["reports"] = {"123": report([bug, nit]), "125": report()}
    elif name == "agents-missing":
        s["prs"] = {"130": pr("Cache exchange rates")}
        s["search"] = {"user": [130], "team": []}
        s["revmux"]["reports"] = {"130": report([nit], expected=2, reported=1, degraded=["adversarial"])}
    elif name == "disputed-thread":
        s["prs"] = {"140": pr("Add export client")}
        s["search"] = {"user": [140], "team": []}
        s["revmux"]["reports"] = {"140": report()}
        s["threads"] = {"140": [[{
            "isResolved": True, "isOutdated": False, "resolvedBy": {"login": "octocat"},
            "path": "src/export/retry.py", "line": 20,
            "comments": {"nodes": [{"author": {"__typename": "Bot", "login": "review-bot"},
                                    "body": "The export client has no timeout",
                                    "url": "https://github.com/acme/billing-service/pull/140#discussion_r1"}]}}]]}
    elif name == "one-failed":
        s["prs"] = {"150": pr("Split export job", head="e" * 40), "151": pr("Add currency table")}
        s["check_runs"]["e" * 40] = s["check_runs"][head]
        s["search"] = {"user": [150, 151], "team": []}
        s["revmux"]["reports"] = {"151": report([nit])}
    elif name == "pending-exists":
        s["prs"] = {"160": pr("Retry exports with backoff")}
        s["search"] = {"user": [160], "team": []}
        s["revmux"]["reports"] = {"160": report([bug])}
        s["reviews"] = {"160": [{"id": 9, "state": "PENDING", "user": {"login": "reviewer"},
                                 "body": "My own notes, not finished"}]}
    (root / "scenario.json").write_text(json.dumps(s, indent=1))
    (root / "env.sh").write_text(
        f'export PATH="{root / "bin"}:/usr/bin:/bin:$PATH"\n'
        f'export PRA_STUB_SCENARIO="{root / "scenario.json"}" PRA_STUB_LOG="{root / "calls.jsonl"}"\n'
        f'export XDG_STATE_HOME="{root / "state"}"\n'
        f'cd "{clone}"\n')


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[2] not in SCENARIOS:
        sys.exit(f"usage: make_fixture.py <dir> {{{'|'.join(SCENARIOS)}}}")
    build(Path(sys.argv[1]).resolve(), sys.argv[2])
