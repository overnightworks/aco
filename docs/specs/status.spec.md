# `aco status`

`aco status`: the one read of every live claim under `refs/aco/state`, plain
text or `--json`, repository-wide, by issue, or by `--path`. This file owns
the command's own argument shape, its `UNCLAIMED`/`CONFLICT` states, its own
overlap note, its `--json` object shape and `reason` vocabulary, `--path`'s
narrower read, and its forge-freedom. `docs/specs/output.spec.md` owns the
`--json` envelope itself (OUT-nn: key order, `ok`, `message`); this file
names only `status`'s own `reason` values. `docs/specs/claim-record.spec.md`
owns one claim's own identity, resource, and `whole:` line (CLAIM-01,
CLAIM-29, CLAIM-36, CLAIM-41, CLAIM-47..50) and its own `--json` field
order (CLAIM-69); `docs/specs/landing-grammar.spec.md` owns the storage-aware
`<label>` convention every command's narrative output shares; this file
cites those IDs rather than restating them. A refusal reaching this
command's own sink prints `ERROR: <sentence>` on stderr, exit `2`, the
shared sink `docs/specs/ref-store-cas.spec.md`'s own preamble already documents.
`<sha>`, `<tip>`, and `<claim-id>` are the runner's own values.

## Behavior table

| state \ trigger | `aco status` (text) | `aco status --json` | `aco status --path P` (text) | `aco status --path P --json` |
|---|---|---|---|---|
| no matching claim | STAT-01, STAT-02 | STAT-03 | STAT-10 | STAT-13 |
| a matching claim, no conflict | — | STAT-17 | — | STAT-13 |
| two claims share one identity | STAT-04 | STAT-05 | — | — |
| a claim overlapping another's scope | STAT-06 | STAT-08 | — | — |
| a live claim's branch touched paths outside its scope, or is unread | STAT-06, STAT-34 | STAT-08, STAT-34 | STAT-34 | STAT-34 |
| a matching claim, `lane_shared` configured | STAT-19, STAT-20 | STAT-22 | STAT-23 | STAT-22 |
| the trunk's committed `board.toml` refuses | STAT-21 | STAT-22 | STAT-23 | STAT-22 |
| the trunk's `.aco/board.toml` holds no file | STAT-33 | STAT-33 | STAT-33 | STAT-33 |
| one holder, no extra fields | — | STAT-07, STAT-09 | STAT-11 | STAT-13 |
| more than one holder of one path | — | — | STAT-12 | STAT-13 |
| `storage = "state-ref"` | STAT-14 | STAT-15 | — | — |
| an OWNER/REPO `--repo`, or a non-GitHub canonical remote | STAT-16 | STAT-16 | STAT-16 | STAT-16 |
| `--repo` not shaped OWNER/REPO | OUT-08 | OUT-08 | OUT-08 | OUT-08 |
| the fetched state ref itself is rewritten or malformed | STAT-18 | STAT-18 | STAT-18 | STAT-18 |
| a claim's text holds a display control | STAT-32 | STAT-32 | STAT-32 | STAT-32 |

## The empty repository and an unclaimed issue

- STAT-01: `aco status` with no issue argument, against no live claims, prints `UNCLAIMED repository`, exit `0` (see E-STAT-02).
- STAT-02: `aco status <n>` against an issue with no live claim prints `UNCLAIMED issue <label>`, `<label>` the storage-aware form STAT-14 owns, exit `0`.
- STAT-03: `aco status --json` against no matching claims prints the envelope, `reason: "unclaimed"`, then `"issue": <n-or-null>, "tip": <tip-or-null>, "claims": []`, then STAT-22's keys.
- STAT-17: `aco status --json` against a matching, non-conflicting claim reports `reason: "claimed"`, `ok: true`, exit `0`.

## `CONFLICT`, status's own read of two claims on one identity

Reached only through a `claims/` tree pairing two entries whose decoded
identity coincides -- no command here writes that state; a live claim
already refuses a second one on the same identity (`docs/specs/claim-record.spec.md`,
CLAIM-11/CLAIM-12).

- STAT-04: Two live claims recorded under the same lane identity both print `CONFLICT` in place of `CLAIMED` at the head of their own line, exit `2`.
- STAT-05: The same pair under `--json` reports `reason: "conflict"`, `ok: false`, and each claim's own `"state": "CONFLICT"`, exit `2`.

