---
name: tickets
description: Add, update, move, list or close tickets and subtasks on the user's Obsidian kanban board, and draft Jira tickets. Use whenever the user asks to put something on the board, make a ticket or subtask, change a ticket's status, or see what is in progress (доска, канбан, тикет, сабтаск, "закинь на доску", agent ticket, PROJ-1234), even if they do not name Obsidian. Not for splitting work into tasks during planning.
---

# Tickets

## Requirements

- Use `TICKETS_VAULT` or pass `--vault` with the user's Obsidian vault path. Ask for the path if it is unknown. The vault needs a `Claude/board/` directory.
- Check `python3 --version` before creating a card. If Python is unavailable, tell the user it is required to run the card script.
- For Jira-backed cards, check `jira --version` and use jira-cli configured for the user's site. Set `JIRA_URL` to that site's base URL for card links. If the URL is unknown, ask for it without suggesting a hostname. Report any missing CLI or Jira access before creating the card. Local cards need only the vault and Python.

## Where a ticket goes

- "Kanban board", "доска", "agent ticket": a card in Obsidian. Never Jira or Notion.
- "Jira ticket": a work ticket in Jira. Use the project the user specifies or ask if it is unclear.
- Only "ticket", and the target is unclear: ask.

Paths are relative to the configured vault. If the vault is not reachable from this session, say so and stop.

## Layout

- Card: `Claude/board/<TICKET>.md`
- Files: `Claude/tickets/<TICKET>/`, only when there is something to save: `docs/`, `research/`, `reports/`. Number the notes: `01-<slug>.md`.

`<TICKET>` is:

- The actual Jira issue key, such as `PROJ-1234`, if it has a Jira issue. Never invent a number.
- `my-<slug>` if it does not. The slug is short, English, lowercase, with hyphens.

A subtask is a ticket with its own Jira number and a parent. It has the same layout. If the user asks for a subtask without a Jira number, ask for the number or offer to draft a Jira issue.

`Claude/tickets/<TICKET>/tasks/` holds the agents' work breakdown. Leave these files to the user's planning workflow.

## Add a card

1. Look for a card with the same goal in `Claude/board/`. If there is one, show it and ask whether to update it.
2. Run `scripts/new_ticket.py` from the skill directory. The script keeps the format the same on every card, so use it for card creation.

   ```sh
   python3 scripts/new_ticket.py my-local-models \
     --title "Local models on the Mac" \
     --goal "Pick a runtime and a model. Done when speed is measured on this Mac." \
     --next "Measure baseline speed" --vault /tmp/example-vault

   JIRA_URL=https://jira.example.com python3 scripts/new_ticket.py \
     PROJ-1234 --parent PROJ-1233 --vault /tmp/example-vault
   ```

   `--goal` and `--next` are optional. Fill them only from what the user said or what you found in a source. The user reads the board to decide what to do, so an invented step or goal misleads them. If you do not know, leave it out and say so.

   | Option | When |
   |---|---|
   | `--parent PROJ-1233` | the card is a subtask |
   | `--title "..."` | always for `my-*`. For Jira cards, pass a title only if the user gave one. The default is the Jira summary. |
   | `--status backlog` | the user says it is for later; the default is `todo` |
   | `--description "..."` | the title is not enough for the board |
   | `--label Work` | a `my-*` card about work; the board shows `my-*` as Personal |
   | `--with-files` | you will save files for the ticket now |
   | `--vault PATH` | the vault is mounted somewhere else in this session |

   The script fills in `date`, `jira`, `jira-url`, `type` and `files`. It refuses a taken name, a wrong name and a missing parent.

   For Jira issue keys, the script checks Jira with jira-cli before creating the card.

   - "does not exist in Jira yet": tell the user, and offer to draft the Jira ticket. Do not create the card by hand or under a `my-*` name.
   - "is a subtask in Jira": run it again with the parent it names. If the parent has no card, offer to create that first.
   - "cannot check Jira": the check failed, so the issue may exist. Report the reason. Do not say that the ticket is missing.
3. If the user mentions earlier research, find it and link it in the card.
4. Report the name, status and next step, and pass on the script's `note:` lines, such as a Jira status that differs from the card.

Write the text in the user's language.

If this session can reach the vault only through another machine's shell, copy the script to a temporary folder there and run it with `--vault`.

## Statuses

`backlog`, `todo`, `in-progress`, `in-review`, `done`, `wontfix`.

- `in-review`: a PR is open or the user has to check the result.
- A blocked card keeps its status. Write what it waits for in `next`.
- Before `done`, check for open subtasks and open files in `tasks/`. If there are any, ask what to do.
- If the board and Jira disagree, report it. Do not change either one to match.

## Update a card

Edit only what is needed and set `date`. Never delete a card: use `wontfix` and give the reason.

If you create the files folder later, add `files: "[[Claude/tickets/<TICKET>/index|Файлы]]"` to the card. Use the user's ticket indexer if configured. Otherwise, write `index.md` in the format of the other folders.

To list open work, use the configured ticket indexer or read `status` in the cards.

## Jira tickets

1. Draft the title, description and acceptance criteria. Confirm the project if it is unclear. For a subtask, name the parent issue.
2. Show the draft and wait for a clear yes.
3. Create it with the Jira tool in this session. If there is none, give the user the text.
4. Offer to add a card to the board.

Do not edit or transition Jira issues unless the user asks.
