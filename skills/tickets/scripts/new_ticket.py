#!/usr/bin/env python3
"""Create a ticket or subtask card on the Obsidian kanban board.

  new_ticket.py my-local-models --title "Local models" --goal "Done when ..."
  new_ticket.py PROJ-1234 --parent PROJ-1233      # the title comes from Jira

Prints the path of the new card. Never overwrites a card. A PROJECT-<number> card is
created only if the issue exists in Jira (checked with jira-cli).
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys

STATUSES = ["backlog", "todo", "in-progress", "in-review", "done", "wontfix"]
JIRA_RE = re.compile(r"[A-Z][A-Z0-9_]*-[1-9][0-9]*")
MY_RE = re.compile(r"my-[a-z0-9]+(-[a-z0-9]+)*")


def fail(msg):
    sys.exit(f"error: {msg}")


def properties(path):
    """Top-level one-line properties of a card, without quotes and comments."""
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    out = {}
    if not lines or lines[0].strip() != "---":
        return out
    for line in lines[1:]:
        if line.strip() == "---":
            break
        m = re.match(r"([A-Za-z0-9_-]+):\s*(.*)$", line)
        if m:
            out[m.group(1)] = re.sub(r"\s+#.*$", "", m.group(2)).strip("\"' ")
    return out


def jira(*args):
    try:
        return subprocess.run(["jira", *args], capture_output=True, text=True,
                              timeout=60, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        fail("cannot check Jira: jira-cli is not installed here. The card was not created")
    except (OSError, subprocess.TimeoutExpired) as e:
        fail(f"cannot check Jira: {e}. The card was not created")


def check_jira(key):
    """Return the fields of the issue, or stop if it does not exist. A rejected token also looks like a missing
    issue, so a missing issue is reported only if Jira shows other issues in the project."""
    p = jira("issue", "view", key, "--raw")
    if p.returncode == 0:
        try:
            issue = json.loads(p.stdout)
            found, fields = issue.get("key"), issue.get("fields") or {}
        except (ValueError, AttributeError):
            fail("cannot check Jira: unexpected answer from jira-cli. The card was not created")
        if found != key:
            fail(f"{key} is now {found} in Jira. Use that number. The card was not created")
        return fields
    message = (p.stderr or p.stdout).strip()
    if "does not exist" in message.lower() or "404" in message:
        project = key.rsplit("-", 1)[0]
        probe = jira("issue", "list", "-q", f"project = {project}", "--plain", "--no-headers",
                     "--columns", "key", "--paginate", "1")
        if probe.returncode == 0 and any(
            JIRA_RE.fullmatch(candidate) and candidate.startswith(f"{project}-")
            for candidate in probe.stdout.split()
        ):
            fail(f"{key} does not exist in Jira yet, or you have no access to it. The card was not created")
        fail(f"cannot check Jira: no issues in {project} were visible. Check the Jira "
             "configuration and project permissions. The card was not created")
    fail(f"cannot check Jira: {message[:300] or 'jira-cli failed'}. The card was not created")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("name", help="PROJECT-<number> or my-<slug>")
    p.add_argument("--title", help="required for my-*; default for Jira issues: the Jira summary")
    p.add_argument("--goal", help="what to achieve and when it is done; may be several lines")
    p.add_argument("--description", help="one line; default: the title")
    p.add_argument("--next", default="", help="the next concrete step")
    p.add_argument("--status", choices=STATUSES, default="todo")
    p.add_argument("--parent", help="parent ticket; makes this card a subtask")
    p.add_argument("--label", choices=["Work", "Personal"], help="only if the default for the name is wrong")
    p.add_argument("--with-files", action="store_true", help="create the files folder and link it")
    p.add_argument("--vault", default=os.environ.get("TICKETS_VAULT"),
                   help="Obsidian vault path (default: TICKETS_VAULT)")
    a = p.parse_args()

    if not a.vault:
        fail("set TICKETS_VAULT or pass --vault with the Obsidian vault path")

    claude = os.path.join(os.path.expanduser(a.vault), "Claude")
    board = os.path.join(claude, "board")
    if not os.path.isdir(board):
        fail(f"no board at {board}; pass --vault")

    is_jira = bool(JIRA_RE.fullmatch(a.name))
    if not is_jira and not MY_RE.fullmatch(a.name):
        fail("the name must be PROJECT-<number> or my-<slug> (lowercase English, hyphens)")
    for field in ("title", "description", "next"):
        if "\n" in (getattr(a, field) or ""):
            fail(f"--{field} must be one line")
    if not is_jira and not (a.title or "").strip():
        fail("--title is required for a my-* card")

    card = os.path.join(board, a.name + ".md")
    if os.path.exists(card):
        fail(f"the card already exists: {card}")

    if a.parent:
        if not is_jira or not JIRA_RE.fullmatch(a.parent):
            fail("a subtask needs its own Jira number (PROJECT-<number>)")
        if a.parent == a.name:
            fail("a ticket cannot be its own parent")
        parent_card = os.path.join(board, a.parent + ".md")
        if not os.path.isfile(parent_card):
            fail(f"no card for the parent {a.parent}; create it first")
        if properties(parent_card).get("type") == "subtask":
            fail(f"{a.parent} is a subtask and cannot be a parent")

    notes = []
    if is_jira:
        jira_url = os.environ.get("JIRA_URL", "").strip().rstrip("/")
        if not jira_url:
            fail("set JIRA_URL to your Jira site base URL before creating a Jira card")
        issue = check_jira(a.name)
        a.title = (a.title or "").strip() or issue.get("summary") or a.name
        jira_parent = (issue.get("parent") or {}).get("key")
        if (issue.get("issuetype") or {}).get("subtask") and not a.parent:
            fail(f"{a.name} is a subtask in Jira. Run again with --parent {jira_parent or 'PROJECT-<number>'}")
        if a.parent and jira_parent and jira_parent != a.parent:
            notes.append(f"in Jira the parent of {a.name} is {jira_parent}, not {a.parent}")
        jira_status = (issue.get("status") or {}).get("name")
        if jira_status:
            notes.append(f"Jira status: {jira_status}; card status: {a.status}")

    folder = os.path.join(claude, "tickets", a.name)
    if a.with_files:
        os.makedirs(folder, exist_ok=True)

    def q(text):  # a JSON string is also a valid YAML string
        return json.dumps(text, ensure_ascii=False)

    fields = [("status", a.status), ("next", q(a.next.strip())),
              ("date", datetime.date.today().isoformat()),
              ("description", q((a.description or a.title).strip()))]
    if is_jira:
        fields += [("jira", a.name), ("jira-url", f"{jira_url}/browse/{a.name}")]
    if a.parent:
        fields += [("type", "subtask"), ("parent", q(f"[[{a.parent}]]"))]
    if a.label:
        fields.append(("label", a.label))
    if os.path.isdir(folder):
        fields.append(("files", q(f"[[Claude/tickets/{a.name}/index|Файлы]]")))

    text = "---\n" + "".join(f"{k}: {v}\n" for k, v in fields) + "---\n\n"
    text += f"# {a.name}: {a.title.strip()}\n"
    if (a.goal or "").strip():
        heading = "Цель" if re.search("[А-Яа-яЁё]", a.goal) else "Goal"
        text += f"\n## {heading}\n\n{a.goal.strip()}\n"
    with open(card, "x", encoding="utf-8") as f:
        f.write(text)
    print(card)
    for note in notes:
        print("note: " + note)


if __name__ == "__main__":
    main()
