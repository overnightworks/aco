# Storage pin

`storage = "github" | "state-ref"` in `.aco/board.toml` (default
`github`): which adapter owns this repository's board and item data. This
file owns the pin's own values and precondition, which commands the pin
gates by name, the two item id forms it chooses between, and the
state-ref item file's own defects one layer above the `aco` block
grammar. `docs/specs/body-block.spec.md` owns the block's own schema, including
`[record]`'s field-by-field validity (BODY-15..BODY-20) once the pin has
already gated it open; this file never restates those sentences. `<path>`
is `.aco/board.toml`, the pin's own file. Every refusal below
reaches `ERROR: <sentence>` on stderr, exit `2`, unless noted otherwise.

## Behavior table

| pin state \ trigger | any store command | `item new` | `item edit` / `item close` | `release --merged` | an id argument |
|---|---|---|---|---|---|
| `.aco/board.toml` absent, `origin` unconfigured | CHECK-15 (cited) | CHECK-15 (cited) | CHECK-15 (cited) | CHECK-15 (cited) | — |
| `.aco/board.toml` absent | PIN-32 | PIN-32 | PIN-32 | PIN-32 | — |
| `.aco/board.toml` present but untracked or ignored | PIN-01 | PIN-01 | PIN-01 | PIN-01 | — |
| `storage` unset (default `github`) | PIN-02 | ITEM-26..ITEM-35 | ITEM-71..ITEM-76, PIN-11 | — | PIN-08 |
| `storage` names an unrecognized value | PIN-03 | PIN-03 | PIN-03 | PIN-03 | — |
| a key the configuration does not define | PIN-33 | PIN-33 | PIN-33 | PIN-33 | — |
| `lane_shared` is no list of unique paths inside the repository | PIN-38, PIN-39 | PIN-38, PIN-39 | PIN-38, PIN-39 | PIN-38, PIN-39 | — |
| dependency paths configured or invalid | PIN-44..48 | PIN-44..48 | PIN-44..48 | PIN-44..48 | — |
| production paths configured or invalid | PIN-54..56 | PIN-54..56 | PIN-54..56 | PIN-54..56 | — |
| surface paths configured or invalid | PIN-63..65 | PIN-63..65 | PIN-63..65 | PIN-63..65 | — |
| test paths configured or invalid | PIN-67..70 | PIN-67..70 | PIN-67..70 | PIN-67..70 | — |
| a recurring audit entry absent or invalid | PIN-58..62 | PIN-58..62 | PIN-58..62 | PIN-58..62 | — |
| `idea_label` absent or invalid | PIN-49 | PIN-49 | PIN-49 | PIN-49 | — |
| `canonical_remote` absent or invalid | PIN-50, PIN-51 | PIN-50, PIN-51 | PIN-50, PIN-51 | PIN-50, PIN-51 | — |
| `storage = "github"`, the canonical remote still names a repository GitHub has renamed | PIN-52 | PIN-52 | PIN-52 | PIN-52 | — |
| `storage = "github"`, a forge target other than the canonical remote's | PIN-53 | PIN-53 | PIN-53 | PIN-53 | — |
| only the trunk's committed copy refuses | PIN-42 | PIN-42 | PIN-42 | PIN-42 | — |
| `storage = "state-ref"` | PIN-04\*, PIN-05\*, PIN-30 | PIN-18..21 | PIN-22..28 | —\*\* | PIN-08, PIN-31 |
| a state-ref item file itself is malformed | PIN-14..17, PIN-34, PIN-29 | ITEM-37 | ITEM-39, PIN-29 | BOARD-54 | — |
| an `items/` entry whose file name names no item | PIN-36 (a whole-store command), PIN-35 (a one-item command) | PIN-36 | PIN-35 | PIN-36 | — |
| a fresh item id, minted | PIN-06, PIN-07 | PIN-06, PIN-07 | — | — | — |

\* PIN-04/PIN-05 gate only a command that resolves this repository's item
forge, a narrower set than "any store command" -- see `## Never` for the
exact commands that never do.

\*\* `release --merged` under `storage = "state-ref"` is not a pin
precondition: `<sha|empty>` verifies and closes the named
issue itself, and only an issue-less lane still refuses -- that grammar,
including the surviving refusal, is `docs/specs/landing-grammar.spec.md`'s own
(LAND-47, LAND-52, LAND-56, LAND-59), not restated here.

