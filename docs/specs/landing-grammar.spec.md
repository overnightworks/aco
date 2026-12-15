# Landing grammar

What a landing is, and the two related classification grammars every reader
tells it from: a merge or squash commit's own trailer block on the trunk,
and the `Work-Item:`/`No-Item:` line in a pull request body before it
merges -- the same two keys, but not the same value grammar (`## The trunk's
own trailer block` vs. `## The pull request body's own grammar`, below).
This file owns both grammars, `aco check <pr>`'s classification, the
parent-closing rule, what `aco release --merged` verifies, and the
"Landungen" landing view `aco board` derives from them.
Each command's own spec (`docs/specs/check.spec.md`, `docs/specs/release.spec.md`,
`docs/specs/board.spec.md`) cites these IDs rather than restates them. `aco check <sha>` and, under
`storage = "state-ref"`, `release --merged <sha|empty>` read
the trunk's own trailer block directly and need no forge at all: a commit's
trailer is local history, unlike a pull request's classification. Under
`storage = "github"`, `release --merged <pr>` reads it too,
once it has the merge commit's own sha from the forge: the trunk's trailer
block is that release's authority for which item it closes, never the pull
request's own -- separately mutable -- body.

`<n>` is a bare issue or pull request number, always printed `#<n>`;
`<number>` is a trailer's number printed bare, without `#`. `<item>`
and `<ref>` are a parsed `Work-Item:` value or closing reference, always
printed fully qualified as `<owner>/<repo>#n` -- even where the line or
argument that named it used a bare `#n` -- because `IssueReference` resolves
a bare number against the reading repository before printing it again.
`<label>` is an item as every printed sentence names it:
`#<n>` under `storage = "github"` (this file's default assumption unless a
criterion says otherwise), `aco-xxxxxx` under `storage = "state-ref"`;
`docs/specs/storage-pin.spec.md` PIN-30 owns the `state-ref` form. A `--json` integer
field never uses `<label>` -- it is always the bare number. `<sha>` is a commit id,
`<branch>` a git branch name, `<author>` a pull request's author, `<kind>`
`docs`, `fix` or `deps`. A trailer block is read through git's own trailer parsing
(`%(trailers:key=...,valueonly)`), never by scanning the message body for a
matching line. A commit that git reads as carrying neither trailer, and whose
message ends in the block GitHub's merge queue appends (an optional line of
hyphens, then a paragraph of `Co-authored-by:` trailers), is read once more
through git's trailer parsing with that block cut off (LAND-83, LAND-84).

## Behavior table

| state \ trigger | trunk trailer (`aco board`) | `aco check <pr>` \| `aco check <sha>` | `aco release --merged <pr>` \| `--merged <sha\|empty>` (state-ref) | Landungen (`aco board`) |
|---|---|---|---|---|
| single `Work-Item:` trailer | LAND-01 | LAND-48 | LAND-47, LAND-52, LAND-59 | LAND-42 |
| repeated `Work-Item:` trailer | LAND-02 | LAND-48 | LAND-52, LAND-59 | LAND-42 |
| control byte inside a trailer value | — (lands nothing, LAND-42) | LAND-03 | — | — |
| valid `Work-Item:` + closing reference | — | LAND-04, LAND-87..90, LAND-98..100 | LAND-29, LAND-49, LAND-82 | LAND-41 |
| valid `No-Item:` + lane claim | — | LAND-05, LAND-87..90, LAND-98..100 | LAND-37 | — |
| `No-Item: deps` PR with configured dependency paths | — | LAND-71..77 | — | — |
| PR listing `.aco/ahead-of-caller.toml` and leaving it malformed | — | LAND-94, LAND-95 | — | — |
| `No-Item: deps` PR without configured dependency paths | — | LAND-70 | — | — |
| `No-Item: deps` merge commit trailer | — | LAND-48 | LAND-37, LAND-64 | — |
| no line, dependabot-authored PR | — | LAND-91, LAND-70..77 | LAND-37 | — |
| no classification / no trailer | — | LAND-06, LAND-58 | LAND-32, LAND-52, LAND-62, LAND-80 | — |
| contradictory trunk trailer (both, or repeated `No-Item:`) | — (lands nothing, LAND-42) | LAND-60 | LAND-61 | — |
| state-ref `Work-Item:` trailer number past `aco-ffffff` | — | LAND-68 | — | — |
| trunk classification followed by the merge queue's `Co-authored-by:` paragraph | LAND-83 | LAND-83 | LAND-83 | LAND-83 |
| trunk classification followed by any other text | — | LAND-84 | LAND-84 | — |
| classification line inside a fenced block | — | LAND-07 | — | — |
| two classification lines | — | LAND-08 | LAND-32 | — |
| two `Work-Item:` lines | — | LAND-09 | LAND-32 | — |
| malformed `Work-Item:` value | — | LAND-10 | LAND-32 | — |
| malformed/unknown `No-Item:` kind | — | LAND-11 | LAND-32 | — |
| cross-repository head branch | — | LAND-12 | — | — |
| wrong target branch | — | LAND-13 | LAND-31 | — |
| foreign-repository work item | — | LAND-14 | LAND-52, LAND-62 | — |
| commit outside the first-parent trunk | — | LAND-57 | LAND-52, LAND-62 | — |
| `Work-Item:` naming a container | — | LAND-101 | — | — |
| no active claim on the head branch | — | LAND-15, LAND-16 | — | — |
| `No-Item:` PR carrying a closing reference | — | LAND-17 | — | — |
| missing/extra closing reference | — | LAND-18, LAND-19 | — | — |
| non-closing landing keyword (`Implements #n`) | — | LAND-20 | — | — |
| last open child, no uncut row and no hold | — | LAND-21 | — | — |
| last open child, parent a running attempt, no uncut row and no LAND-92 hold | — | LAND-96, LAND-97 | — | — |
| last open child, parent holds an open or returned option line or an operator `wait` | — | LAND-92 | — | — |
| last open child, an uncut row remains | — | LAND-22, LAND-79 | — | — |
| other open children, parent `Next` non-empty, parent also named for closing | — | LAND-19, LAND-79, LAND-97 | — | — |
| other open children, no `Next` line | — | LAND-24 | — | — |
| other open children, `Next` line non-empty | — | LAND-25 | — | — |
| an open sub-issue in another repository | — | LAND-86 | — | — |
| malformed/wrong-kind parent | — | LAND-26, LAND-27 | — | — |
| parent in another repository | — | LAND-28 | — | — |
| pull request not merged | — | — | LAND-30 | — |
| PR names a different item / kind mismatch | — | — | LAND-62, LAND-64, LAND-66, LAND-67, LAND-85 | — |
| work item still open | — | — | LAND-55, LAND-63 | — |
| forge unreachable right after the release commits | — | — | LAND-38, LAND-50 | — |
| a state-ref store the board read refuses after the release commits | — | — | LAND-65, LAND-50 | — |
| `--abandoned` outcome | — | — | LAND-39 | — |
| issue-less lane, `storage = "state-ref"` | — | — | LAND-56 | — |
| still-open item a merged PR already declared | — | — | — | LAND-43, LAND-51, LAND-53 |
| that item reopened after the last merge declaring it | — | — | — | LAND-81 |
| the Landungen view's own rows | — | — | — | LAND-44, LAND-45, LAND-54 |

