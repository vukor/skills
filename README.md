# skills

A collection of reusable agent skills for AI coding assistants (OpenCode, Claude Code, Cursor, and others).

Skills are loaded by the runtime and tell the agent when and how to do specific things. This repo is installable with the [`skills` CLI](https://github.com/vercel-labs/skills).

## Install a skill

```bash
# Install all skills globally (auto-detects your agent)
npx skills add vukor/skills --global

# Install a specific skill
npx skills add vukor/skills --skill pr-review-request --global
npx skills add vukor/skills --skill tech-design-doc --global
npx skills add vukor/skills --skill doc-digest --global
npx skills add vukor/skills --skill pr-digest --global
npx skills add vukor/skills --skill pr-autoreview --global
npx skills add vukor/skills --skill explain-diff-html --global
npx skills add vukor/skills --skill opencode-permissions --global
npx skills add vukor/skills --skill opencode-session-finder --global
npx skills add vukor/skills --skill opencode-session-manager --global
npx skills add vukor/skills --skill improve-skills --global
npx skills add vukor/skills --skill inbox-triage --global
npx skills add vukor/skills --skill search-sessions --global
npx skills add vukor/skills --skill tickets --global
npx skills add vukor/skills --skill esp-lessons-extract --global

# Preview what is available without installing
npx skills add vukor/skills --list
```

You can also target a specific agent:

```bash
npx skills add vukor/skills --skill pr-review-request --agent opencode --global
```

## Skills

### pr-review-request

Fetches the current user's open GitHub pull requests and formats them as a clean, plain-text message ready to paste into any team chat (Slack, Teams, Discord, Mattermost) or email.

Trigger phrases: "list my open PRs", "write a message to my team about my PRs", "draft a PR review request", "what PRs do I have open"

**Requirements:** [GitHub CLI (`gh`)](https://cli.github.com/) installed and authenticated (`gh auth login`).

### tech-design-doc

Writes Technical Design Documents (TDDs) — the architectural blueprints that explain how a system or feature will be built before a single line of production code is written. Asks 3–5 clarifying questions first, then generates a structured document saved to `docs/design/`.

Trigger phrases: "write a TDD", "create a technical design document", "design doc", "tech spec", "system design document", "architectural design doc"

### doc-digest

Helps a reviewer get through a long tech spec, design doc, requirements doc, or proposal (file, Notion link, or URL). Works one step at a time and keeps every output much shorter than the document: a brief, a consistency check, stress-test questions, draft review comments, and a decision.

Trigger phrases: "help me review this spec", "digest this design doc", "I need to give feedback on this proposal", "sign off on this RFC"

### pr-digest

Helps a reviewer get through a pull request someone else opened, often agent-authored. Works one step at a time: triage, a short brief with a reading map, checks it actually runs, an HTML explanation to read before the diff, a reading session, stress-test questions, draft review comments, and a decision. Never posts anything without the reviewer's go-ahead.

Trigger phrases: "help me review this PR", "digest this pull request", "should I approve this PR", "walk me through PR #123"

**Requirements:** [GitHub CLI (`gh`)](https://cli.github.com/) installed and authenticated (`gh auth status`); the `explain-diff-html` skill from this repo; [Plannotator](https://github.com/backnotprop/plannotator) for reading the diff.

### pr-autoreview

Runs unattended reviews for specific GitHub pull requests or the PRs waiting for your approval. Writes a report for each reviewed PR with a recommended verdict and an overview of the run. When there are comments to post, it saves them in a pending GitHub review for you to edit and submit.

Trigger phrases include "review the PRs waiting for me", "auto-review my review queue", and "run the autoreview on PR 123".

Requires an authenticated `gh` CLI, Claude Code, and revmux, the multi-agent review tool developed by Umputun. Configure a directory for the review reports in your agent instructions or specify it in your request. Codex CLI can serve as a second reviewer, and the `explain-diff-html` skill can generate an HTML walkthrough. [GitHub CLI](https://cli.github.com/) · [Claude Code](https://claude.com/claude-code) · [revmux](https://github.com/umputun/revmux) · [Skill instructions](skills/pr-autoreview/SKILL.md)

### explain-diff-html

Writes a rich, interactive explanation of a code change, diff, branch, or PR as one self-contained HTML page: background, intuition with diagrams and toy data, a code walkthrough, and a five-question quiz. Saves it next to the review notes in the user's wiki and opens it in the browser. `pr-digest` runs it in the background before the reviewer reads the diff.

Trigger phrases: "explain this PR in HTML", "explain this diff", "help me understand what this branch changes"

**Requirements:** [GitHub CLI (`gh`)](https://cli.github.com/) for PR URLs; `open` (macOS) or `xdg-open` (Linux) to open the page.

Based on Geoffrey Litt's prompt: https://gist.github.com/geoffreylitt/a29df1b5f9865506e8952488eac3d524

### opencode-permissions

Manages bash command permissions in `~/.config/opencode/opencode.json`. Adds, broadens, or reviews glob-pattern permission entries so that frequently-used safe commands are auto-allowed without repeated confirmation prompts.

Trigger phrases: "allow this command", "update permissions for commands I asked about", "add permission for X", "fix opencode config permissions"

### opencode-session-finder

Searches the local OpenCode SQLite database for past sessions whose message content matches a text query. Returns a table of matching sessions (id, last updated, directory, title) so the user can resume the right one.

Trigger phrases: "find my opencode session about X", "which session did I discuss Y in", "I forgot the work directory but I remember something that was said"

**Requirements:** `sqlite3` CLI available on PATH.

### opencode-session-manager

Backs up and restores OpenCode sessions from the local SQLite database. Exports a session to JSON files and re-imports it into the same or a different installation.

Trigger phrases: "backup session ses_...", "restore session from backup", "migrate session to another machine", "save a copy of this session"

**Requirements:** `sqlite3` and `python3` available on PATH.

### improve-skills

Reviews past Claude Code session transcripts for feedback on the skills used in them (corrections, interrupts, failed steps, missing instructions) and proposes minimal old-to-new diffs, one skill at a time. Nothing is written until the user approves each diff. A single explicit correction is enough; other signals must recur across sessions first. User-invoked only: run `/improve-skills`, `/improve-skills <skill-name>`, `/improve-skills --since YYYY-MM-DD`, `/improve-skills --report <file.html>` or `/improve-skills help`.

**Scheduled report (optional, macOS):** `scripts/scheduled-run.sh` runs the skill headless with `--report`: it drafts the proposals into one HTML page, opens it in the browser and changes nothing else; you apply proposals later with `/improve-skills`. `assets/improve-skills.plist.template` schedules it for Mondays at 12:00.

**Requirements:** `python3` on PATH. Reads `~/.claude/projects`; keeps its state in `~/.claude/improve-skills/`. The scheduled run needs macOS and the Mac awake and logged in at the scheduled time.

See [`skills/improve-skills/README.md`](skills/improve-skills/README.md) for setup, everyday use and the scheduled report.

### inbox-triage

Turns everything pasted into one scratch note in an Obsidian vault (`!Inbox/inbox.md`: links, sentences, half-formed ideas, no format) into one note per item with a review (pros, cons, comparison with the skills and plugins already installed) and a runbook for trying it, blockers first. Each item is replaced by a link to its note; a page that does not open stays marked and is retried next run. Notes are written in English by default; set another language in the request or your global instructions. `inbox.md` always uses the English format. It reads pages and writes only inside `!Inbox/`; it installs and runs nothing.

Trigger phrases: "triage my inbox", "go through my inbox", "I dropped some links into the inbox", `/inbox-triage`

**Scheduled run (optional, macOS):** `scripts/scheduled-run.sh` runs the skill headless with no shell, no user settings or MCP servers, and file access limited to the inbox, installed skills and the plugin cache. `assets/inbox-triage.plist.template` schedules it for Monday to Friday at 10:00: fill in its placeholders with absolute paths, save it to `~/Library/LaunchAgents/`, and load it with `launchctl bootstrap gui/$(id -u) <plist>`. Runs are logged to `~/Library/Logs/inbox-triage.log` by default.

**Requirements:** Claude Code logged in. The scheduled run needs macOS and the Mac awake and logged in at the scheduled time.

See [`skills/inbox-triage/README.md`](skills/inbox-triage/README.md) for setup, everyday use and the scheduled run.

### search-sessions

Searches past Claude Code, Codex and opencode sessions, by meaning or by keywords, for decisions, fixes, gotchas and project context, and answers with a synthesis plus source pointers. Uses the episodic-memory CLI, not its MCP server.

Trigger phrases: "last time", "we discussed", "do you remember", "why did we", "find the session where"

**Setup:** after installing the skill, run its setup script. It installs the CLI into `~/.local/share/episodic-memory`, links the wrapper and a search agent into `~/.claude`, and adds a `SessionStart` sync hook and permissions for the `search` and `read` commands to `~/.claude/settings.json` (it shows the diff and asks first). Run it again to update the CLI.

```bash
bash ~/.claude/skills/search-sessions/scripts/setup.sh              # install or update
bash ~/.claude/skills/search-sessions/scripts/setup.sh --check      # report what is in place
bash ~/.claude/skills/search-sessions/scripts/setup.sh --uninstall  # undo; keeps the search index
```

If you have the episodic-memory plugin, uninstall it: it adds an MCP server, a second skill and a second sync hook.

Keyword search (`--text`) finds the exchanges where each word of the query occurs in either message (user or assistant), in any order; its hits have no match %. It is not a phrase search, so the skill confirms a literal phrase in the transcript. It does not see tool calls or their output: for those the skill searches the raw transcripts.

**Requirements:** Claude Code; Node.js with `npm`; `curl`. `rg` is optional (searching raw transcripts; `grep` works too).

Built on [episodic-memory](https://github.com/obra/episodic-memory) by Jesse Vincent (MIT).

### tickets

Adds, updates, moves, lists, and closes tickets and subtasks on an Obsidian kanban board. It also drafts Jira issues. Each board card is a Markdown file named after a verified Jira issue key or, for local tickets, `my-<slug>`.

Trigger phrases include "put PROJ-1234 on the board", "add a subtask", and "show me what's in progress".

**Requirements:** Python 3 and an Obsidian vault with a `Claude/board/` folder. Provide the vault path in your request or set `TICKETS_VAULT`. For Jira-backed cards, authenticate [jira-cli](https://github.com/ankitpokhrel/jira-cli) and set `JIRA_URL` to your Jira site's base URL.

### esp-lessons-extract

Turns one English lesson from a Miro or similar whiteboard PDF into a Markdown cheat sheet (`lesson-N.md`). It appends vocabulary and translations to `dictionary.md` and IPA transcriptions and pronunciation drills to `transcriptions.md`.

Trigger phrases include "make a cheat sheet for lesson 2" and "add the phrases from this lesson to my dictionary".

**Requirements:** A board PDF and either `uv` or a Python environment with Pillow and PyMuPDF. Tesseract is optional for OCR.

## Repository layout

```
skills/<skill-name>/
  SKILL.md              skill instructions and front matter
  evals/evals.json      test prompts and assertions (for development use)
  scripts/              optional helper scripts
  references/           optional reference docs
  assets/               optional templates or files
docs/decisions/         architecture decision records
AGENTS.md               instructions for AI agents working in this repo
```

## Contributing

See `AGENTS.md` for the conventions that govern this repository (naming rules, publishability requirements, plain-text output rules, and the eval workflow).

## License

MIT