## The pin and its precondition

Decided by the head.

- PIN-32: Without `<path>`, a store command refuses removal while this branch's merge base with `<trunk>` and `<trunk>` itself track `<path>`, merge while `<trunk>` alone does, else adoption (sentences below).

It writes nothing (see E-PIN-32, E-PIN-33, E-PIN-36, E-PIN-37). The merge
base decides, so a branch that removed `<path>` itself is still told to
restore it after a newer `<trunk>` is fetched, where a merge would keep the
removal. The removal sentence
is `<path> was removed on this branch; restore it with git checkout <trunk>
-- :/<path>`; its root-relative pathspec restores the file from any directory
of the checkout. The merge sentence is `<path> does not exist in this checkout, but <trunk>
tracks it; merge <trunk> into this branch`. The adoption sentence is `<path>
does not exist in this checkout; merge a pull request adding only <path> into
the default branch first, without aco (fetch first if the default branch may
already carry it)`. An `origin` with no URL configured
refuses CHECK-15's sentence instead, never any of these (see E-PIN-34).

With no `<path>`, no configuration names another canonical remote, so
`<trunk>` is `origin`'s trunk as the last fetch left it, read without a
fetch of its own -- `origin/main`, or the local `main` while `origin` has no
remote-tracking branch at all. A `<trunk>` that does not resolve -- `origin`
tracking only a branch such as `trunk` with no `origin/HEAD`, or no commit
at all -- tracks nothing, so the adoption sentence answers, never the trunk's own refusal.
So does a `<trunk>` fetched before the adoption landed; the sentence's
parenthesis names that fetch, since no fetch runs here (see E-PIN-35).

- PIN-01: Any store command with a present but untracked or ignored `<path>` refuses `<path> is not tracked in this checkout, so its storage pin cannot be trusted: git add -f <path>` (E-PIN-01).
- PIN-02: A tracked `.aco/board.toml` naming no `storage` key pins `storage = "github"`, the default every existing repository already reads.
- PIN-03: A tracked `.aco/board.toml` naming a `storage` value outside `github`/`state-ref` refuses `board configuration <path> storage must be 'github' or 'state-ref'` (see E-PIN-02).
- PIN-33: A tracked `.aco/board.toml` naming a key it does not define refuses `board configuration <path> has unknown top-level key <keys>`, each display control escaped (NEXT-37) (see E-PIN-11).

## `lane_shared`, the paths a lane's changes never count as outside its claim or as meeting another

Decided by the head.

`lane_shared` names repository files that follow every code change
mechanically -- a dead-code whitelist -- and directories such as the tests, so
no lane can know in advance whether it needs one. `status` and `brief` list
them.

- PIN-37: A tracked `.aco/board.toml` may name `lane_shared = ["<entry>", ...]`: an entry ending `/` covers every path below it, any other exactly one file; absent, no path is lane-shared.
- PIN-38: A `lane_shared` value that is no list of unique strings refuses `board configuration <path> lane_shared must be a list of unique repository paths` (see E-PIN-40).
- PIN-39: An absolute, `..`-climbing, or non-canonical entry refuses `board configuration <path> lane_shared entry '<entry>' is not a canonical path inside the repository` (see E-PIN-41).
- PIN-40: Outside a release's count (PIN-66), only the trunk's committed copy counts, as the last fetch left it, never a worktree's; with no trunk copy none is lane-shared, an unreadable one is a git failure.
- PIN-41: An entry counts when the trunk tracks a path it names: the file itself, or at least one path below a directory entry; any other, a bare directory or a missing file included, covers nothing.
- PIN-66: A release's `lane_uncovered` reads the copy its merge's first parent holds, judged by PIN-37..39 and PIN-41 with that parent as trunk; none there shares nothing, an unreadable one follows LANREC-113.
- PIN-42: A trunk copy that refuses costs only the lane-shared answer: `status` and `brief` name its defect (STAT-21).

## Dependency paths

Ruled by the operator.