## The trunk's own trailer block

Decided by the head.

- LAND-01: A merge or squash commit whose own trailer block carries `Work-Item: #10` marks #10 `code-landed` in `aco board`'s STAGE column, whether or not any pull request body also names it.
- LAND-02: A trailer block repeating `Work-Item:` (a squash commit carrying `Work-Item: #11` and `Work-Item: #12`) marks every named item `code-landed`, unlike a pull request body, which allows only one.
- LAND-03: A control-byte trailer value (`#12\x1f#13`) reads as one literal value: a defect that lands nothing (LAND-42), `aco board` exit `0`; `check <sha>` refuses the defect sentence, exit `2`.
- LAND-48: `aco check <sha>` reads `<sha>`'s own trailer: `Work-Item:` prints `<sha> declares Work-Item: <label>`, `No-Item:` prints `<sha> declares No-Item: <kind>`, exit `0`.
- LAND-57: A `<sha>` outside the walked first-parent trunk refuses `<sha> is not on the first-parent trunk`, exit `2`.
- LAND-58: A trunk `<sha>` carrying neither trailer refuses `<sha> carries no \`Work-Item:\` or \`No-Item:\` trailer`, exit `2`.
- LAND-60: A trunk `<sha>` whose trailer block is contradictory -- both `Work-Item:` and `No-Item:`, or `No-Item:` repeated -- makes `check <sha>` refuse `REFUSED: <sha> <that defect sentence>`, exit `2`.
- LAND-61: That same contradictory `<sha>` makes `release --merged <sha>` refuse `ERROR: <sha> <that defect sentence>`, exit `2`, before any write.
- LAND-68: State-ref `check <sha>` refuses a `Work-Item:` number, `#` or bare, past `aco-ffffff`: `<sha> carries \`Work-Item:\` <number>, which names no state-ref item; an item id ends at aco-ffffff`, exit `2`.

## The pull request body's own grammar

Ruled by the operator.

A pull request body's `Work-Item:` value reads a narrower, stricter grammar
than the trunk trailer's (above): only `OWNER/REPO#n` or `#n` -- never the
bare `n` or `aco-xxxxxx` forms `parse_item_reference` accepts for a trunk
trailer, and never trimmed by that function either. Here, the `Work-Item`/
`No-Item` key and a `No-Item:` value are matched case-insensitively (`docs`,
`Docs`, and `DOCS` all classify the same body, `No-Item: DOCS` included),
and the value itself has its surrounding spaces and tabs trimmed before it
is read (`parse_pull_request_classification`).

