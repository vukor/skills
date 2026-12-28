---
name: search-sessions
description: Search past Claude Code, Codex and opencode conversations for decisions, rationale, fixes, gotchas and project context. Use before saying "I don't know" or treating a topic as new, and whenever the user says "last time", "before", "we discussed", "do you remember" or "why did we". Uses the episodic-memory CLI, not MCP.
---

# Search sessions

Past sessions are indexed by the episodic-memory CLI. Search them with the wrapper `~/.claude/bin/episodic-memory`. There is no MCP server for this: do not look for `mcp__plugin_episodic-memory_*` tools.

Built on [episodic-memory](https://github.com/obra/episodic-memory) by Jesse Vincent (MIT), which does the indexing and the search.

## Requirements

Claude Code, Node.js with npm, and `curl` (setup finds the latest CLI release with it). `rg` (ripgrep) is optional: only the raw transcript search below uses it, and `grep` does the same job more slowly. If Node.js or `curl` is missing, tell the user to install it before running setup.

`scripts/setup.sh` in this skill's directory installs the rest, and running it again updates the CLI:

- the episodic-memory CLI, in `~/.local/share/episodic-memory`
- the wrapper, linked to `~/.claude/bin/episodic-memory`. It runs the CLI with the Node it was installed with and adds the `read` command
- the `search-conversations` agent, linked into `~/.claude/agents/`
- a `SessionStart` hook that indexes new sessions, and permissions for the wrapper's `search` and `read` commands only, in `~/.claude/settings.json`

If the wrapper is missing or fails, run `bash <skill-dir>/scripts/setup.sh --check`. Tell the user what is missing and give them the command that installs it, `bash <skill-dir>/scripts/setup.sh`, with the real path. Setup downloads several hundred MB and edits their settings, so offer it and run it only after they agree. Without a terminal it stops after printing the settings diff: show them that diff, then rerun with `--yes` once they approve it.

## How to search

For anything beyond a quick lookup, delegate to the `search-conversations` agent (not `episodic-memory:search-conversations`, which needs MCP tools), to keep raw transcripts out of your context. Give it the topic and what you need: decisions, code, gotchas.

For a quick lookup, run it yourself:

```sh
~/.claude/bin/episodic-memory search "<query>" --limit 5 --exclude-sidechains
~/.claude/bin/episodic-memory search --text "<SHA, error code, file name, or a few words>"
~/.claude/bin/episodic-memory search "<query>" --after 2026-11-01 --project <project-dir-name> --git-branch <branch>
~/.claude/bin/episodic-memory read <archive.jsonl> <start> <end>   # a hit's line range, as markdown
```

Each hit prints the project, date, match % (not with `--text`), a snippet, and `Lines A-B in <file>`. Pass that file and range to `read`. Read the top 2–5 hits only, and widen the range a little if the context is cut.

`--text` is a keyword search, not a phrase search. It splits the query on whitespace and returns the exchanges where each word occurs, in any order, in either message (user or assistant); the words may be split between the two. If the user wants a literal phrase, read the hit and confirm that the phrase is there before you report it. These hits have no match %. The default mode appends keyword hits that the semantic search missed and prints them as `100% match`: that means "contains all the words", not "most relevant".

`--text` does not see tool calls or their output, where most error messages and command results are. If it finds nothing, search the raw transcripts for the literal string before saying there is no match:

```sh
rg -n -F -e "<exact string>" ~/.config/superpowers/conversation-archive ~/.claude/projects -g '*.jsonl' | cut -c1-300
```

Without `rg`, use `grep -rnF --include='*.jsonl' -e "<exact string>" <the same directories> | cut -c1-300`. The two directories hold copies of the same sessions, so expect duplicates.

## "Most recent sessions"

Search ranks by relevance, not date, and the current or still-open sessions are not indexed yet. For "what did we do last / today", list the raw transcripts by time instead:

```sh
ls -t ~/.claude/projects/*/*.jsonl | head
```

Skip files with only one line (title stubs), and the current session.

## Output

Synthesize; don't paste transcripts. Give each source as project, date, and `file:start-end` so the user can open it.

Example, for "why did we drop the retry queue in the billing service?":

```markdown
You dropped it because retries hid a duplicate-charge bug: a request that timed out had often succeeded, and the queue sent it again.

- **Decision:** call the payment API once with an idempotency key, and show a failure to the user.
- **Rejected:** keeping the queue and removing duplicates afterwards. Refunds would still have been manual.
- **Gotcha:** the key must be created before the first attempt, not per attempt.

Sources:
- billing-service, 2026-03-14: `~/.config/superpowers/conversation-archive/billing-service/1a2b3c4d.jsonl:210-264` (the decision)
- billing-service, 2026-03-12: `~/.config/superpowers/conversation-archive/billing-service/5e6f7a8b.jsonl:88-131` (the duplicate charge)
```