## Status's own overlap note

The cost-and-overlap line `aco claim` prints at claim time is that
command's own fact; `aco status` renders overlap separately as one line per
claim block, positioned after any resource or `whole:` line, naming only
the peer and its claim id, never the meeting paths.

- STAT-06: A claim with a live peer ends its own block with `overlaps issue <label> (<claim-id>), issue <label> (<claim-id>)`, comma-joining every peer; a claim with no peer prints no such line (see E-STAT-05).
- STAT-08: `aco status --json`'s `claims[]` object carries an `"overlaps"` array of `{"issue", "lane", "claim_id", "agent"}` objects, one per peer STAT-06's own line names, `[]` when none.
- STAT-24: `aco status <n>` prints issue #<n>'s own claims and every claim that overlaps one of them or shares its identity, in text and under `--json`.
- STAT-34: Text `aco status` and `aco status <n>` print CLAIM-80's warning indented in that claim's block, right after its scope lines; `--json` adds no field, `--path` reads no branch, exit unchanged.

## The lane-shared paths

- STAT-19: Text `aco status` over a claim ends with one line `lane-shared: <entry>, <entry>`, each trunk-committed `lane_shared` entry (PIN-37); none configured or no trunk (STAT-31), no such line.
- STAT-20: An entry naming no tracked path (PIN-41) shows as `<entry> (names no tracked path)`, never as a bare grant (see E-STAT-06).
- STAT-21: A trunk copy whose content refuses (an unknown key, PIN-38, PIN-39) shows `lane-shared: unavailable (<sentence>)` instead; the claims still print, exit unchanged (see E-STAT-06).
- STAT-33: The trunk's `.aco/board.toml` holding no file refuses `aco status` whole before any claim prints, with or without `--path`: `unavailable`, exit `2`, under `--json` `reason: "unavailable"`.
- STAT-22: `--json`, also with `--path`, ends with `"lane_shared": [{"path", "tracked"}, ...]` and `"lane_shared_unavailable": null`; on STAT-21's defect `null` and `"<sentence>"`.
- STAT-23: `aco status --path P` with no holder prints `LANE-SHARED P` when P is a tracked file entry or lies below a tracked directory entry (PIN-41); STAT-21's line follows the answer (see E-STAT-06).

## `--json`'s claim object, beside the fields `claim-record.spec.md` owns