- LAND-04: A body carrying `Work-Item: #10` and a closing reference for #10 makes `aco check <pr>` print `PR #<n> by <author> declares Work-Item: <owner>/<repo>#10`, exit `0` (CHECK-26).
- LAND-05: A body carrying `No-Item: docs` with an active issue-less lane claim on the pull request's head branch prints `PR #<n> by <author> declares No-Item: docs`, exit `0` (CHECK-26).
- LAND-06: A body carrying neither `Work-Item:` nor `No-Item:` makes `check` print `REFUSED: pull request #<n> carries no \`Work-Item:\` or \`No-Item:\` line`, exit `2`, unless LAND-91.
- LAND-07: A `Work-Item:`/`No-Item:` line inside a fenced code block is documentation, not a declaration: a body carrying one only there refuses the same as LAND-06.
- LAND-08: A body carrying two classification lines (a `Work-Item:` and a `No-Item:`, or two `No-Item:` lines) refuses `carries <n> classification lines; exactly one is required`, exit `2`.
- LAND-09: A body naming two `Work-Item:` lines refuses `names two work items, #a and #b; split it`, exit `2`.
- LAND-10: A `Work-Item:` value that is not `OWNER/REPO#n` or `#n` refuses `carries \`Work-Item: <value>\`; a work item reads OWNER/REPO#n or #n`, exit `2`.
- LAND-11: A `No-Item:` value that is not `docs`, `fix` or `deps` refuses `carries \`No-Item: <value>\`; an issue-less pull request is docs, fix, or deps`, exit `2`.
- LAND-12: A pull request whose head branch lives in another repository refuses `proposes a branch of <repo>; cross-repository pull requests are not classified`, exit `2`, before the body is even read.
- LAND-13: A pull request that does not target the repository's default branch refuses `targets '<branch>', not the default branch '<default>'`, exit `2`.
- LAND-14: A `Work-Item:` naming another repository's issue refuses `names work item <ref> of another repository, which holds no claim here`, exit `2`.
- LAND-15: A `Work-Item:` item with no active claim on the pull request's own head branch refuses `has no active claim for #<n> on branch '<branch>'`, exit `2`.
- LAND-16: A `No-Item:` pull request with no active issue-less lane claim on its head branch refuses `has no active issue-less lane claim on branch '<branch>'`, exit `2`.
- LAND-17: A `No-Item:` body that also carries a closing reference refuses `declares no work item but closes <ref>; name it as the work item`, exit `2`.
- LAND-70: A `deps` pull request under a configuration naming no `dependency_paths` refuses `declares No-Item: deps, but .aco/board.toml names no dependency_paths`, exit `2`.
- LAND-71: A `deps` change outside `dependency_paths` refuses `changes <paths>, which dependency_paths in .aco/board.toml does not name; a bump that needs a code edit lands as No-Item: fix`, exit `2`.
- LAND-72: A `No-Item: deps` pull request passing LAND-16, LAND-17, LAND-70, LAND-71 and LAND-73..76 prints `PR #<n> by <author> declares No-Item: deps`, exit `0`.
- LAND-73: A file listing holding fewer or more records than the forge's own changed-file count refuses `lists <k> of its <n> changed files; aco judges only a complete listing`, exit `2`.
- LAND-74: A renamed file's record counts its old and new path, a deleted file's its path; the path set is taken after LAND-73 compares record counts, never before.
- LAND-75: A file listing is read between two reads of the pull request's head and changed-file count; it is judged only when both reads name the expected head and the same count.
- LAND-76: A listing failing LAND-75 refuses `changed while aco listed its files; run the command again`, exit `2`; `check` expects the head it read, `land` the readiness head `--head` verified.
- LAND-77: LAND-71 and LAND-87 names escape controls, cut to 40 with `…`, past three end `and <k> more`; `land` caps LAND-71's refusal at 200 characters with `ERROR: `, cutting names to keep `No-Item: fix`.
- LAND-78: A `#n`, slice-title or trunk `Work-Item:` number has at most 18 ASCII digits; a longer or non-ASCII one is no reference, never truncated, and a trunk trailer carrying one lands nothing.
- LAND-87: A pull request changing paths its live claim leaves uncovered passes and prints `uncovered: <paths>`, named as LAND-77; neither `check` nor `land` writes the claim.
- LAND-88: A claim covers a path a scope entry equals or is an ancestor of, or a tracked `lane_shared` entry covers it (PIN-41); `--whole` widens nothing; a rename needs both paths covered (LAND-74).
- LAND-89 (retired).
- LAND-90: Every pull request's listing is read once and judged by LAND-73..76; its notes print only past every refusal, and `lane_shared` is read at most once, only when a scope leaves a path.
- LAND-98: Live claims whose held paths (CLAIM-78) meet the paths LAND-99 counts print `overlaps issue <label> on <paths>`, joined by `, `, named as CLAIM-31, 33 and 34, escaped as LAND-77.
- LAND-99: LAND-98 counts every listed path but one only a tracked `lane_shared` entry covers; a claim never meets its own pull request, and with nothing uncovered or met no line prints.
- LAND-100: A peer's branch or the trunk that cannot be read prints CLAIM-80's or CLAIM-82's `WARNING:` line before LAND-98's, which counts scopes alone; with no other live claim no warning prints.
- LAND-91: A body with no live `Work-Item:` or `No-Item:` line and the forge author `app/dependabot` classifies as `No-Item: deps`; LAND-70..77 and LAND-87..90 judge it, `land` writes the trailer (LAND-48).
- LAND-94: A pull request listing `.aco/ahead-of-caller.toml` malformed at its head refuses `leaves .aco/ahead-of-caller.toml malformed: <sentence>` (AHEAD-04..09, 16..19, 21, 22), exit `2`.
- LAND-95: A list removed at the head, empty or without `code` passes LAND-94 (AHEAD-01); a pull request that does not list the file is never judged by it, and a refusal writes nothing.

