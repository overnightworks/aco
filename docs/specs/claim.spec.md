# The checks a claim made by `aco start` meets

This file owns the checks a claim made by `aco start` meets: an isolated worktree, a clean tree and
a `HEAD` matching the claim's base, identity resolution (issue vs. lane), the slice-rule checks
against the open board (out-of-order, blocked, container, closed, missing, body-incomplete,
missing-parent) and their `--out-of-order REASON` downgrade, and the warnings it prints.
`docs/specs/start.spec.md` owns the command itself. `docs/specs/claim-record.spec.md` owns the
record, the scope grammar, the width gate, roles, overlap, the cost line (CLAIM-*) and the
malformed-body-before-no-scope priority (CLAIM-68); `docs/specs/body-block.spec.md` owns a malformed
body's own defect sentence (BODY-50) and an incomplete projection's own skip (BODY-51); `aco start`
reuses either sentence verbatim before any write (BODY-52), except that under
`storage = "state-ref"` an item PIN-14 or PIN-15 refuses prints that sentence instead (CLAIM-73).
This file cites those IDs rather than restating them. `<n>` is a claimed issue number, a printed
`#<n>` its `storage = "github"` form and the item id under `storage = "state-ref"` (PIN-30).
`<path>` a repository-relative path, `<reason>` a free-text sentence.

## Behavior table

| state \ trigger | `aco start <n> --scope P` | `aco start <n>` (no `--scope`) | `aco start --branch` |
|---|---|---|---|
| shared main checkout, or trunk branch | CLM-01, CLM-02 | CLM-01, CLM-02 | CLM-01, CLM-02 |
| claim branch/base mismatch the checkout | CLM-03, CLM-04 | CLM-03, CLM-04 | CLM-03, CLM-04 |
| detached HEAD | CLM-33 | CLM-33 | CLM-33 |
| dirty working tree | CLM-05 | CLM-05 | CLM-05 |
| no `--scope` given | — | CLAIM-53, CLAIM-55 | START-35 |
| `--scope` differs from the item's own scope | CLAIM-54 | — | — |
| target unreachable while deriving scope | — | CLM-24 | — |
| higher-priority actionable item is free | CLM-08 | CLM-08 | — |
| an item ahead only by its container or number | CLM-39, CLM-40 | CLM-39, CLM-40 | — |
| `--out-of-order REASON` given, nothing downgraded | CLM-41, CLM-42 | CLM-41, CLM-42 | — |
| `--scope` value holds `*` or `?` | CLM-38 | CLM-38 | CLM-38 |
| `--out-of-order REASON` given | CLM-09 | CLM-09 | — |
| that item's title holds a display control | CLM-34 | CLM-34 | — |
| target is blocked | CLM-10 | CLM-10 | — |
| target is a container | CLM-11 | CLM-11 | — |
| target is closed or missing | CLM-12 | CLM-12 | — |
| target body is malformed | BODY-50, BODY-52, CLAIM-73 | BODY-50, BODY-52, CLAIM-73 | — |
| target body is incomplete | CLM-13 | CLM-13 | — |
| slice-shaped title, no recorded parent | CLM-14, CLM-28 | CLM-14, CLM-28 | — |
| wide scope (width gate) | CLM-18 | CLM-18 | CLM-18 |
| wide scope, `--whole` omitted, the item's own body names one | CLM-21 | CLM-21 | — |
| `--whole REASON` outside BODY-61's bound | CLM-36 | CLM-36 | CLM-36 |
| wide scope, `--whole` omitted, the item's own body malformed | CLM-37 | CLAIM-68 | — |
| wide scope, neither `--whole` nor the item's own body names one | CLM-22 | CLM-22 | CLM-18 |
| higher-priority item names neither `scope` nor a `[[slice]]` row | CLM-23 | CLM-23 | — |

## The checkout precondition

Decided by the head.

CLM-01 and CLM-02 both end with the same fix pointer, `; run git worktree add
../<repo>-worktrees/issue-<n>-<slug> -b <agent>/issue-<n>-<slug>`, appended
to the clause each names below.

- CLM-01: Off an isolated worktree, the claim `start` makes refuses `build claims require an isolated non-main worktree branch` plus the fix pointer above, exit `2`.
- CLM-29: CLM-01's default branch is the one the canonical remote's `HEAD` records; with none recorded, or one naming no branch that resolves, `main` and `master` count as default.
- CLM-32 (retired).
- CLM-30 (retired).
- CLM-02: Sharing main's git dir, the claim `start` makes refuses `build claims require a linked isolated worktree checkout` plus the fix pointer above, exit `2`.
- CLM-03: A lane branch differing from its worktree's own current branch refuses `claim branch '<branch>' does not match checkout branch '<current>'`, exit `2`.
- CLM-33: On a detached HEAD the claim refuses `HEAD is detached; check out the lane branch first`, exit `2`, and writes nothing.
- CLM-04: A standing lane worktree whose `HEAD` moves while `start` checks refuses `claim base <base> does not match checkout HEAD <head>; run start again`, exit `2`; a built one, START-26.
- CLM-20 (retired).
- CLM-05: A lane worktree that turns dirty after START-10's check or during the build refuses `claim must be acquired before the first worktree edit: <path>`, naming the paths, exit `2`, unwritten.