- STAT-07: `aco status --json`'s `claims[]` object carries `"resource"`/`"resource_value"`, both `null` without a hold, beside CLAIM-41's own printed `resource <name>=<value>` line.
- STAT-09: `aco status --json`'s `claims[]` object carries `"age"` (CLAIM-47's own rendered text) and `"old"` (CLAIM-48's own boolean), so a caller never re-derives either from a timestamp.

## `--path`, a narrower read that never touches claim age

- STAT-10: `aco status --path P` against no holder prints `UNCLAIMED P`, exit `0` (see E-STAT-03).
- STAT-11: `aco status --path P` against one holder prints `CLAIMED P issue <label>: <agent> (<role>) claim=<claim-id>`, with no `base=`, `branch=`, or age field, exit `0` (see E-STAT-03, E-STAT-05).
- STAT-12: `aco status --path P` against more than one holder appends one line, `overlap: issue <label> (<claim-id>), issue <label> (<claim-id>)`, after every holder's own line (see E-STAT-05).
- STAT-13: `aco status --path P --json` prints the envelope, `reason: "unclaimed"`/`"claimed"`, then `"path": P, "claims": [...]`, none carrying an `"overlaps"` key (see E-STAT-03).
- STAT-25: `aco status --path P` prints a holder's `--whole` reason (CLAIM-29) as the indented line `  whole: <reason>` right below that holder's line, and never a `resource` line.
- STAT-26: `aco status --path P --json`'s per-holder object carries `"resource"` and `"resource_value"` (`null` without a hold) and, only when a reason is set, `"whole"` (CLAIM-29).
- STAT-27: `aco status --path P` shows every listed holder as `CLAIMED` (`"state": "CLAIMED"`), even two holders of one identity that plain `aco status` shows as `CONFLICT` (STAT-04).
- STAT-28: `aco status <n> --path P` ignores `<n>` and answers for P alone.

## Storage-aware labels

- STAT-14: Under `storage = "state-ref"`, `aco status <item-id>`'s subject reads the `<label>` form `docs/specs/landing-grammar.spec.md` owns: `issue aco-xxxxxx`, never `issue #<n>`.
- STAT-15: `aco status --json`'s `"issue"` field is always the bare item number under either storage pin, never `aco-xxxxxx`, the convention `docs/specs/landing-grammar.spec.md` states.

## Forge-free

- STAT-16: `aco status` resolves no item forge and reads no remote URL beyond its board-config check; an OWNER/REPO `--repo` and a non-GitHub remote are no error, in text, `--json`, or `--path` (see E-STAT-04).

## Every other refusal

- STAT-18: A lineage break (STAT-29, STAT-30) or a malformed claim record reports through the shared sink and, under `--json`, `reason: "unavailable"`, exit `2`, never `invalid_usage` (STAT-16).
- STAT-29: Plain `aco status` over a claim whose `opened_commit` the fetched tip does not reach refuses with CLAIM-50's sentence; `--path` reads no claim age and never refuses so (see Never).
- STAT-30: A fetched `refs/aco/state` that does not descend from this worktree's last observation refuses with CAS-11's sentence, in every form, `--path` included.
- STAT-31: With no trunk resolving, `aco status` names no lane-shared files: no `lane-shared:` line; `--json` carries `"lane_shared": []`, `"lane_shared_unavailable": null`; claims and exit are unchanged.
- STAT-32: Text `aco status`, `--path` too, shows each display control in a claim's agent, role, branch and `whole:` reason as NEXT-37's escape; `--json` carries it as stored.

## Never

- `aco status` never guesses the trunk after a failed read of `<remote>/HEAD`: it reports `unavailable` with git's own text, exit `2` (STAT-18); STAT-21 stays for a defective trunk copy, STAT-33 refuses a copy that holds no file.
- `aco status --path` never reads a claim's committer-date age: a lineage break in an unrelated claim's `opened_commit` never stops its answer, unlike the plain (non-`--path`) read, which surfaces that break by CLAIM-50's own sentence.
- `aco status` never writes: it is a pure read of the fetched state, never a compare-and-swap transition -- only `aco bootstrap`'s ordinary path creates `refs/aco/state` (`docs/specs/ref-store-cas.spec.md`'s own Never line; `aco reset --confirm` reaches the same creation, CAS-44/CAS-46), and no other command here writes it either.
- `aco status --json`'s `"issue"` field is never the state-ref item id, even under that pin (STAT-15).
- `aco status --path`'s per-holder object never carries an `"overlaps"` key: the caller reads every holder from the one `"claims"` list instead (STAT-13).
- `aco status`'s own overlap note never names the meeting paths: that detail stays `aco claim`'s own cost line, never duplicated here (STAT-06).

## Examples

`Setup: bare-remote` is a fresh work repository whose `origin` is a local
bare repository with `main` at one commit, a git identity, `origin/HEAD`, a
tracked `.aco/board.toml` naming no `storage` key, and `ACO_AGENT`
set to `Ada`; `<sha>`, `<tip>`, and `<claim-id>` are the runner's own values.

### E-STAT-01 -- a live claim, text and `--json`

Setup: bare-remote, bootstrapped, a linked worktree on `ada/issue-42`, already `aco claim 42 --scope README.md`

```console
$ aco status
CLAIMED issue #42: Ada (builder) base=<sha> branch=ada/issue-42 claim=<claim-id> 0h 0m
  README.md
exit 0
$ aco status --json
{"ok": true, "reason": "claimed", "issue": null, "tip": "<tip>", "claims": [{"issue": 42, "lane": null, "claim_id": "<claim-id>", "agent": "Ada", "role": "builder", "base": "<sha>", "branch": "ada/issue-42", "scope": ["README.md"], "resource": null, "resource_value": null, "overlaps": [], "state": "CLAIMED", "age": "0h 0m", "old": false}], "lane_shared": [], "lane_shared_unavailable": null}
exit 0
```

### E-STAT-02 -- an unclaimed repository and issue

Setup: bare-remote, bootstrapped, no live claim

```console
$ aco status
UNCLAIMED repository
exit 0
$ aco status 42
UNCLAIMED issue #42
exit 0
$ aco status --json
{"ok": true, "reason": "unclaimed", "issue": null, "tip": "<tip>", "claims": [], "lane_shared": [], "lane_shared_unavailable": null}
exit 0
```

