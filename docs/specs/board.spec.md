# `aco board`

`aco board` projects the open work board read-only, `--json` the one
output mode (the operator-facing page is in `aco serve`,
`docs/specs/serve.spec.md`); a bare `aco board` naming no `--json` refuses
instead (BOARD-44); `--url` prints the board's address (BOARD-62 to BOARD-66). This file owns `--json`'s own
shape -- its keys -- and the one forge-resolution precondition `aco
next`/`aco rulings` share with it before either ever reads an issue (`##
The shared forge precondition`, cited rather than restated by
`docs/specs/next.spec.md`/`docs/specs/rulings.spec.md`). It never restates a fact
another file already owns: `docs/specs/landing-grammar.spec.md` owns the
Landungen pairing rule (LAND-41..54); the absent- and untracked-pin
refusals are `docs/specs/storage-pin.spec.md`'s (PIN-01/PIN-32);
`docs/specs/output.spec.md` owns the `--json` envelope itself (OUT-nn: key
order, `ok`, `message`) that wraps BOARD-11's own top-level keys. `board`'s
ranking is graded in `docs/specs/next.spec.md`'s Order section; its scoring and
per-item field semantics (`score`, ...) are not graded here; the per-item
fields `age_days`, `claim_age`, `freed_days` and `priority_bucket` and the
top-level `stale` key are public output;
each item's own
`actionable`/`actionable_reason` fields are the one pair this file grades,
since `next`'s own SKIPPED list (`docs/specs/next.spec.md`) reuses that exact
reason text.

## Behavior table

| state \ trigger | `aco board` (no `--json`) | `--json` |
|---|---|---|
| any state, before any other read | BOARD-44, BOARD-65 | — |
| `--url`, with `board_port` and the token file present | BOARD-62, BOARD-64 | — |
| `--url`, with `board_port` unset | BOARD-63 | — |
| `--url`, with no token file or one that cannot be read | BOARD-66 | — |
| unsupported canonical-remote host | — | BOARD-02, BOARD-43 |
| canonical remote with no URL configured | — | BOARD-53, BOARD-43 |
| `.aco/board.toml` absent | — | PIN-32 (cited) |
| `.aco/board.toml` present but untracked or ignored | — | PIN-01 (cited) |
| `--repo` under `storage = "state-ref"` | — | BOARD-42, BOARD-43 |
| the Landungen view's own rows | — | BOARD-12 |
| an item with no recognized `kind` | — | BOARD-08 |
| a state-ref item the store cannot read | — | BOARD-54 |
| an uncut `[[slice]]` row | — | BOARD-14 |
| a completed run | — | BOARD-11, BOARD-13 |
| `--json`'s success/refusal envelope | — | BOARD-11, BOARD-43 (OUT-nn cited) |
| an item with a `size` | — | BOARD-26 |
| an item carries the idea label | — | BOARD-57 |
| a container whose child-count summary disagrees with its sub-issue list | — | BOARD-58 |
| a container with a sub-issue in another repository | — | BOARD-59, BOARD-60 |
| a container whose only open child is in another repository | — | BOARD-61 |
| an open item whose `[attempt]` ended or runs | — | BOARD-67, BOARD-68 |
| an item with its own `[caller]`, under a container with one, or a non-member's | — | BOARD-69, BOARD-70, BOARD-71, BOARD-72, BOARD-73 |
| an item's level, its source and its bucket | — | BOARD-74, BOARD-75, BOARD-76 |
| items whose listing counts a blocker or a child | — | BOARD-77, BOARD-78 |

## No `--json`