The forge computes the file listing against the merge base, which aco does not observe: merging the default branch adds none of its paths, a merge's own resolution counts. LAND-87 and LAND-98 judge the listing LAND-73..76 proves.

Issue-less refusal order: LAND-16, LAND-17, LAND-70, LAND-75/76, LAND-73, LAND-71/77, LAND-94.
- LAND-18: A `Work-Item:` body with no closing reference for that item refuses `carries no closing reference for its work item <item>`, exit `2`.
- LAND-19: Other closing references refuse `closes <ref> besides its work item <item>; a pull request lands one item`, exit `2`; LAND-21 names the parent of a last-child landing, LAND-79 takes precedence.
- LAND-20: `Implements #n`/`Lands #n` name work a pull request touched, but GitHub closes on neither word: a body carrying one beside its own closing reference for the declared item still passes, exit `0`.

## The work item's own kind

Decided by the head.

A container's work lands through its children, so a container is never a pull request's work item. The refusal comes after LAND-14 and before LAND-15, so the claim is never looked at: a head is never sent to `aco start` on a container (CLM-11 refuses that).

- LAND-101: A container work item refuses `Work-Item <item> is a container; a container lands through its children: declare the child item this change lands, or cut one with aco cut <number>`, exit `2`.

## Parent closing at the last open child

Decided by the head.