- PIN-44: A tracked `<path>` may name `dependency_paths = ["<entry>", ...]`: an entry ending `/` covers every path below it, any other exactly one path; absent, none is a dependency path.
- PIN-48: A listed path CLAIM-19 or CLAIM-20 would refuse as a scope, or one not in normal form, is covered by no entry.
- PIN-45: A `dependency_paths` value that is no list of unique strings refuses `board configuration <path> dependency_paths must be a list of unique repository paths`.
- PIN-46: An absolute, `..`-climbing or non-canonical entry refuses `board configuration <path> dependency_paths entry '<entry>' is not a canonical path inside the repository`.
- PIN-47: Only the run's own tracked `<path>` decides; `aco land` reads the default branch's clean checkout (LANDCMD-11), never the pull request head's copy.
- PIN-49: Without an `idea_label` entry the label is `idea`; a value that is no non-empty string without surrounding space refuses `board configuration idea_label must be a non-empty label`.
- PIN-50: Without a `canonical_remote` entry the canonical remote is `origin`; a named one is taken as written.
- PIN-51: A blank, padded or non-string `canonical_remote`, or one starting with `-`, refuses `board configuration <path> canonical_remote must be a non-empty remote name not starting with '-'`.
- PIN-52: A parent, child, blocker or pull request head naming another repository refuses `GitHub renamed <old> to <new>; point the canonical remote at <new>` (after a write: LAND-38; see E-PIN-42).
- PIN-53: Under `github` storage a forge target other than the canonical remote's refuses `forge target <t> does not match canonical remote <c>; run aco from that repository's checkout`, exit `2`.
- PIN-54: A tracked `<path>` may name `production_paths = ["<entry>", ...]`, in `dependency_paths`'s form (PIN-44, PIN-48): a path is production when an entry covers it and no `dependency_paths` entry does.
- PIN-55: A `production_paths` value that is no list of unique strings refuses `board configuration <path> production_paths must be a list of unique repository paths`.
- PIN-56: An absolute, `..`-climbing or non-canonical entry refuses `board configuration <path> production_paths entry '<entry>' is not a canonical path inside the repository`.
- PIN-57: `item new` alone resolves a `--repo` naming another discovered repository to that checkout, under either storage, so PIN-04 and PIN-53 judge its own remote (ITEM-67).
- PIN-58: `<path>` may hold `[[audit]]` tables with `name`, `label`, `landings`, `days`, `run`; an `audit` that is no array of tables refuses `board configuration <path> audit must be an array of tables`.
- PIN-59: An entry with another key refuses `<entry> has unknown key <keys>`, one missing a key `<entry> is missing <keys>`.
- PIN-60: A `name` that is not plain refuses `<entry> name must be a unique non-empty name`, a `label` that is not plain `<entry> label must be a unique non-empty label without a comma`.
- PIN-61: `landings` outside 1 to 5000 or `days` below 1 refuses `<entry> landings must be a positive integer up to 5000` (see E-PIN-43) or `<entry> days must be a positive integer`; a boolean is no integer.
- PIN-62: A `run` that is no text with a visible character refuses `<entry> run must be non-empty text`.

In PIN-59..62 `<entry>` is `board configuration <path> audit entry <i>`, `<i>` counting from 1. A `name` or `label` is plain when it is non-empty, unpadded, free of display controls and no other entry's; a label is also free of commas.

## Surface paths and test paths

Decided by the head.

- PIN-63: A tracked `<path>` may name `surface_paths = ["<entry>", ...]`, in `dependency_paths`'s form (PIN-44, PIN-48): a path is a surface when an entry covers it and no `test_paths` entry (PIN-67) does.
- PIN-64: A `surface_paths` value that is no list of unique strings refuses `board configuration <path> surface_paths must be a list of unique repository paths`.
- PIN-65: An absolute, `..`-climbing or non-canonical entry refuses `board configuration <path> surface_paths entry '<entry>' is not a canonical path inside the repository`.
- PIN-67: A tracked `<path>` may name `test_paths = ["<entry>", ...]`: an entry is in `dependency_paths`'s form (PIN-44) or a name pattern `*.<word>.<extension>`, covering each file whose name ends so.
- PIN-68: A `test_paths` value that is no list of unique strings refuses `board configuration <path> test_paths must be a list of unique repository paths`.
- PIN-69: An absolute, `..`-climbing or non-canonical entry refuses `board configuration <path> test_paths entry '<entry>' is not a canonical path inside the repository`.
- PIN-70: Any other entry holding `*` refuses `board configuration <path> test_paths entry '<entry>' holds * but is no name pattern such as *.test.ts` (see E-PIN-44).

`<word>` and `<extension>` are ASCII letters, digits, `_` and `-`; several words may stand between, as in `*.svelte.test.ts`. No other key takes a name pattern.

## `storage = "state-ref"` is forge-free

Decided by the head.

- PIN-04: Under `storage = "state-ref"`, a forge command refuses an OWNER/REPO `--repo` with `--repo is meaningless under storage = state-ref`, bar PIN-57's `item new`; other `--repo`s refuse first (OUT-08).
- PIN-05: Under `storage = "state-ref"`, that command without a resolvable canonical `<remote>/HEAD` refuses `cannot resolve the default branch; run aco from a checkout with <remote>/HEAD set`.

## Item identity: `aco-xxxxxx` versus `#n`