- BOARD-15 (retired).
- BOARD-16 (retired).
- BOARD-17 (retired).
- BOARD-18 (retired).
- BOARD-19 (retired).
- BOARD-20 (retired).
- BOARD-21 (retired).
- BOARD-22 (retired).
- BOARD-23 (retired).
- BOARD-28 (retired).
- BOARD-32 (retired).
- BOARD-33 (retired).
- BOARD-34 (retired).
- BOARD-35 (retired).
- BOARD-36 (retired).
- BOARD-37 (retired).
- BOARD-38 (retired).
- BOARD-39 (retired).
- BOARD-40 (retired).
- BOARD-41 (retired).
- BOARD-45 (retired).
- BOARD-46 (retired).
- BOARD-47 (retired).
- BOARD-48 (retired).
- BOARD-49 (retired).
- BOARD-50 (retired).
- BOARD-51 (retired).
- BOARD-52 (retired).

- BOARD-55 (retired).
- BOARD-27 (retired).
- BOARD-31 (retired).
- BOARD-56 (retired).

- BOARD-44: `aco board` naming neither `--json` nor `--url` refuses `aco board requires --json or --url`, exit `2`, before any forge, pin, or repository read (see E-BOARD-16).

- BOARD-62: `aco board --url` prints the board's address, `http://127.0.0.1:<board_port>/#t=<board token>`, and a newline, nothing else, exit `0` (E-BOARD-30).
- BOARD-64: With an item it prints that step's link, `&s=<owner>/<repo>/<item>`, with `--line K` that card's, `&c=<owner>/<repo>/<item>/<K>`; `<owner>/<repo>` is `--repo` or the checkout's (ABRD-187).
- BOARD-65: `--json` with `--url`, an item or `--line` without `--url`, and `--line` without an item refuse, exit `2`, before any read.
- BOARD-63: `--url` refuses `board_port is not set in <config path>`, exit `2`, creating no file (E-BOARD-31).
- BOARD-66: `--url` refuses, exit `2`, creating no file: `<path> does not exist; start aco serve once to create the board token`, or `board token <path> is unreadable: <reason>`.

## The shared forge precondition

`aco next` and `aco rulings` reach this exact check the same way `board`
does, before either reads a single issue -- cited there, not restated.

- BOARD-02: A canonical remote whose host is not GitHub refuses `ERROR: no forge adapter for host <host>`, exit `2`, before any GitHub read is made (see E-BOARD-01).
- BOARD-53: A canonical `<remote>` with no URL configured refuses `cannot determine the trunk: canonical remote '<remote>' is not configured`, exit `2` (see E-BOARD-20).
- BOARD-01: `board` reaches the same absent- or untracked-`.aco/board.toml` refusal `docs/specs/storage-pin.spec.md` owns (PIN-01/PIN-32), exit `2`, before the host check above ever runs.
- BOARD-42: Under `storage = "state-ref"`, `board`/`next`/`rulings` resolve the state-ref forge like `item show`/`edit`/`close`; `--repo` there refuses the same as those (PIN-04, PIN-05).

- BOARD-03 (retired).
- BOARD-04 (retired).
- BOARD-05 (retired).
- BOARD-06 (retired).
- BOARD-07 (retired).
- BOARD-09 (retired).
- BOARD-10 (retired).
- BOARD-24 (retired).
- BOARD-25 (retired).
- BOARD-29 (retired).
- BOARD-30 (retired).

## `--json`

- BOARD-11: `board --json` wraps OUT-nn (`reason: "projected"`) around `items`, `ready_now`, `stale`, `recovery`, `landings`, `uncut`, `requests` only, never `repository` (E-BOARD-04).
- BOARD-43: `--json` on a dispatched refusal (BOARD-02, BOARD-42, BOARD-53) prints that envelope with the sentence as `message` and `reason` below, exit `2` (see E-BOARD-15).
- BOARD-08: An item the forge reports no `kind` for, or a non-`container` `kind`, carries `"container": null` even with child counts of its own: never guessed at (see E-BOARD-03).
- BOARD-54: A state-ref item PIN-14/PIN-15 refuses is listed, open, with BODY-50's reason and its read defect, e.g. `body malformed: record: no [record] table`; every other item reads as before (NEXT-36).

`reason`, by which refusal fired:

| refusal | `reason` |
|---|---|
| PIN-04 (`--repo` under `storage = state-ref`) | `invalid_usage` |
| BOARD-02 (no forge adapter for host), BOARD-53 (canonical remote with no URL configured), PIN-05 (no resolvable default branch) | `unavailable` |
- BOARD-12: Each `landings` row carries `{"item", "committed_at", "sha", "pull_request"}`, exactly one of `sha`/`pull_request` non-`null` (LAND-54).
- BOARD-13: Each item's `open_blockers` is split into a same-repository `int` list plus a sibling `foreign_blockers` list of `"<repository>#<n>"` strings, never one mixed list.
- BOARD-14: An `uncut` row's own `scope` key is present, canonical and non-empty only when that row carries a `scope` of its own; a scopeless row's object carries no `scope` key at all, never `"scope": null`.
- BOARD-26: Each item object carries `size` (`"S"`/`"M"`/`"L"`/`null`) alongside its other fields.

  ```
  {"size": "M"}
  {"size": null}
  ```
- BOARD-57: An item labelled `idea_label` carries `"idea": true` in `--json`, `"actionable": false` and `"actionable_reason": "idea"`, whatever its body, `body malformed` included (NEXT-43).
- BOARD-58: A container whose summary counts a child takes its `container` closed and total counts and open children from its sub-issue list; a summary that disagrees refuses nothing, exit `0`.
- BOARD-59: A container's sub-issue in another repository counts in its `container` `closed` and `total`; an open one is only in a sibling `foreign_children` list of `"<repository>#<n>"`, never `open_children`.
- BOARD-60: A sub-issue in another repository is never listed, ranked, claimed or `next`'s pick; while one is open its container is never offered for closing.
- BOARD-61: A container whose only open children are in other repositories carries `"actionable": false` and `"actionable_reason": "container; waiting on <owner>/<repo>#<n>, ..."` (NEXT-60).
- BOARD-67: An item NEXT-75 lists carries `"actionable": false` and `"actionable_reason": "attempt ended; close it"`; `--json` adds no key for the attempt.
- BOARD-68: An item whose `SKIPPED` reads BODY-159's phrase (NEXT-76, NEXT-77) carries `"actionable": false` and that phrase as its `"actionable_reason"`.
- BOARD-69: Each item object carries `caller`, the kind of caller it serves (BODY-165) or `null` when unknown, and `caller_item`, the `number` whose block holds that kind, `null` with it (see E-BOARD-32).
- BOARD-70: An item's own `[caller]` gives its kind; an item without one takes its nearest open container's on the same board, up the container chain, until a kind is found (see E-BOARD-32).
- BOARD-71: A `[caller]` in an item a non-member wrote (ABRD-06) gives no kind: the item takes its container chain's like one without a table, and no child takes that table's kind.
- BOARD-72: An item whose body does not read (BODY-50, BOARD-54) carries `caller` and `caller_item` `null`, and a child's walk ends at it; so does a chain that comes back to an item it passed.
- BOARD-73: `caller` moves no item's `actionable` or `actionable_reason`; it moves the order only through the level (`docs/specs/next.spec.md`, NEXT-78).
- BOARD-74: Each item object carries `priority_level`, `critical`, `first` or `normal` (NEXT-78, NEXT-83), before `priority_category`.
- BOARD-75: Each item object carries `priority_source` after `priority_level`: `head` when the label `priority:first` gave a `first` level, `caller` when the caller `operator` did, else `null`.
- BOARD-76: `priority_bucket` is the item's critical label or `bug` when its own label or kind is critical, else `blocker`, `last-child` or `unlabelled`.
- BOARD-77: A board reads the blockers and children of items whose listing counts one over GraphQL, one read per repository per 100 items.
- BOARD-78: A GraphQL rate limit makes the board read each of those items' blockers and children over REST instead; any other refusal, a secondary rate limit included, refuses the board.

## Never

- `board`'s `--json` never carries a `read_state` key on any item, and never a bare `null` in place of an absent `foreign_blockers`/`uncut` `scope` entry.
- `aco board` never regains an `--html`/`--serve` output mode of its own: `aco serve` (`docs/specs/serve.spec.md`) is the one decision board going forward.