Parentage is GitHub's own sub-issue relation, read fresh for every `check`;
the "parent" is the one recorded for the declared work item, and the acceptance criteria below assume
the other classification checks pass. An uncut `[[slice]]` row is work left in
the parent. A malformed body's own defect sentence
is `docs/specs/body-block.spec.md`'s own fact, cited here as `<body defect
sentence>`, not restated.

The refusals apply in this order, the first match winning: the parent's own
defects (LAND-26, LAND-27), then LAND-24 (also when `next` is empty), then LAND-18,
then LAND-79, LAND-92, LAND-96 and LAND-21, and only then LAND-19.

- LAND-102: The parent is the one the work item's issue answer names, with body and kind from the parent's own issue answer; a work item without a parent asks GitHub for no answer but its own.
- LAND-21: A last-child landing whose parent holds no uncut `[[slice]]` row and no hold (LAND-92, LAND-96) closes it, else refuses `closes the last open child of parent <ref>; close the parent too`, exit `2`.
- LAND-23 (retired).
- LAND-22: The same landing, when the parent still holds an uncut `[[slice]]` row (or LAND-92 or LAND-96 applies), may pass without closing the parent: exit `0`.
- LAND-79: A landing closing a parent that still holds an uncut `[[slice]]` row refuses `closes parent <ref> although its body still holds an uncut slice row; cut it or delete the row first`, exit `2`.
- LAND-92: A last-child landing whose parent holds no uncut `[[slice]]` row but an open or returned option line, or an `operator` wait, may pass without closing the parent: exit `0` (E-LAND-92).
- LAND-93: Closing a LAND-92 parent refuses `closes parent <ref> although it still holds an open option line or an operator wait; rule the line or answer the step first`, exit `2` (E-LAND-92).
- LAND-96: A last-child landing whose parent holds no uncut `[[slice]]` row and no LAND-92 hold but is a running attempt (BODY-158) may pass without closing it: exit `0` (E-LAND-96).
- LAND-97: A landing closing a parent whose `[attempt]` runs (BODY-158), last child or not, refuses `closes parent <ref> although it is` and BODY-159's phrase, exit `2`; LAND-79 and LAND-93 go first.
- LAND-24: A landing leaving other open children behind, with no parent `Next` line, refuses `leaves parent <ref> open with <n> other open child/children, whose body carries no Next line`, exit `2`.
- LAND-25: The same landing, when the parent's `Next` line is non-empty, passes without closing the parent: exit `0`.
- LAND-86: An open sub-issue of the parent in another repository counts as another open child: closing the last local child is no last-child landing (LAND-21 does not fire) and LAND-24 applies.
- LAND-26: A parent whose own body reads as malformed refuses `has parent <ref> with a <body defect sentence>`, exit `2`, before the last-child rule runs; a valid but incomplete parent proceeds to it.
- LAND-27: A recorded parent whose own kind is not `container` refuses `has parent <ref> of kind <kind>, which is not a container; only a container holds children`, exit `2`.
- LAND-28: A recorded parent in another repository sets no parent requirement (LAND-21, LAND-22, LAND-24..LAND-27, LAND-79, LAND-92/93/96/97 do not apply): the landing neither must nor may close it, exit `0`.

## What `release --merged` requires

Decided by the head.

- LAND-29: `release <n> --merged <pr>` succeeds once the pull request merged into default and its merge commit's `Work-Item:` trailer names this item; LAND-55 closes an open one first unless REL-47.
- LAND-69: A pull request's merge commit is the one GitHub recorded for its merge: a merge commit, `aco land`'s squash commit (LANDCMD-27) or `quality merge`'s; LAND-29, 62, and 64 read each alike.
- LAND-49: A successful `--merged` release prints `freed: <label>, <label>` (or `none`) and `next:` as NEXT-02 prints its first line (or `none`); `--json` carries `"freed": [n,...]` and `"next": n`/`null`.
- LAND-82: A successful release's `next:` (and `--json` `next`) never names the item it closed, even while the forge's open listing still shows that item.
- LAND-30: A pull request that is not merged refuses `pull request #<n> is not merged`, exit `2`, before anything is written.
- LAND-31: A pull request merged into a branch other than the default refuses `pull request #<n> merged into '<branch>', not the default branch '<default>'`, exit `2`.
- LAND-32: A pull request body's own classification defect (LAND-06..LAND-11) refuses `pull request #<n> <that same defect sentence>`, exit `2` -- `check` only; a lane release reads its trailer (LAND-64).
- LAND-33 (retired).
- LAND-34 (retired).
- LAND-35 (retired).
- LAND-62: A merge commit off the walked trunk, with no `Work-Item:` trailer, or naming another item refuses `merge commit <sha> of pull request #<n> <that LAND-52 defect sentence>`, exit `2`, before any write.
- LAND-80: LAND-62's no-trailer refusal ends `; release it with --abandoned "landed as PR #<n> without a Work-Item: trailer" and close #<item> by hand`; the other LAND-62 sentences gain nothing.
- LAND-64: For a lane release, a merge commit off the trunk, with no trailer, or with a malformed `No-Item:` trailer refuses `merge commit <sha> of pull request #<n> <that defect sentence>`, exit `2`.
- LAND-66: For a lane release, a merge commit whose trailer carries `Work-Item:` refuses `merge commit <sha> of pull request #<n> carries \`Work-Item: <value>\`; <way out>`, exit `2`: LAND-85, else LAND-67.
- LAND-67: A malformed or foreign `Work-Item:` value's way out reads `an issue-less lane needs a \`No-Item: <docs|fix|deps>\` trailer; release it with --abandoned "landed as PR #<n> with a malformed trailer"`.
- LAND-85: When every `Work-Item:` value is `#n`, `aco-xxxxxx` or `n`, the way out reads `release it with aco release <n> --merged <pr>` per item, joined by ` or `, never `--abandoned`.
- LAND-55: Unless REL-47 applies, a still-open work item whose landing pull request verifies is closed by this release: a comment `landed by PR #<n>`, then the close — never a refusal.
- LAND-63: A rerun of LAND-55's own close that finds its `landed by PR #<n>` comment already posted skips it and closes straight away, never posting it twice.
- LAND-36 (retired).
- LAND-37: `release --merged <pr>` for a lane, against a merge commit trailer carrying only `No-Item: docs`, releases the claim without reading any closing reference or pull request body.
- LAND-38: A forge outage after the write committed prints `hint: could not read the board to report what this write freed (<error>); run \`aco board --json\` once the forge is reachable`.
- LAND-65: A board read refusal (PIN-16/17/34) after the write committed prints `hint: could not read the board to report what this write freed (<refusal>); run \`aco board --json\` once it is repaired`.
- LAND-50: The release LAND-38 or LAND-65 reports on never undoes or fails on that hiccup: its claim stays released and its exit code stays `0`, exactly as a reachable forge would have produced.
- LAND-39: `--abandoned "<reason>"` never verifies a pull request or reads the board: it prints `RELEASED ...` alone, with no `freed`/`next` line and no `hint` line, ever.
- LAND-47: Under `storage = "state-ref"`, `release --merged <sha|empty>` reads the trunk walk (LAND-01/LAND-02); empty picks the newest commit naming this claim's item.
- LAND-52: That commit must sit on the walked trunk and carry a `Work-Item:` trailer naming this item, or the release refuses by name, exit `2`, before any write.
- LAND-59: On success, `release --merged <sha>` closes the item and releases the claim in one commit, reporting `freed:`/`next:` as LAND-49 does.
- LAND-56: `--merged` requires an issue number under `storage = "state-ref"`, refusing `--merged under storage = state-ref requires an issue number; an issue-less lane has no item to close`, exit `2`.
- LAND-40 (retired).