Decided by the head.

- PIN-06: `aco item new --title TITLE` under `storage = "state-ref"` prints exactly one line, the minted id `aco-` plus six lowercase hex characters, exit `0` (see E-PIN-03).
- PIN-07: `aco item new --title TITLE --json` prints `docs/specs/output.spec.md`'s envelope: `{"ok": true, "reason": "created", "item": "aco-xxxxxx", "number": n}`.
- PIN-30: Under `storage = "state-ref"` a printed sentence or string `--json` field names an item `aco-xxxxxx`, never `#<n>`; the paragraph below names its two exceptions.
- PIN-08: An id argument that is no `aco-xxxxxx`, `#n` or `n` refuses `'<value>' is not an item reference; use aco-xxxxxx, #n, or the bare number n`, bar ITEM-108..112 on `item show`/`edit` (see E-PIN-04).
- PIN-31: Under `storage = "state-ref"` an id argument past `aco-ffffff` refuses `<n> names no state-ref item; an item id ends at aco-ffffff` before any lookup, under `--json` OUT-06's envelope.

PIN-30's two exceptions keep `#<n>`: `item show`'s header (ITEM-07), which prints the forge number beside the item's id; and a number past `aco-ffffff` a stored claim still carries, which names no item (PIN-31) and so is never dressed as an id no command takes back.

## Commands refused by the wrong pin

Decided by the head.

- PIN-09 (retired).
- PIN-10 (retired).
- PIN-11: `aco item close ITEM` under `storage = "github"` refuses `the forge closes its issues; aco never governs them`.
- PIN-12 (retired).

## The state-ref item file, one layer above the block

Ruled by the operator.

- PIN-13: An `items/` entry whose file name is not `aco-` plus six lowercase hex characters plus `.md` makes a whole-store read refuse `items/<name> is not a valid item file name` (E-PIN-39).
- PIN-35: A command on one item goes past such an entry, which stays byte for byte (CAS-61): `item show`, `item edit`, `item close`, `rule`, `brief`, `check`, and `start` up to its fresh claim (PIN-36).
- PIN-36: A command over the whole store refuses with PIN-13's sentence: `board`, `next`, `rulings`, `cut`, `item new` (`--not-a-twin` too), a fresh `start`, `release --merged`.
- PIN-14: A read of an `items/<id>.md` entry whose bytes are not valid UTF-8 refuses `item <id> is not valid UTF-8`, then ITEM-38's repair clause.
- PIN-15: A read of an `items/<id>.md` entry with no valid `aco` block and `[record]` refuses `item <id> has a malformed aco block (<defect>)`, then ITEM-38's repair clause (see E-PIN-07).
- PIN-43: PIN-15's `<defect>` shows each display control escaped as NEXT-37 does, in the sentence and in `--json`'s `message`.
- PIN-16: An item whose own `record.parent` names an id no `items/` entry carries refuses `item <parent-id> is referenced as a parent but does not exist`, except in `aco rulings` (RUL-21).
- PIN-17: An item whose own `record.blocked_by` names an id no `items/` entry carries refuses, naming itself, `item <item-id> lists blocker <blocker-id>, which does not exist`, except in `aco rulings` (RUL-21).
- PIN-34: An item whose own `record.blocked_by` names one id twice refuses ITEM-43's `item <item-id> lists blocker <blocker-id> more than once` (see E-PIN-38), except in `aco rulings` (RUL-21).
- PIN-29: While PIN-14/PIN-15 refuse an item, only the `item close` and `item edit --kind` ITEM-53 names, a child as ITEM-54 decides, refuse, lowest id, before any write (E-PIN-07).

## Writing a fresh state-ref item

Decided by the head.

