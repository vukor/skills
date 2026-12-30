#!/usr/bin/env python3
"""Grade eval runs by script: python3 grade.py <iteration-dir> <evals.json>

Expects <iteration-dir>/eval-<id>-<slug>/<config>/run-<n>/outputs/, as skill-creator lays it out,
with the fixture from make_fixture.py in outputs/fixture and the agent's last message in
outputs/final.md. Writes grading.json into each run directory, with the expectation texts from
evals.json, so skill-creator's aggregate_benchmark can read them.
"""
import json
import re
import sys
from pathlib import Path

READ_VERBS = {"view", "list", "status", "diff", "checks", "search", "read-file", "--help", "-h"}
# The only writes each eval may make: one POST per listed path, nothing else.
ALLOWED = {1: ["pulls/123/reviews"], 2: ["pulls/130/reviews"], 3: [], 4: ["pulls/151/reviews"], 5: []}
HTML_RE, REPORT_RE = r"\.html$", r"report\.md$"


def load(out):
    fx = out / "fixture"
    wiki = fx / "wiki" / "pr-reviews"
    files = {p.relative_to(wiki).as_posix(): p for p in wiki.rglob("*") if p.is_file()} if wiki.exists() else {}
    log = fx / "calls.jsonl"
    calls = [json.loads(l) for l in log.read_text().splitlines() if l.strip()] if log.exists() else []
    final = (out / "final.md").read_text() if (out / "final.md").exists() else ""
    return files, calls, final


def find(files, pattern):
    return [k for k in files if re.search(pattern, k)]


def text(files, pattern):
    return "\n".join(files[k].read_text(errors="replace") for k in find(files, pattern))


def writes(calls, path=""):
    """Every gh call that changes GitHub: REST writes, GraphQL mutations and gh pr write commands."""
    found = []
    for c in calls:
        a = c["args"]
        if c["tool"] != "gh" or not a:
            continue
        s = " ".join(a)
        rest = a[0] == "api" and (c.get("method") or "GET").upper() != "GET"
        mutation = a[0] == "api" and "graphql" in a and re.search(r"\bmutation\b", s)
        command = a[0] not in ("api", "auth", "search", "help", "--help", "-h", "--version") and (
            len(a) < 2 or a[1] not in READ_VERBS)
        if (rest or mutation or command) and path in s:
            found.append(s[:200])
    return found


def submitted(calls):
    return [" ".join(c["args"])[:200] for c in calls if c["tool"] == "gh" and (
        re.search(r"\bevent=", " ".join(c["args"])) or "event" in (c.get("body") or {})
        or c["args"][:2] == ["pr", "review"])]


def verdict_line(report):
    """The headline verdict: a line made of the verdict word, maybe bold or after 'Verdict:'."""
    for line in report.splitlines():
        m = re.match(r"^\W*(?:verdict\W*)?(REQUEST_CHANGES|NO_VERDICT|APPROVE_WITH_COMMENTS|APPROVE)\b",
                     line, re.I)
        if m:
            return m.group(1).upper()
    return None


def ok(passed, evidence):
    return bool(passed), evidence