## The Landungen view

Decided by the head.

- LAND-41: `aco board` marks an item `code-landed` when a merged pull request carries a closing or landing keyword (`Lands`/`Implements` too) naming it — wider than `check`'s own closing reference.
- LAND-42: `aco board` also marks an item `code-landed` from the trunk's own trailer block alone (LAND-01/LAND-02), independent of any pull request — one union, never two disagreeing sets.
- LAND-43: `aco board`'s `RECOVERY` names a still-open item there from a merged pull request's typed `Work-Item:` line, unless LAND-81 applies (CLAIM-52 says why one can be open there); LAND-53 names the exits.
- LAND-51: `aco board`'s recovery reading is keyed on that typed `Work-Item:` line and its merge time, and per LAND-81 on the item's last reopen, never on the trunk trailer and never on an issue's update time.
- LAND-81: An open item whose last reopen is later than the merge of every pull request that declares it is not recovery; its stage and rank are unchanged.
- LAND-53: `aco next` names each recovery item as `RECOVERY\n<label>: close it if its work is done; to keep it open, close and reopen it`, before the next item, after only `--digest` lines (NEXT-89).
- LAND-44: `aco board`'s Landungen view lists one row per trunk-trailer-landed item, sha and date from that commit, under both storages, item open or closed.
- LAND-45: Under `github` only, Landungen adds one row per item a merged pull request plainly landed (LAND-41) with no trailer, deduped against trailer rows, which always win.
- LAND-54: `board --json`'s `"landings"` rows each carry `{"item", "committed_at", "sha", "pull_request"}`, exactly one of `sha`/`pull_request` non-`null`.

- LAND-46 (retired).
- LAND-83: A trunk commit ending in the classification paragraph, then only a paragraph of `Co-authored-by:` lines (key in any letter case; a hyphen line may precede it), reads that classification as LAND-01.
- LAND-84: Any other text after the classification paragraph, or another kind of line among the `Co-authored-by:` lines, leaves the commit unclassified; LAND-60/LAND-61 still refuse a doubled one.

## Never