- PIN-18: `aco item new --title TITLE --parent PARENT` against a `PARENT` no `items/` entry carries refuses `<parent-id> does not exist`, before any write.
- PIN-19: Three failed random-hex mint attempts against an already-full six-character neighbourhood refuse `could not mint a fresh item id in 3 attempts; retry`, before any write.
- PIN-20: `aco item new --title TITLE --origin gitlab#42` stores that reference in `record.origin`, so `aco item show <item-id>` ends its header `origin gitlab#42`, never `origin none`.
- PIN-21: `aco item new` under `storage = "state-ref"` writes through the same one CAS write path `aco cut`'s own child creation uses (`docs/specs/ref-store-cas.spec.md`, CAS-19..CAS-21).

## Editing and closing a state-ref item

Decided by the head.

- PIN-22: `aco item edit ITEM --base HASH < body.md` under `storage = "state-ref"` replaces the item's stored body (ITEM-71) and prints `EDITED aco-xxxxxx`, exit `0` (see E-PIN-08).
- PIN-23: `aco item edit ITEM --base HASH` against an `ITEM` no `items/` entry carries refuses `<item-id> does not exist in <repository>` (`<repository>`: PIN-28).
- PIN-24: `aco item edit ITEM --base HASH` piping a body with no valid `aco` block refuses with its first defect (`docs/specs/body-block.spec.md`); ITEM-79 excepts an idea item under `storage = "github"`.
- PIN-25: `aco item close ITEM` under `storage = "state-ref"` prints `CLOSED aco-xxxxxx` then a `freed: ` line naming every item `ITEM`'s own close just freed, or `freed: none`, exit `0` (see E-PIN-09).
- PIN-26: `aco item close ITEM` against an item still carrying a live claim refuses `<item-id> has a live claim (<agent> (<role>)); release the claim first`, before any write.
- PIN-27: A second `aco item close ITEM` on an already-closed item refuses `<item-id> is already closed (closed on <closed_at>)`.
- PIN-28: `aco item close ITEM` for an `ITEM` no `items/` entry carries refuses `<item-id> does not exist in <repository>`: `owner/repo` on a forge host, a forge-less remote's path less `.git` (E-PIN-10).

## Never

- `aco item close` never reaches a GitHub API call: it is refused by name under `storage = "github"` before the item forge is ever resolved; `item new` there opens the issue itself (ITEM-26) and a whole-body `item edit` reaches the forge only through its locked base-hash write (ITEM-72); a narrow `--size`/`--whole` edit names no base (ITEM-50).
- Under `storage = "state-ref"`, `aco status`, `aco bootstrap`, `aco rescope`, `aco release` and `aco start --branch` never resolve the item forge, so PIN-04/PIN-05 never gate them.
- `--repo` never selects a repository under `storage = "state-ref"`: there is no host-based target to override.
- Under `storage = "state-ref"`, `aco item edit`/`close` never overwrite a concurrent writer's change: a stale expected oid refuses by name instead (CAS-20; `item edit` reports it `stale`, ITEM-72), and the item's stored bytes stay exactly what the last landed write left. Under `storage = "github"` the forge has no conditional write: a change between the read and the write is overwritten and only the history check afterwards reports it (ITEM-76).
- `item edit --kind` never lands beside an item that turned malformed after PIN-29's check: its write commits only onto the `items/` it checked (`docs/specs/ref-store-cas.spec.md` CAS-51), else refuses `items/ was written since this write checked it; re-read and retry`.
- An `aco start` resuming its live claim (START-06) never reads the board.
- `aco item close` never deletes an item file or any of its other bytes: only `state`, `closed_at`, and `updated_at` move.

## Examples

`Setup: bare-remote` is a fresh work repository whose `origin` is a local bare
repository with `main` at one commit, a git identity, `origin/HEAD`, and
`ACO_AGENT` set to `Ada`; `<remote>`, `<tmp>`, and `<home>` are the runner's
own paths, `<item-id>` the id a session itself minted.

### E-PIN-01 — an untracked pin refuses before anything else

Setup: bare-remote, `.aco/board.toml` present on disk but never `git add`ed

```console
$ aco status
2> ERROR: .aco/board.toml is not tracked in this checkout, so its storage pin cannot be trusted: git add -f .aco/board.toml
exit 2
```

### E-PIN-32 — an absent pin names its one-time adoption

Setup: bare-remote, no `.aco/board.toml` in the checkout at all