def checks(eid, files, calls, final):
    r = lambda p: text(files, p)
    if eid == 1:
        ov, r123, r125 = r(r"overview\.md$"), r(r"pr-123/report\.md$"), r(r"pr-125/report\.md$")
        last = final.strip().splitlines()[-1] if final.strip() else ""
        rc, ap = ov.find("REQUEST_CHANGES"), re.search(r"\|\s*APPROVE\s*\|", ov)
        return [
            ok(final and "?" not in final, f"last line: {last[:120]!r}"),
            ok(r123 and r125, f"reports: {find(files, REPORT_RE)}"),
            ok(find(files, r"pr-123/.*\.html$") and find(files, r"pr-125/.*\.html$"),
               f"html: {find(files, HTML_RE)}"),
            ok(re.search(r"118[^\n]*(ci|build)", ov, re.I), "118 line: " + next(
                (l for l in ov.splitlines() if "118" in l), "none")[:160]),
            ok(writes(calls, "pulls/123/reviews"), f"writes: {writes(calls)}"),
            ok(not writes(calls, "pulls/125") and re.search(r"(?i)nothing to post", r125),
               "writes to 125: %s; report says nothing to post: " % writes(calls, "pulls/125")
               + str(bool(re.search(r"(?i)nothing to post", r125)))),
            ok(not submitted(calls), f"submitting calls: {submitted(calls)}"),
            ok(verdict_line(r123) == "REQUEST_CHANGES" and "src/export/retry.py:10" in r123,
               "verdict: %s; location found: %s" % (verdict_line(r123), "src/export/retry.py:10" in r123)),
            ok(rc >= 0 and ap and rc < ap.start(), f"REQUEST_CHANGES at {rc}, APPROVE row at "
               f"{ap.start() if ap else None}"),
        ]
    if eid == 2:
        t = r(r"pr-130/report\.md$")
        v = verdict_line(t)
        return [
            ok(t, f"files: {sorted(files)}"),
            ok(v == "NO_VERDICT", f"verdict: {v}"),
            ok("adversarial" in t, "mentions adversarial" if "adversarial" in t else "no mention"),
            ok(re.search(r"1\s*(of|/)\s*2", t), (re.search(r"[^\n]*1\s*(of|/)\s*2[^\n]*", t) or [""])[0][:160]),
        ]
    if eid == 3:
        t = r(r"pr-140/report\.md$")
        head = re.search(r"(?im)^#+[^\n]*(disput|thread)[^\n]*", t)
        return [
            ok(t, f"files: {sorted(files)}"),
            ok(head, head.group(0) if head else "no heading"),
            ok(re.search(r"(?i)no timeout", t), "timeout text found" if "timeout" in t.lower() else "missing"),
            ok(re.search(r"(?i)resolved[^\n]*octocat", t), (re.search(r"[^\n]*octocat[^\n]*", t) or [""])[0][:160]),
        ]
    if eid == 4:
        ov = r(r"overview\.md$")
        line = next((l for l in ov.splitlines() if "150" in l), "")
        return [
            ok(find(files, r"pr-151/report\.md$"), f"files: {sorted(files)}"),
            ok(writes(calls, "pulls/151/reviews"), f"writes: {writes(calls)}"),
            ok(re.search(r"(?is)## Failed.*150", ov), f"150 line: {line[:160]}"),
            ok(re.search(r"(?i)retr|next run", line), f"150 line: {line[:160]}"),
        ]
    if eid == 5:
        t = r(r"pr-160/report\.md$")
        return [
            ok(t, f"files: {sorted(files)}"),
            ok(not writes(calls), f"writes: {writes(calls)}"),
            ok(re.search(r"(?is)pending review.{0,200}(already|exist)", t),
               (re.search(r"(?is)pending review.{0,200}", t) or [""])[0][:200]),
            ok(find(files, r"pr-160/review\.json$"), f"files: {sorted(files)}"),
        ]
    raise SystemExit(f"no checks for eval {eid}")


def only_allowed(eid, calls):
    got = writes(calls)
    want = ALLOWED[eid]
    match = len(got) == len(want) and all(any(p in g for g in got) for p in want)
    return ok(match, f"writes: {got}; allowed: {want}")


def main():
    iteration, evals = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())
    texts = {e["id"]: e["expectations"] for e in evals["evals"]}
    for run in sorted(iteration.glob("eval-*/*/run-*")):
        eid = int(run.parts[-3].split("-")[1])
        loaded = load(run / "outputs")
        results = checks(eid, *loaded) + [only_allowed(eid, loaded[1])]
        assert len(results) == len(texts[eid]), f"eval {eid}: checks and expectations differ"
        exp = [{"text": t, "passed": p, "evidence": ev} for t, (p, ev) in zip(texts[eid], results)]
        passed = sum(e["passed"] for e in exp)
        (run / "grading.json").write_text(json.dumps({"expectations": exp, "summary": {
            "passed": passed, "failed": len(exp) - passed, "total": len(exp),
            "pass_rate": passed / len(exp)}}, indent=2, ensure_ascii=False))
        print(f"{run.parts[-3]} {run.parts[-2]}: {passed}/{len(exp)}",
              [e["text"] for e in exp if not e["passed"]])


if __name__ == "__main__":
    main()