### E-STAT-03 -- `--path`, claimed and unclaimed

Setup: bare-remote, bootstrapped, a linked worktree on `ada/issue-42`, already `aco claim 42 --scope docs/PRODUCT.md`

```console
$ aco status --path docs/PRODUCT.md
CLAIMED docs/PRODUCT.md issue #42: Ada (builder) claim=<claim-id>
exit 0
$ aco status --path README.md
UNCLAIMED README.md
exit 0
$ aco status --path docs/PRODUCT.md --json
{"ok": true, "reason": "claimed", "path": "docs/PRODUCT.md", "claims": [{"issue": 42, "lane": null, "claim_id": "<claim-id>", "agent": "Ada", "role": "builder", "base": "<sha>", "branch": "ada/issue-42", "scope": ["docs/PRODUCT.md"], "resource": null, "resource_value": null, "state": "CLAIMED"}], "lane_shared": [], "lane_shared_unavailable": null}
exit 0
```

### E-STAT-04 -- forge-free against a non-GitHub remote

Setup: bare-remote except `origin` points at `git@gitlab.com:other/repo.git`, bootstrapped, no live claim

```console
$ aco status
UNCLAIMED repository
exit 0
```

### E-STAT-05 -- overlap and `--path`, under `storage = "state-ref"`

Setup: bare-remote, `storage = "state-ref"` tracked, bootstrapped, two items `<item-a>`
and `<item-b>` open (`aco item new`), a linked worktree on `ada/issue-a` already
`aco claim <item-a> --scope README.md --scope docs/PRODUCT.md`, a second linked
worktree on `ada/issue-b` already `aco claim <item-b> --scope docs/PRODUCT.md`

```console
$ aco status
CLAIMED issue <label>: Ada (builder) base=<sha> branch=ada/issue-a claim=<claim-id> 0h 0m
  README.md
  docs/PRODUCT.md
  overlaps issue <label> (<claim-id>)
CLAIMED issue <label>: Ada (builder) base=<sha> branch=ada/issue-b claim=<claim-id> 0h 0m
  docs/PRODUCT.md
  overlaps issue <label> (<claim-id>)
exit 0
$ aco status --path README.md
CLAIMED README.md issue <label>: Ada (builder) claim=<claim-id>
exit 0
$ aco status --path docs/PRODUCT.md
CLAIMED docs/PRODUCT.md issue <label>: Ada (builder) claim=<claim-id>
CLAIMED docs/PRODUCT.md issue <label>: Ada (builder) claim=<claim-id>
overlap: issue <label> (<claim-id>), issue <label> (<claim-id>)
exit 0
```

### E-STAT-06 -- lane-shared paths, an entry naming no tracked path, and a defective trunk copy

Setup: bare-remote, bootstrapped, the trunk's committed `.aco/board.toml` naming
`lane_shared = ["scripts/registry.txt", "src", "tests/"]` beside a tracked
`scripts/registry.txt` and a tracked `tests/test_one.py`, a linked worktree on `ada/issue-42`, already `aco claim 42 --scope README.md`

```console
$ aco status
CLAIMED issue #42: Ada (builder) base=<sha> branch=ada/issue-42 claim=<claim-id> 0h 0m
  README.md
lane-shared: scripts/registry.txt, src (names no tracked path), tests/
exit 0
$ aco status --path scripts/registry.txt
LANE-SHARED scripts/registry.txt
exit 0
$ aco status --path tests/test_new.py
LANE-SHARED tests/test_new.py
exit 0
$ aco status --path src/x.py
UNCLAIMED src/x.py
exit 0
```

A newer aco then lands `newer_aco_key = true` on the trunk's copy, and the
lane fetches it:

```console
$ aco status
CLAIMED issue #42: Ada (builder) base=<sha> branch=ada/issue-42 claim=<claim-id> 0h 0m
  README.md
lane-shared: unavailable (board configuration refs/remotes/origin/main:.aco/board.toml has unknown top-level key newer_aco_key)
exit 0
$ aco status --path scripts/registry.txt
UNCLAIMED scripts/registry.txt
lane-shared: unavailable (board configuration refs/remotes/origin/main:.aco/board.toml has unknown top-level key newer_aco_key)
exit 0
```