## Examples

`Setup: bare-remote` is a fresh work repository whose `origin` is a local
bare repository with `main` at one commit, a git identity, `origin/HEAD`, a
tracked `.aco/board.toml`, and `ACO_AGENT` set to `Ada`. A session
that reads GitHub issues also names a fixed, deterministic fake `gh` as a
setup precondition (the shape `docs/specs/landing-grammar.spec.md` already
uses).

### E-BOARD-01 — an unsupported canonical remote refuses before any read

Setup: bare-remote, `origin` repointed at `file:///srv/git/agent-coordination.git`

```console
$ aco board --json
2> ERROR: no forge adapter for host file
{"ok": false, "reason": "unavailable", "message": "no forge adapter for host file"}
exit 2
```

### E-BOARD-20 — a canonical remote with no URL configured

Setup: bare-remote added as `origin` only, `.aco/board.toml` tracked naming `canonical_remote = "hub"`; the same holds when `hub` has only a URL-less line such as a local `remote.hub.fetch`, and `refs/remotes/hub/*` left behind

```console
$ aco board --json
2> ERROR: cannot determine the trunk: canonical remote 'hub' is not configured
{"ok": false, "reason": "unavailable", "message": "cannot determine the trunk: canonical remote 'hub' is not configured"}
exit 2
```

### E-BOARD-03 — a kindless container's own `--json` item carries `"container": null`

Setup: bare-remote, fake `gh`, issue `#20` open with `children_closed`/
`children_total` set on the forge but no recognized `kind`

```console
$ aco board --json
{"ok": true, "reason": "projected", "items": [{"number": 20, "kind": null, "container": null, ...}], ...}
exit 0
```

### E-BOARD-04 — `--json`'s top-level keys, no `repository`

Setup: bare-remote, fake `gh`, one open issue `#10`

```console
$ aco board --json
{"ok": true, "reason": "projected", "items": [...], "ready_now": [...], "stale": [], "recovery": [], "landings": [], "uncut": [], "requests": 3}
exit 0
```

### E-BOARD-15 — `--json` refusal envelope, `--repo` under `storage = state-ref`

Setup: bare-remote, `storage = "state-ref"` tracked

```console
$ aco --repo acme/items board --json
2> ERROR: --repo is meaningless under storage = state-ref
{"ok": false, "reason": "invalid_usage", "message": "--repo is meaningless under storage = state-ref"}
exit 2
```

### E-BOARD-16 — `aco board` naming no `--json` refuses before any read

Setup: none -- a directory outside any git repository

```console
$ aco board
2> ERROR: aco board requires --json or --url
exit 2
```

### E-BOARD-30 -- `--url` prints the link

Setup: `board_port = 8765` in the config file, a board token file, a checkout of `owner/repo`

```console
$ aco board --url
http://127.0.0.1:8765/#t=<board token>
exit 0
$ aco board --url 12
http://127.0.0.1:8765/#t=<board token>&s=owner/repo/12
exit 0
$ aco board --url 12 --line 3
http://127.0.0.1:8765/#t=<board token>&c=owner/repo/12/3
exit 0
```

### E-BOARD-31 -- `--url` without a configured board

Setup: the config file sets no `board_port`

```console
$ aco board --url
2> ERROR: board_port is not set in <config path>
exit 2
```

### E-BOARD-32 -- an item's caller, its own or its container's

Setup: bare-remote, fake `gh`; every item a member's but `#33`; container `#30` types `operator`; its open children `#31` without a table and `#32` typed `agent`; `#33`, a non-member's, types `operator`

```console
$ aco board --json
{"ok": true, "reason": "projected", "items": [{"number": 30, "caller": "operator", "caller_item": 30, ...}, {"number": 31, "caller": "operator", "caller_item": 30, ...}, {"number": 32, "caller": "agent", "caller_item": 32, ...}, {"number": 33, "caller": null, "caller_item": null, ...}], ...}
exit 0
```
