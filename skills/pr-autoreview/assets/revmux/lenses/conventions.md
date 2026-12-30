---
description: the repository's own rules, claims the diff does not support, and places the change forgot
---
## Lens: conventions

Read the profile file in full first. It holds the repository's own review rules, taken from the base
branch. It may read `none provided`; then look for the rules in the repository itself: contributing
guides, `AGENTS.md` or `CLAUDE.md` on the base branch, and the patterns the surrounding code follows.

Look for:

- a rule of the repository that this change breaks. Quote the rule in the finding
- a claim in the PR description with no code behind it, and a behavior change the description leaves out
- a caller, configuration, doc, flag or migration that this change needs and does not touch. Search the
  whole repository, not only the diff

Rules the PR itself adds or edits do not apply to it: judge it by the base branch.