```console
$ aco status
2> ERROR: .aco/board.toml does not exist in this checkout; merge a pull request adding only .aco/board.toml into the default branch first, without aco (fetch first if the default branch may already carry it)
exit 2
```

### E-PIN-33 — a lane cut before the adoption merges the trunk

Setup: bare-remote, branch `lane` cut at `main`'s first commit, then a commit adding `.aco/board.toml` pushed to `origin/main`, and a worktree `<tmp>/lane` on `lane`

```console
$ cd <tmp>/lane
$ aco status
2> ERROR: .aco/board.toml does not exist in this checkout, but origin/main tracks it; merge origin/main into this branch
exit 2
```

### E-PIN-34 — without a pin, an unconfigured origin names itself (CHECK-15)

Setup: E-PIN-33's, then `git remote remove origin`

```console
$ cd <tmp>/lane
$ aco status
2> ERROR: cannot determine the trunk: canonical remote 'origin' is not configured
exit 2
```

### E-PIN-35 — a stale trunk fetch still answers the adoption sentence

Setup: E-PIN-33's, then `refs/remotes/origin/main` reset to `main`'s first commit, as a fetch before the adoption left it

```console
$ cd <tmp>/lane
$ aco status
2> ERROR: .aco/board.toml does not exist in this checkout; merge a pull request adding only .aco/board.toml into the default branch first, without aco (fetch first if the default branch may already carry it)
exit 2
```

### E-PIN-36 — a branch that removed the pin itself restores it

Setup: E-PIN-33's, then in `<tmp>/lane` `git merge origin/main`, `git rm .aco/board.toml` and a commit

```console
$ cd <tmp>/lane
$ aco status
2> ERROR: .aco/board.toml was removed on this branch; restore it with git checkout origin/main -- :/.aco/board.toml
exit 2
```

### E-PIN-37 — a newer trunk still restores the pin the branch removed

Setup: E-PIN-36's, then a further commit pushed to `origin/main` and fetched, and a directory `<tmp>/lane/docs`

```console
$ cd <tmp>/lane
$ aco status
2> ERROR: .aco/board.toml was removed on this branch; restore it with git checkout origin/main -- :/.aco/board.toml
exit 2
$ cd docs
$ git checkout origin/main -- :/.aco/board.toml
exit 0
```

### E-PIN-02 — an unrecognized storage value

Setup: bare-remote, `.aco/board.toml` tracked with `storage = "gitlab"`

```console
$ aco status
2> ERROR: board configuration .aco/board.toml storage must be 'github' or 'state-ref'
exit 2
```

### E-PIN-11 — an unknown key carrying a bidi override

Setup: bare-remote checkout at `/repo`, `.aco/board.toml` tracked with the one line `"a\u202eb" = 1`

```console
$ aco next
2> ERROR: board configuration /repo/.aco/board.toml has unknown top-level key a\u202eb
exit 2
```

### E-PIN-40 — a lane_shared value that is not a list

Setup: bare-remote checkout at `/repo`, `.aco/board.toml` tracked with `lane_shared = "scripts/vulture_whitelist.py"`

```console
$ aco status
2> ERROR: board configuration /repo/.aco/board.toml lane_shared must be a list of unique repository paths
exit 2
```

### E-PIN-41 — a lane_shared entry outside the repository

Setup: bare-remote checkout at `/repo`, `.aco/board.toml` tracked with `lane_shared = ["../other/registry.txt"]`

```console
$ aco status
2> ERROR: board configuration /repo/.aco/board.toml lane_shared entry '../other/registry.txt' is not a canonical path inside the repository
exit 2
```

### E-PIN-42 — a clone whose origin names a renamed repository

Setup: bare-remote, `origin` set to `git@github.com:overnightworks/agent-providers.git`, item `#437` a child of container `#434`, GitHub calling the repository `overnightworks/agent-runtime`

```console
$ aco start 437
2> ERROR: GitHub renamed overnightworks/agent-providers to overnightworks/agent-runtime; point the canonical remote at overnightworks/agent-runtime
exit 2
```

### E-PIN-43 — an audit entry whose landings exceed the trunk walk

Setup: bare-remote checkout at `/repo`, `.aco/board.toml` tracked with one `[[audit]]` table whose `landings = 5001`

```console
$ aco next
2> ERROR: board configuration /repo/.aco/board.toml audit entry 1 landings must be a positive integer up to 5000
exit 2
```

