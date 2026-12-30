# Example output

Both files are written in the user's language. These examples are in English, for the fictional `acme/billing-service`.

## `pr-reviews/billing-service/pr-123/report.md`

From a script result with verdict `REQUEST_CHANGES`, one serious reason, one disputed thread and a created pending review:

```markdown
# PR 123: Retry failed invoice exports

**REQUEST_CHANGES**

- major, `src/export/retry.py:48`: a retry after a timeout sends the invoice twice.

2 of 2 agents answered, profile `standard`, 14 files, 512 lines, head `9ab3c1d`.

## Disputed threads

- [`src/export/client.py:20`](https://github.com/acme/billing-service/pull/123#discussion_r1): the client has no timeout. Resolved by octocat, nobody answered.

## Pending review

Created: 3 comments in the code, 1 in the review body. [Open](https://github.com/acme/billing-service/pull/123/files)

## Links

- [PR](https://github.com/acme/billing-service/pull/123)
- [Explanation of the PR](2026-12-30-explain.html)
- [Comments on disk](review.json)
- Full revmux output: `~/.local/state/pr-autoreview/acme/billing-service/pr-123/findings.json`
```

A `NO_VERDICT` with missing agents, codex without a sandbox, and a draft that already existed:

```markdown
# PR 126: Cache exchange rates

**NO_VERDICT**

- Agents did not answer: adversarial.

Codex ran without a sandbox, with your permissions.

1 of 2 agents answered, profile `standard`, 6 files, 140 lines, head `4c2e019`.

## Pending review

Not created: you already have a pending review on this PR, and it was left untouched. The new comments are in `review.json`; submit or delete the old draft to get new ones.

## Links

- [PR](https://github.com/acme/billing-service/pull/126)
- [Explanation of the PR](2026-12-30-explain.html)
- [Comments on disk](review.json)
- Full revmux output: `~/.local/state/pr-autoreview/acme/billing-service/pr-126/findings.json`
```

## `pr-reviews/billing-service/overview.md`

```markdown
# Review: billing-service

2026-12-30 06:40. Reviewed 2, unchanged 1, failed 1, skipped 1.

## Reviewed

| PR | Verdict | Main reason | Comments | Open |
|---|---|---|---|---|
| [123](https://github.com/acme/billing-service/pull/123) Retry failed invoice exports | REQUEST_CHANGES | A retry sends the invoice twice | 4 | [report](pr-123/report.md), [HTML](pr-123/2026-12-30-explain.html) |
| [125](https://github.com/acme/billing-service/pull/125) Rename invoice fields | APPROVE | Nothing to report | 0 | [report](pr-125/report.md), [HTML](pr-125/2026-12-30-explain.html) |

## Unchanged

| PR | Previous verdict | Reviewed | Open |
|---|---|---|---|
| [120](https://github.com/acme/billing-service/pull/120) Add currency table | APPROVE_WITH_COMMENTS | 2026-12-29 | [report](pr-120/report.md) |

## Failed

- [121](https://github.com/acme/billing-service/pull/121) Split export job: the head changed during the fetch. It will be retried on the next run.

## Skipped

- [118](https://github.com/acme/billing-service/pull/118) Bump runtime: CI, build=failure.
```