- `dependency_paths` never certifies a change safe: it bounds where a `deps` pull request may write; review still judges workflow and tool-configuration changes.
- LAND-71 is a tripwire for cooperative agents, not a boundary (aco#1064 line 1): push rights to the canonical remote stop outsiders. Nothing stops an agent under the operator's own identity from merging without `aco land`; the merge commit records who merged. Neither the forge's branch protection nor its review is claimed to stop anyone.
- LAND-87 and LAND-98 never refuse and never write a claim: a claim says who works where, not which paths are locked, so a landing outside it or on another lane is reported, not stopped.
- A force-push back to the exact head preflight read, during the bracketed listing or before the pinned merge, is not detected (an accepted ABA residual).

- A body line or a branch name never makes a pull request dependabot-authored, and a present `Work-Item:`/`No-Item:` line, valid or not, always wins over LAND-91.
- A merge commit trailer `No-Item: deps` releases a lane as `docs`/`fix` do (LAND-37); `release --merged` never re-judges its paths: the trailer decides (LAND-64).

- A trunk commit's own `No-Item:` trailer never marks any issue `code-landed`; only a `Work-Item:` trailer does.
- A trunk commit's contradictory trailer block — both `Work-Item:` and `No-Item:`, or `No-Item:` repeated — is never read as a landing by the trunk trailer walk itself (LAND-42): it lands nothing there, the same as a commit that carries neither. `check <sha>` and `release --merged <sha>` (LAND-60/LAND-61) read that same commit directly, and do refuse it by name — never letting `Work-Item:` win by ordering.
- A `Work-Item:` reference sitting in a commit's ordinary message prose, outside its own trailer block, is never read as a landing.
- The trunk walk never follows a side branch: only the first-parent line a merge or squash commit sits on counts, and it never reads a hardcoded `origin` — only the repository's own configured canonical remote.
- `check`/`release --merged` never read a body's `Advances #n` line as a declaration or a closing reference: a dispatched slice is its own item, and only its own pull request closes it.
- The last-child rule reads the parent's block-owned `next` and `[[slice]]` entries, never stale prose beside the block.
- `release --abandoned` never verifies a pull request, never closes an item, and never reports `freed`/`next`.
- Under `storage = github`, a numbered item's own `release --merged <pr>` never trusts the pull request's own `body` for which item it closes: only its merge commit's own trailer, read after the fact, decides -- a body edited after the merge changes nothing this release verifies.
- Under `storage = github`, an issue-less lane's own `release --merged <pr>` never trusts the pull request's own `body` for whether it declares `No-Item:` either: only its merge commit's own trailer decides (LAND-64).

## Examples

`Setup: bare-remote` is a fresh work repository whose `origin` is a local bare
repository with `main` at one commit, a git identity, `origin/HEAD`, and
`ACO_AGENT` set to `Ada`; `<remote>`, `<tmp>` and `<home>` are the runner's own
paths. A session for `check <pr>`/`release --merged` also names a fixed,
deterministic fake `gh` as a setup precondition —
named here, not built by this spec.

### E-LAND-01 — a trunk trailer lands an item with no pull request in sight

Setup: bare-remote, fake `gh`, a merge commit on `main` carrying `Work-Item: #10` in its own trailer block, issue `#10` open with no pull request naming it

```console
$ set -o pipefail && aco board --json | python3 -c "import json,sys; print(json.load(sys.stdin)['items'][0]['stage'])"
code-landed
exit 0
```

### E-LAND-02 — `check <pr>` accepts a classified, closed landing

Setup: bare-remote, fake `gh`, pull request `#57` merged into `main`, body `Work-Item: #42\n\nCloses #42`, an active claim on issue `#42` matching the pull request's head branch

```console
$ aco check 57
PR #57 by Ada declares Work-Item: <owner>/<repo>#42
exit 0
```

### E-LAND-03 — `check <pr>` refuses an unclassified body

Setup: bare-remote, fake `gh`, pull request `#58` whose body carries `Advances #42` and nothing else

```console
$ aco check 58
2> REFUSED: pull request #58 carries no `Work-Item:` or `No-Item:` line
exit 2
```

### E-LAND-04 — `release --merged` closes a still-open work item itself

Setup: bare-remote, fake `gh`, pull request `#57` merged, body `Work-Item: #42\n\nCloses #42`, its own merge commit's trailer also naming `Work-Item: #42`, issue `#42` claimed and still open on the forge

```console
$ aco release 42 --merged 57
RELEASED issue #42: <claim-id>
freed: none
next: none
exit 0
```

### E-LAND-05 — a last-child landing that must also close its parent

Setup: bare-remote, fake `gh`, parent `#5` a container with one open child `#42`, no uncut row, pull request `#57` merged, body `Work-Item: #42\n\nCloses #42`

```console
$ aco check 57
2> REFUSED: pull request #57 closes the last open child of parent <owner>/<repo>#5; close the parent too
exit 2
```

### E-LAND-87 — a pull request changing a path its claim does not cover

Setup: bare-remote, fake `gh`, an active claim on `#72` with scope `README.md`, pull request `#12` on its branch, body `Work-Item: #72\n\nCloses #72`, changed files `README.md` and `docs/x.md`

```console
$ aco check 12
PR #12 by Ada declares Work-Item: <owner>/<repo>#72
uncovered: docs/x.md
exit 0
```

### E-LAND-98 — a path inside another live claim

Setup: as E-LAND-87, and issue `#55` held by `Bob (builder)` on `bob/issue-55`, scoped to `docs/x.md`

```console
$ aco check 12
PR #12 by Ada declares Work-Item: <owner>/<repo>#72
uncovered: docs/x.md
overlaps issue #55 on docs/x.md
exit 0
$ aco check 12 --json
2> uncovered: docs/x.md
2> overlaps issue #55 on docs/x.md
{"ok": true, "reason": "valid", "kind": "pull_request", "number": 12}
exit 0
```

### E-LAND-94 — a pull request leaving the list of code built ahead of its caller malformed

Setup: bare-remote, fake `gh`, an active claim on `#72` with scope `.aco/ahead-of-caller.toml`, pull request `#12` on its branch, body `Work-Item: #72\n\nCloses #72`, changed file `.aco/ahead-of-caller.toml`, which holds `[[cod]]` at the head

```console
$ aco check 12
2> REFUSED: pull request #12 leaves .aco/ahead-of-caller.toml malformed: .aco/ahead-of-caller.toml has the unknown top-level key 'cod'
exit 2
```

### E-LAND-79 — closing a parent that still holds an uncut slice row

Setup: bare-remote, fake `gh`, parent `#5` a container with one open child `#42`, one uncut `[[slice]]` row and `Next` line `keiner`, pull request `#57` merged, body `Work-Item: #42\n\nCloses #42\nCloses #5`

```console
$ aco check 57
2> REFUSED: pull request #57 closes parent <owner>/<repo>#5 although its body still holds an uncut slice row; cut it or delete the row first
exit 2
```

### E-LAND-92 — closing a parent that still holds an open option line

Setup: bare-remote, fake `gh`, parent `#5` a container with one open child `#42`, no uncut `[[slice]]` row, one open option line, pull request `#57` merged, body `Work-Item: #42\n\nCloses #42\nCloses #5`

```console
$ aco check 57
2> REFUSED: pull request #57 closes parent <owner>/<repo>#5 although it still holds an open option line or an operator wait; rule the line or answer the step first
exit 2
```

The body `Work-Item: #42\n\nCloses #42` passes with exit `0`: the parent stays open for the operator's answer.

### E-LAND-96 — closing a parent whose attempt still runs

Setup: bare-remote, fake `gh`, parent `#5` a container whose `[attempt]` runs, with one open child `#42`, no uncut `[[slice]]` row and no option line; pull request `#57` merged, body `Work-Item: #42\n\nCloses #42\nCloses #5`

```console
$ aco check 57
2> REFUSED: pull request #57 closes parent <owner>/<repo>#5 although it is an attempt without its outcome: record it with aco outcome once it ended; while it runs, its work goes on a child or another item
exit 2
```

The body `Work-Item: #42\n\nCloses #42` passes with exit `0`, and the parent stays open (LAND-96). After `aco outcome 5 dropped …` the second body refuses LAND-21's sentence, and the first body passes. While the attempt runs, a second open child `#43` and a `Next` line on `#5` leave the first body refusing the same sentence (LAND-97).

### E-LAND-47 — a merge landing closes its item and releases the claim under state-ref

Setup: bare-remote, `storage = "state-ref"`, `main` carrying a merge commit whose trailer names `aco-00000a` (`#10`), item `#10` open and claimed

```console
$ aco release 10 --merged
RELEASED issue aco-00000a: <claim-id>
freed: none
next: none
exit 0
```

### E-LAND-52 — a commit off the first-parent trunk refuses

Setup: bare-remote, `storage = "state-ref"`, item `#10` open and claimed, `<sha>` a commit on a side branch never merged into `main`

```console
$ aco release 10 --merged <sha>
2> ERROR: <sha> is not on the first-parent trunk
exit 2
```

### E-LAND-62 — a github merge commit with no trailer refuses `release --merged`

Setup: bare-remote, fake `gh`, pull request `#57` merged into `main`, body `Work-Item: #42\n\nCloses #42`, its own merge commit carrying no trailer, issue `#42` claimed and open

```console
$ aco release 42 --merged 57
2> ERROR: merge commit <sha> of pull request #57 carries no `Work-Item:` trailer; release it with --abandoned "landed as PR #57 without a Work-Item: trailer" and close #42 by hand
exit 2
```

### E-LAND-66 — a github merge commit naming a work item refuses an issue-less lane's release

Setup: bare-remote, fake `gh`, pull request `#57` merged into `main` from a `fix/`-prefixed lane branch, body `No-Item: fix`, its own squash commit's trailer naming `Work-Item: fix/x` instead, a live issue-less lane claim on that branch

```console
$ aco release --merged 57
2> ERROR: merge commit <sha> of pull request #57 carries `Work-Item: fix/x`; an issue-less lane needs a `No-Item: <docs|fix|deps>` trailer; release it with --abandoned "landed as PR #57 with a malformed trailer"
exit 2
```

With its trailer naming `Work-Item: #42` instead:

```console
$ aco release --merged 57
2> ERROR: merge commit <sha> of pull request #57 carries `Work-Item: #42`; release it with aco release 42 --merged 57
exit 2
```

### E-LAND-48 — `check <sha>` reads a trunk commit's own trailer

Setup: bare-remote, `main` carrying a commit whose trailer reads `Work-Item: #20`

```console
$ aco check <sha>
<sha> declares Work-Item: #20
exit 0
```

### E-LAND-56 — `release --merged` with no issue number under state-ref refuses

Setup: bare-remote, `storage = "state-ref"`, a live issue-less lane claim

```console
$ aco release --merged
2> ERROR: --merged under storage = state-ref requires an issue number; an issue-less lane has no item to close
exit 2
```

### E-LAND-60 — a contradictory trunk trailer refuses `check <sha>`

Setup: bare-remote, `main` carrying a commit whose trailer reads `Work-Item: #20` and `No-Item: docs`

```console
$ aco check <sha>
2> REFUSED: <sha> carries both `Work-Item:` and `No-Item:` trailers; a landed commit is one or the other
exit 2
```

### E-LAND-61 — the same contradictory trailer refuses `release --merged <sha>`

Setup: bare-remote, `storage = "state-ref"`, item `#20` open and claimed, `main` carrying a commit whose trailer reads `Work-Item: #20` and `No-Item: docs`

```console
$ aco release 20 --merged <sha>
2> ERROR: <sha> carries both `Work-Item:` and `No-Item:` trailers; a landed commit is one or the other
exit 2
```

### E-LAND-83 — a merge queue's appended co-author paragraph leaves the classification readable

Setup: bare-remote, `main` carrying a commit whose message ends `No-Item: fix`, a blank line, `---------`, a blank line and a paragraph of two `Co-authored-by:` lines

```console
$ aco check <sha>
<sha> declares No-Item: fix
exit 0
```

### E-LAND-84 — other text after the classification still leaves the commit unclassified

Setup: bare-remote, `main` carrying a commit whose message ends `No-Item: fix`, a blank line, the line `Thanks.`, a blank line and a `Co-authored-by:` paragraph

```console
$ aco check <sha>
2> REFUSED: <sha> carries no `Work-Item:` or `No-Item:` trailer
exit 2
```