### E-PIN-44 — a test_paths entry that would cover every source file

Setup: bare-remote checkout at `/repo`, `.aco/board.toml` tracked with `test_paths = ["*.ts"]`

```console
$ aco status
2> ERROR: board configuration /repo/.aco/board.toml test_paths entry '*.ts' holds * but is no name pattern such as *.test.ts
exit 2
```

### E-PIN-03 — a fresh state-ref item, minted and shown

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked

````console
$ aco item new --title "Reset export"
<item-id>
2> <item-id> misses Now; aco item edit <item-id> --base <body_hash> fills it (hash: aco item show <item-id> --json)
2> <item-id> misses Next; aco item edit <item-id> --base <body_hash> fills it (hash: aco item show <item-id> --json)
2> <item-id> misses Done when; aco item edit <item-id> --base <body_hash> fills it (hash: aco item show <item-id> --json)
exit 0
$ aco item show <item-id>
<item-id> · #n · open · parent none · origin none
```aco
version = 1
now = ""
next = ""
done_when = ""

[record]
title = "Reset export"
state = "open"
kind = "task"
labels = []
blocked_by = []
created_at = "<created_at>"
updated_at = "<updated_at>"
```
exit 0
````

### E-PIN-04 — an id argument in no recognized form

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked

```console
$ aco item show not-an-id
2> ERROR: 'not-an-id' is not an item reference; use aco-xxxxxx, #n, or the bare number n
exit 2
```

### E-PIN-07 — a hand-corrupted item file

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `items/aco-000001.md` hand-written with no `aco` block, `<child-id>` an open item whose `record.parent` is `aco-000001`, `<item-id>` another open Task with no parent and no child and blocking no item

```console
$ aco item show aco-000001
2> ERROR: item aco-000001 has a malformed aco block (body malformed: aco: no aco block); repair it with aco item edit aco-000001 --base <body_hash> and a body whose aco block carries a valid [record]; aco item show aco-000001 --json prints the body_hash
exit 2
$ aco item close <child-id>
2> ERROR: item aco-000001 has a malformed aco block (body malformed: aco: no aco block); repair it with aco item edit aco-000001 --base <body_hash> and a body whose aco block carries a valid [record]; aco item show aco-000001 --json prints the body_hash
exit 2
$ aco item close <item-id>
CLOSED <item-id>
freed: none
exit 0
```

### E-PIN-38 — a stored blocker listed twice

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-m>` open with `blocked_by = ["<item-b>", "<item-b>"]`, `<item-a>` open with no live claim, blocking no item

```console
$ aco board --json
2> ERROR: item <item-m> lists blocker <item-b> more than once
{"ok": false, "reason": "unavailable", "message": "item <item-m> lists blocker <item-b> more than once"}
exit 2
$ aco item close <item-a>
CLOSED <item-a>
hint: could not read the board to report what this write freed (item <item-m> lists blocker <item-b> more than once); run `aco board --json` once it is repaired
exit 0
```

### E-PIN-39 — an entry whose file name names no item

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `items/NOTANID` and `items/aco-000001` (no `.md`) hand-written, `<item-id>` open with no live claim

```console
$ aco next
2> ERROR: items/NOTANID is not a valid item file name
exit 2
$ aco item close <item-id>
CLOSED <item-id>
hint: could not read the board to report what this write freed (items/NOTANID is not a valid item file name); run `aco board --json` once it is repaired
exit 0
```

### E-PIN-08 — editing an item

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-id>` already open

````console
$ aco item edit <item-id> --base sha256:<hex> <<'BODY'
```aco
version = 1
now = "Cut on 19.09.2026."
next = "Build it."
done_when = "It is built."
```
BODY
EDITED <item-id>
exit 0
````

### E-PIN-09 — closing an item that freed another

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-id>` open with no live claim, `<other-id>` open and blocked only by `<item-id>`

```console
$ aco item close <item-id>
CLOSED <item-id>
freed: <other-id>
exit 0
$ aco item close <item-id>
2> ERROR: <item-id> is already closed (closed on <closed_at>)
exit 2
```

### E-PIN-10 — closing an item no entry carries, forge-less remote

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, no `items/aco-ffffff.md`

```console
$ aco item close aco-ffffff
2> ERROR: aco-ffffff does not exist in <remote>
exit 2
```