## Identity: issue or lane

Decided by the head.

- CLM-06 (retired).
- CLM-07: Itemless `release`/`rescope` off `docs/`/`fix/`, no lane claim, refuse `branch '<branch>' is not an issueless lane; pass an issue number, or check out a branch prefixed 'docs/' or 'fix/'`, bar REL-58.

## The scope's entries

Decided by the head.

- CLM-38: A `--scope` value holding `*` or `?` refuses `claim scope entries are paths or directories, not glob patterns: '<path>'`, exit `2`, before any write; `[` `]` stay valid (see E-CLM-11).

## Slice-rule checks against the open board

Decided by the head.

- CLM-08: A higher-ranked actionable item free elsewhere (CLM-39) refuses `higher-priority actionable item #<n> (score <n>) is free: <title>; use --out-of-order REASON to proceed`, exit `2` (see E-CLM-02).
- CLM-09: `--out-of-order <reason>` turns CLM-08's/CLM-10's refusal into `WARNING: <same sentence>` beside `CLAIMED`, exit `0`; the reason is never stored, only downgrading the check (see E-CLM-03).
- CLM-34: CLM-08's `<title>` shows each display control escaped (NEXT-37), in the refusal and in CLM-09's `WARNING`.
- CLM-10: A target with an open blocker refuses `#<n> is blocked by <blockers> (open); pass --out-of-order REASON to claim it anyway`, exit `2`; `--out-of-order` downgrades this to a warning too.
- CLM-11: A target that is a container refuses `#<n> is a container; claim a child`, exit `2`, unaffected by `--out-of-order`.
- CLM-12: A closed or missing target refuses `issue #<n> is closed` or `issue #<n> does not exist here`, exit `2`.
- CLM-13: A target whose body is complete but empty on its projection keys refuses `#<n> body incomplete: <fields>`, exit `2`.
- CLM-14: A slice-shaped title with no recorded parent prints `WARNING: looks like slice <n> of #<parent> but is no sub-issue of #<parent>; the parent inherits nothing` (PIN-30), claims, exit `0`.
- CLM-28: Under `storage = "state-ref"` a slice-shaped title whose `#<parent>` lies past `aco-ffffff` names no item, so CLM-14 warns nothing.
- CLM-39: CLM-08 counts an item higher-ranked only where NEXT-85..87's order puts it first before the container; an item first only by its container or number is not higher-ranked.
- CLM-40: An item first only by its container or number neither refuses nor warns: the claim prints no `WARNING`, and `--out-of-order` has nothing to downgrade (see E-CLM-12).
- CLM-41: A fresh item claim given `--out-of-order` that downgraded neither CLM-08 nor CLM-10 prints the hint `--out-of-order was not needed for #<n>` (E-CLM-12) before `CLAIMED`, exit `0`.
- CLM-42: CLM-41's hint comes after CLM-16's warnings; a resume (START-06) prints none (see E-CLM-12).
- CLM-43 (retired).

## Warnings, width and refusals

Ruled by the operator.

- CLM-15 (retired).
- CLM-16: A claim's check warnings print to stdout, after `worktree:` and `branch:` and ahead of `CLAIMED`.
- CLM-17 (retired).
- CLM-18: A scope tripping the width gate refuses before any write, in the wording `claim-record.spec.md` owns (CLAIM-25, CLAIM-26, CLAIM-29), exit `2`.
- CLM-19 (retired).
- CLM-21: With `--whole` omitted, a target naming its own top-level `whole` admits a wide scope exactly as `--whole REASON` would, both held to BODY-61; that sentence lands on the claim (see E-CLM-05).
- CLM-22: Neither `--whole` nor the target's own body `whole` present, the width gate's refusal ends `; pass --whole REASON or set whole in the body`, exit `2` (see E-CLM-05).
- CLM-23: A higher-ranked item naming neither `scope` nor a `[[slice]]` row is skipped by CLM-08's own walk (`docs/specs/next.spec.md` NEXT-23); claiming past it costs no `--out-of-order`.
- CLM-35: A higher-ranked item waiting on the operator (`docs/specs/next.spec.md` NEXT-39) is skipped by CLM-08's own walk too: claiming past it warns of nothing.
- CLM-36: A `--whole` outside BODY-61's bound refuses `whole reason must be one bounded non-empty line`, exit `2`, before any write.
- CLM-37: An explicit wide scope naming no `--whole` refuses a malformed target body by its first defect as CLAIM-68; under `state-ref`, PIN-15 refuses.
- CLM-24: Deriving scope for a target that is missing or a pull request refuses by name, exit `2`, before any slice-rule check runs.
- CLM-25 (retired).
- CLM-31 (retired).
- CLM-26 (retired).
- CLM-27 (retired).

## Never

