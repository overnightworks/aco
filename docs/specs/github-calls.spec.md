# The GitHub call record

Every aco command that reaches GitHub through `gh` leaves one line per `gh` call in a file of
aco's state directory, so that the share of GitHub's rate limits that aco spends can be counted
across processes after the fact. It has no command of its own and changes no command's output.
`<state>` is aco's state directory, `$XDG_STATE_HOME/aco` when that is absolute, else
`~/.local/state/aco`.

## Behavior table

Decided by the head.

| state \ trigger | a `gh` call ends | a line cannot be written |
|---|---|---|
| `gh` started | CALLS-01, CALLS-02, CALLS-03, CALLS-04, CALLS-05, CALLS-10, CALLS-11, CALLS-12, CALLS-13, CALLS-14, CALLS-15, CALLS-16 | CALLS-07 |
| `gh` could not be started | CALLS-01 | — |
| the record is past its size | CALLS-07 | CALLS-07 |
| any command | CALLS-08 | CALLS-08 |

- CALLS-01: Every aco command appends one line to `<state>/github-calls.jsonl` for each `gh` call it starts, when that call ends, and never a second line for the same call (see E-CALLS-01).
  - A `gh` that could not be started adds none.
- CALLS-02: A line is one JSON object with exactly the keys `at`, `command`, `repository`, `quota`, `outcome`, `pid`, `started`, `method`, `url_template`, `uncached`, in that order (see E-CALLS-01).
  - A line ending at `started` names no call shape.
- CALLS-03: `repository` is the `OWNER/REPO` the calling component works on, `null` for a search across owners and for a repository discovery.
- CALLS-04: `outcome` is `not_modified` when GitHub answered 304, whatever `gh` exits; else `answered` when `gh` exited 0; else `rate_limited` when its output ends in a rate-limit refusal; else `failed`.
  - A call that gave no answer within its bounds is `failed`.
  - A repository discovery is judged on its exit status alone: `answered` or `failed`.
- CALLS-05: `quota` is `graphql` for a GraphQL query or a repository discovery, `search` for a search page, and `core` for every other call.
- CALLS-06: A line never holds a token, a header value, a response body, or any part of the call's arguments, path or query but its method, the CALLS-16 path words, the CALLS-13 parameter names and `uncached`.
- CALLS-07: A record past 32 MiB moves to `<state>/github-calls.1.jsonl`, replacing the one there, so that at most these two files exist.
- CALLS-08: A line that cannot be written leaves the command unchanged and prints `warning: GitHub calls not recorded: <reason>` on stderr once; that process records no further line (see E-CALLS-02).
- CALLS-09: No command's standard output, and no count it prints (`requests` in `aco board --json`), changes because of the record.
- CALLS-10: `method` is the HTTP method `gh api` sends: `--method`, else `POST` with `--input` or a field (`-f`, `-F`, `--field`, `--raw-field`), else `GET`; `null` for a call that is not `gh api`.
- CALLS-11: `url_template` is the path `gh api` requests, the first argument after `api` that is no option or its value, each run of non-path-word (CALLS-16) segments one `{}`; `null` if not `gh api`.
- CALLS-12: `uncached` is `true` for a call that carries `Cache-Control: no-cache`, the page walk's second read of a full last page (RESPONSES-14), else `false` (see E-CALLS-03).
- CALLS-13: `url_template` keeps each query parameter's name once as `<name>={}`, sorted, if it is a parameter word; all other names together read one `{}={}`.
  - The parameter words: `direction`, `head_sha`, `labels`, `page`, `per_page`, `ref`, `since`, `sort`, `state`.
- CALLS-14: The record file is created readable by its owner alone, `0600`, and a state directory it has to create `0700`.
- CALLS-15: `at` and `started` are UTC, `YYYY-MM-DDTHH:MM:SSZ`: the call's end, the recording's start; `command` is the aco command's name, `pid` the process id.
- CALLS-16: A line keeps only these words of a path or template.
  - The path words: `actions`, `blocked_by`, `branches`, `check-runs`, `comments`, `commits`, `contents`, `dependencies`, `events`, `files`, `git`, `graphql`, `heads`, `issues`, `labels`, `merge`, `parent`, `pulls`, `refs`, `repos`, `repositories`, `rules`, `runs`, `search`, `status`, `sub_issues`.

## Never

- The record never adds a GitHub request, and no command reads it.
- A write failure never fails or delays the command that made the call.

## Examples

### E-CALLS-01 -- one call, one line

Setup: `aco item show 7` makes one `gh` call, a REST read GitHub answered

```console
$ aco item show 7
```

`<state>/github-calls.jsonl` gains one line:

```json
{"at":"2026-11-22T20:01:09Z","command":"item","repository":"example/agent-coordination","quota":"core","outcome":"answered","pid":4242,"started":"2026-11-22T20:01:08Z","method":"GET","url_template":"repos/{}/issues/{}","uncached":false}
```

### E-CALLS-02 -- a record that cannot be written

Setup: `<state>` is a file, not a directory

```console
$ aco item show 7
2> warning: GitHub calls not recorded: Not a directory
{the command's own output}
exit 0
```

The warning appears once however many calls the command makes, and the command's output and exit status are those it has with a writable state directory.

### E-CALLS-03 -- a page walk's second read

Setup: `aco board` reads the open listing; its one page holds exactly `per_page` rows and names no next page, and GitHub answers the first read 304

```console
$ aco board --json
```

The record gains two lines with `url_template` `repos/{}/issues?per_page={}&state={}`: the first is `not_modified` with `"uncached":false`, the second `answered` with `"uncached":true`.

The closed listing `repos/example/agent-coordination/issues?state=closed&sort=created&direction=asc&since=2026-12-02T09:00:00Z&per_page=100` reads as `repos/{}/issues?direction={}&per_page={}&since={}&sort={}&state={}`.
