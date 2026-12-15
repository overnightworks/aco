# The GitHub response store

Every aco command that reads GitHub's REST API through `gh api` keeps the answer of each plain read on this machine and asks again with the answer's ETag. GitHub answers 304 when nothing changed, a 304 costs no
primary rate limit, and the kept answer stands in for the body it did not send. The store has no command and no setting, and it changes no command's output or exit status, nor its `requests` count except by the re-read of RESPONSES-14.
`<cache>` is aco's cache directory, `$XDG_CACHE_HOME/aco` when that is absolute, else `~/.cache/aco`; the store is `<cache>/github`, and deleting it changes no result. The store is the one state aco keeps across
processes besides its claims and the call record (`docs/specs/github-calls.spec.md`). It holds the text of private issues, so it is as private as the user's home directory.
Limits: each read is still one round trip; a listing whose last page is full costs one more call on every walk for as long as that page is the last one; a change to a closed row already listed re-reads only its page; a closed item that enters or leaves the listing (touched again after last updating before the oldest open issue's creation, or reopened) re-reads its page and every later page once; a move of the floor (the oldest open issue closes) re-reads the whole listing once; GitHub's secondary limits are
unmeasured.

## Behavior table

Decided by the head.

| state \ trigger | a plain read ends 200 | a conditional read ends 304 | a conditional read is refused | any other call |
|---|---|---|---|---|
| no entry for the read | RESPONSES-01, RESPONSES-08, RESPONSES-09 | — | RESPONSES-12 | RESPONSES-06 |
| an entry is kept | RESPONSES-02, RESPONSES-03 | RESPONSES-02, RESPONSES-04, RESPONSES-16, RESPONSES-17, RESPONSES-11 | RESPONSES-12 | RESPONSES-06 |
| the entry is damaged | RESPONSES-05 | — | RESPONSES-12 | RESPONSES-06 |
| the store cannot be used | RESPONSES-07 | — | — | RESPONSES-06 |
| the answer has no status line | RESPONSES-13 | — | — | — |
| the day's first read | RESPONSES-10 | RESPONSES-10 | — | — |
| the last page of a listing | RESPONSES-14, RESPONSES-15 | RESPONSES-14 | RESPONSES-12 | — |

- RESPONSES-01: A read answered 200 with an ETag and exit status 0 is kept in `<cache>/github`, one file per path, query and `--jq` filter; no other answer is kept.
- RESPONSES-02: The next read of the same path, query and filter sends the kept ETag in `If-None-Match`; a 304 returns the kept answer with exit status 0, exactly as the 200 printed it (see E-RESPONSES-01).
  - The 304 is read from the status line, never from the exit status.
- RESPONSES-03: A 200 replaces the kept answer whole, with its own ETag.
- RESPONSES-04: A caller gets the output and exit status it would get without the store; on success, one that did not ask for `-i` gets the body alone.
- RESPONSES-16: Every round trip counts as a request and as one line of the call record; apart from the re-read of RESPONSES-14, a read makes as many as without the store.
- RESPONSES-17: A 304 is recorded as `not_modified`.
- RESPONSES-05: An entry that is damaged, made for another read or written in another format is read again without a condition and replaced; `warning: a kept GitHub answer is damaged and is read again` prints once.
- RESPONSES-06: Only `gh api` with one path and, each optional and in any order, `-i`, `--jq <filter>` and the header `Cache-Control: no-cache` (RESPONSES-14) is kept; no other call is.
  - Methods, fields, `--input`, every other `-H`, GraphQL and search are such calls.
- RESPONSES-07: A store that cannot be used leaves every command running as without it and prints `warning: GitHub answers not kept: <reason>` once; the process keeps nothing more (see E-RESPONSES-02).
- RESPONSES-08: An entry is written whole and renamed into place, so that a reader sees an old entry or a new one; two processes that read the same path leave one whole entry.
- RESPONSES-09: aco creates `<cache>/github` as `0700` and every entry as `0600`; an existing directory keeps its mode.
  - An entry holds the path, the filter, the ETag and the printed answer, and never a token.
- RESPONSES-10: A read renews its entry's modification time. At most once a day the first read removes entries unread for 7 days and temporary files older than an hour.
- RESPONSES-11: An entry that a concurrent prune removed before its renewal counts as cold: the answer stands and nothing is printed.
- RESPONSES-12: A conditional read that GitHub refuses, by a rate limit, a 404 or a 5xx, fails as the same read fails without the store; the kept entry stays.
- RESPONSES-13: An answer to a read that asked for `-i` and has no status line fails loud as `GitHub returned an answer without a header`.
- RESPONSES-14: A listing page that names no next page and holds exactly `per_page` rows is read once more with `Cache-Control: no-cache` and no condition; its 200 replaces the kept answer whole (see E-RESPONSES-03).
  - The next walk then follows the page's `Link` after a 304.
  - The walk takes the re-read as the page.
- RESPONSES-15: A listing page whose path names no `per_page` fails loud, and the filter of every listing yields exactly one value per row.
- RESPONSES-18: The closed listing asks for the oldest created first, so a closure re-reads once only the page holding the closed issue and the pages after it; each earlier page answers 304.
- RESPONSES-19: The twin search's closed listing asks from the start of its cutoff's UTC day and keeps only issues closed within its window (CUT-29), so its reads on one day share their answers.

## Never

- The store never answers without asking GitHub: every read makes its round trip, and a kept answer never stands in for a refused or an unreachable one.
- No setting turns the store on, off or tunes it.
- A kept answer never leaves the machine and never carries a token.

## Examples

### E-RESPONSES-01 -- an unchanged read

Setup: `aco board` read the repository's open issues a minute ago; nothing changed since

```console
$ aco board --json
```

The read of `repos/example/agent-coordination/issues?state=open&per_page=100` sends `If-None-Match` with the kept ETag, GitHub answers 304, and the output is the one the first read gave.
The call record gains a line with `"quota":"core"` and `"outcome":"not_modified"`.

### E-RESPONSES-02 -- a store that cannot be used

Setup: `<cache>` is a file, not a directory

```console
$ aco item show 7
2> warning: GitHub answers not kept: Not a directory
{the command's own output}
exit 0
```

The warning appears once however many reads the command makes, and its output and exit status are those it has with a usable store.

### E-RESPONSES-03 -- a full last page

Setup: a listing page of 100 rows with `per_page=100` and no next page was kept; a 101st row was added since, which leaves the first page's ETag as it was

```console
$ aco board --json
```

The first page's read answers 304 with the kept head, which names no next page. As the page holds exactly 100 rows, it is read once more without a condition; GitHub's fresh head names the next page, and the walk
returns all 101 rows. The re-read's answer replaces the kept first page, so the next walk reads that page conditionally, gets 304 with the head that names the next page, and reads the second page.