- `aco start` never writes the state ref when any slice-rule check is error-level: the refusal reaches the collection point before the transition runs.
- `--out-of-order` never downgrades CLM-11 (container), CLM-12 (closed/missing), or a body-contract/body-incomplete refusal: only the out-of-order and blocked checks read it.
- Lane mode never runs a slice-rule check at all: there is no target issue to weigh against the board.
- Lane mode never reads a body `whole` field either: a lane names no item to read one from, so its width gate keeps CLM-18's own wording, never CLM-21/22's.
- `aco start --branch` never takes a lane on a branch outside `docs/`/`fix/`; only `aco start --pr` takes another branch, on a pull request's own head (`docs/specs/adopt.spec.md`).
- `aco start` never lets a git failure while reading its scope drop a directory from the width gate (`docs/specs/claim-record.spec.md`, Never): it refuses with git's detail.

## Examples

`Setup: bare-remote` is a fresh work repository `/work/agent-coordination` whose `origin` is a local
bare repository with `main` at one commit, a git identity, `origin/HEAD`, a tracked
`.aco/board.toml`, `ACO_AGENT` set to `Ada`, and item reads served by a deterministic fake `gh`
(`docs/specs/start.spec.md`, Examples). Commands run from the main checkout.

### E-CLM-02 — a higher-priority item free elsewhere refuses

Setup: bare-remote, bootstrapped, issue `#11` free and higher-ranked than issue `#10`

```console
$ aco start 10 --scope src/lower.py
2> ERROR: higher-priority actionable item #11 (score 40) is free: Top work; use --out-of-order REASON to proceed
exit 2
```

### E-CLM-03 — `--out-of-order` downgrades the refusal to a warning

Setup: bare-remote, bootstrapped, issue `#11` free and higher-ranked than issue `#10`, title `Lower work`

```console
$ aco start 10 --scope src/lower.py --out-of-order "Urgent customer incident."
worktree: /work/agent-coordination-worktrees/issue-10-lower-work
branch: ada/issue-10-lower-work
WARNING: higher-priority actionable item #11 (score 40) is free: Top work; use --out-of-order REASON to proceed
CLAIMED issue #10: <claim-id>
1 of 6 versioned files (17%); overlaps no other open claims
exit 0
```

### E-CLM-05 — a wide scope justified from the item's own body, and the refusal when neither names one

Setup: bare-remote, bootstrapped, issue `#42`, title `Shared lock`, with `scope = [4 paths]` and `whole = "the four adapters share one lock"` in its body

```console
$ aco start 42
worktree: /work/agent-coordination-worktrees/issue-42-shared-lock
branch: ada/issue-42-shared-lock
CLAIMED issue #42: <claim-id>
0 of 6 versioned files (0%); overlaps no other open claims
exit 0
```

Setup: bare-remote, bootstrapped, issue `#43` with `scope = [4 paths]` and no `whole` in its body

```console
$ aco start 43
2> ERROR: scope is wide: 4 paths exceeds three; pass --whole REASON or set whole in the body
exit 2
```

Setup: bare-remote, bootstrapped, issue `#44` with `scope = ["a.py", "b.py", "c.py", "d.py"]` and a `whole` of 513 characters in its body

```console
$ aco start 44 --scope a.py --scope b.py --scope c.py --scope d.py
2> ERROR: #44 body malformed: whole: whole reason must be one bounded non-empty line
exit 2
```

### E-CLM-11 — a glob pattern in the scope refuses, a directory entry is the fix

Setup: bare-remote, bootstrapped, issue `#42`, title `Web pages`, with `scope = ["frontend"]` and a `whole` in its body

```console
$ aco start 42 --scope 'frontend/**'
2> ERROR: claim scope entries are paths or directories, not glob patterns: 'frontend/**'
exit 2
$ aco start 42 --scope frontend
worktree: /work/agent-coordination-worktrees/issue-42-web-pages
branch: ada/issue-42-web-pages
CLAIMED issue #42: <claim-id>
<n> of <total> versioned files (<share>%); overlaps no other open claims
exit 0
```

### E-CLM-12 — an item ahead only by its number needs no reason

Setup: bare-remote, bootstrapped, issues `#10` and `#11` free, alike but for their number; `#11` is titled `Later work`

```console
$ aco start 11 --scope src/later.py
worktree: /work/agent-coordination-worktrees/issue-11-later-work
branch: ada/issue-11-later-work
CLAIMED issue #11: <claim-id>
1 of 6 versioned files (17%); overlaps no other open claims
exit 0
```

Given `--out-of-order` on that first call instead, it has nothing to downgrade and says so (CLM-41):

```console
$ aco start 11 --scope src/later.py --out-of-order "Urgent customer incident."
worktree: /work/agent-coordination-worktrees/issue-11-later-work
branch: ada/issue-11-later-work
hint: --out-of-order was not needed for #11: nothing free ranks above it and nothing blocks it; aco refuses a start that needs one
CLAIMED issue #11: <claim-id>
1 of 6 versioned files (17%); overlaps no other open claims
exit 0
```
