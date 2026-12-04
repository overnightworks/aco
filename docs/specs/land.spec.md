# `aco land`

`aco land <pr>` merges one green pull request under `storage = "github"`
with a pinned head sha and its own composed commit message, or, where the
target branch requires GitHub's merge queue, queues it pinned to that head with
the same message and waits for the queue to merge it (LANDCMD-59..70), or, where only the quality
gate's own checks are red, merges it through `quality merge`, the door (LANDCMD-79..91), then runs the
existing `release --merged <pr>` path (`docs/specs/release.spec.md`,
`docs/specs/landing-grammar.spec.md` LAND-29..39, 49, 50, 55, 62/63/64) unchanged
-- one command instead of "merge, delete the branch, fetch, fast-forward,
release" by hand. This file owns the command's own preflight order and
sentences, the commit message it composes, its idempotent post-merge steps,
and its recovery line; it never restates what `release --merged`'s own
classification, claim, parent, closing, or claimant rules require (cited by
ID) or what a successful release prints (`freed:`/`next:`, LAND-49). `<n>`
is the pull request number as given, `<sha>` its merge commit, `<state>`
GitHub's own `mergeable_state`, `<name>`/`<conclusion>` one check's own name
and conclusion, `<path>` the board configuration `.aco/board.toml`,
`<setting>` one of the two settings in it a head may not change, `storage`
and `canonical_remote` (`idea_label` and
`merge_method` may change), `<title>` the pull request's own title, a "head" the pull request's own head commit read during
preflight, `<actual>` that head's full sha, and `<reviewed>` the head its reviewers saw, the `--head` value lowercased: its
full sha. "Checks" is every check run GitHub reports for the head sha
(every page of `check-runs`), without those of a superseded workflow run and with a pending check for a newest run that superseded another and has not completed (LANDCMD-103 to LANDCMD-105), keeping the
newest run (highest id) of each check name, plus every combined-status context
(`commits/<actual>/status`; an external context such as SonarCloud counts);
"no checks" means both are empty. GitHub owns a check's own name -- no
length this tool controls -- so each name is truncated to 40 characters
with `…` before a name list past three entries prints only the first three,
then `and N more` (`protocol.named_with_overflow_count`); the assembled
sentence is then capped again so no refusal line ever prints past 200
characters, even past that truncation; a display control in it (the set
`docs/specs/next.spec.md` owns, NEXT-37) prints escaped exactly as `next` shows
it (a newline as `\n`, ESC as `\x1b`, U+202E by its code point), while TAB
and NBSP stay as they are, so a capped refusal is always one line. A refusal before any write
prints `ERROR: <sentence>` on stderr, exit `2`, exactly as
`docs/specs/ref-store-cas.spec.md`'s own preamble documents; `aco land` has no
`--json` mode. `<branch>` is the forge's default branch, `<m>` the `merge_method`
pinned in `<path>`, and `<list>` GitHub's allowed methods (LANDCMD-39) comma-joined in the
order `merge`, `squash`, `rebase`.

## Behavior table

| state \ trigger | `aco land <n>` |
|---|---|
| `<n>` below 1 | LANDCMD-44 |
| `--head` not 40 hex digits | LANDCMD-33 |
| no `--head` given | LANDCMD-32 |
| `<path>` absent from this checkout | PIN-32 (cited) |
| `<path>` present but untracked or ignored | PIN-01 (cited) |
| `storage = "state-ref"` | LANDCMD-01 |
| `--coordinator-override` without `--role coordinator` | LANDCMD-19 |
| `--record <file>` malformed, or its last verdict not the `--head` or not an approval, or no risk class | LANDCMD-77 (LANREC-31, LANREC-38..LANREC-40, LANREC-44, LANREC-99, cited) |
| the claims on the head branch store runs: unreadable, beside `--record`, or no approval of `--head`, or no risk class | LANDCMD-77 (LANREC-97, LANREC-98, LANREC-99, cited) |
| the head is not `<reviewed>` | LANDCMD-31 |
| pull request not open | LANDCMD-02 |
| pull request is a draft | LANDCMD-74 |
| the default branch adopts the quality gate and the completed checks hold no `quality / verdict` | LANDCMD-43 |
| not mergeable | LANDCMD-03 |
| `mergeable_state` is `unknown` | LANDCMD-45 |
| a GitHub read before the merge fails | LANDCMD-46, LANDCMD-47, LANDCMD-48, LANDCMD-49 |
| no CI checks at all | LANDCMD-04 |
| a check still running | LANDCMD-05 |
| a check finished neither successful nor skipped | LANDCMD-06 |
| a check run of a workflow run a newer run of the same workflow and event superseded, or that newer run not completed | LANDCMD-103, LANDCMD-104 |
| a newer run that completed without any check run | LANDCMD-105 |
| the gate is adopted and only `quality / verdict`, with or without `quality / sonar`, did not succeed | LANDCMD-79, LANDCMD-80, LANDCMD-92, LANDCMD-93 |
| pull request's own shape (classification line, cross-repository head, target branch) invalid | LANDCMD-07 (LAND-06..13, 32, 91, cited) |
| the head removes `<path>`, changes `storage` or `canonical_remote` in it, or carries an invalid one | LANDCMD-22, LANDCMD-23, LANDCMD-24 |
| named work item not open | LANDCMD-08 |
| named work item open, its attempt running | LANDCMD-101 |
| classification's own claim/parent/closing defect | LANDCMD-09 (LAND-14..28, LAND-70..77, LAND-79, LAND-92..97, cited) |
| a pull request changing paths outside its claim or meeting another live claim | LANDCMD-102 (LAND-87, LAND-98..100, cited) |
| claim held by another agent or role | LANDCMD-10 |
| the authorized claim stores no run and no `--record` is given | LANDCMD-78 (LANREC-100, LANREC-101, cited) |
| checkout unclean or off the default branch | LANDCMD-11 |
| checkout without a git identity | LANDCMD-25 |
| the repository's own settings allow neither a merge commit nor a squash merge | LANDCMD-28 |
| the `merge_method` pin in `<path>` is not among GitHub's allowed methods | LANDCMD-40 |
| the default branch's rules leave neither a merge commit nor a squash merge | LANDCMD-41 |
| every precondition holds | LANDCMD-12, LANDCMD-13, LANDCMD-27, LANDCMD-39, LANDCMD-42, LANDCMD-29, LANDCMD-34, LANDCMD-35, LANDCMD-36 |
| the pull request changed since it was read | LANDCMD-14 |
| GitHub refuses the merge | LANDCMD-37 |
| the merge call fails with a server error, or GitHub is still merging | LANDCMD-71, LANDCMD-72, LANDCMD-73 |
| a step after the merge fails | LANDCMD-15, LANDCMD-16 |
| this repository's own pull request | LANDCMD-17 |
| a RELEASED ending | LANDCMD-57, LANDCMD-54, LANDCMD-55, LANDCMD-58 |
| a pull request already merged (rerun) | LANDCMD-18 |
| the head branch is no safe name, or a merged or queued pull request comes from another repository | LANDCMD-50, LANDCMD-51, LANDCMD-52, LANDCMD-53 |
| a rerun whose release already succeeded | LANDCMD-38 |
| a `merge_queue` rule applies to the target branch | LANDCMD-59, LANDCMD-60 |
| the door path where a `merge_queue` rule applies | LANDCMD-81 |
| the queue path writes the landing message | LANDCMD-61, LANDCMD-62 |
| the queue path enqueues | LANDCMD-63, LANDCMD-64 |
| the queue path waits | LANDCMD-65, LANDCMD-66, LANDCMD-67, LANDCMD-68, LANDCMD-75 |
| a rerun finds the pull request queued, merged or removed | LANDCMD-69 |
| a rerun finds it queued at a head other than its `--head` | LANDCMD-76 |
| the rules or the queue state cannot be read | LANDCMD-70 |
| the door path runs | LANDCMD-82, LANDCMD-88, LANDCMD-90, LANDCMD-91, LANDCMD-94, LANDCMD-99 |
| `quality` is missing or cannot start | LANDCMD-83 |
| the door ends, the pull request open | LANDCMD-84, LANDCMD-100 |
| the door ends | LANDCMD-85, LANDCMD-95, LANDCMD-96, LANDCMD-100 |
| the door ends, the pull request merged after a nonzero exit | LANDCMD-86, LANDCMD-97, LANDCMD-100 |
| a signal reaches `aco land` while the door runs | LANDCMD-87, LANDCMD-98 |
| a rerun finds the pull request merged | LANDCMD-89 |

## Preflight, read-only, in order

Ruled by the operator.

Every step here reads only: the local `refs/aco/state` reads are `store.peek_state` (CAS-49),
never `fetch_state` -- this worktree's own fetch anchor and lineage stamp stay untouched by a
preflight, refused or not, exactly as `reset`'s own read does. The first read comes right after
the pull request's head branch is checked (LANDCMD-50), for the stored runs of LANREC-97, so a
missing or unreadable state ref refuses before the pull request's checks of LANDCMD-02 on; the
second is the claim check of LANDCMD-10.

- LANDCMD-50: On a first run and a rerun alike, a head branch that is no safe branch name refuses `pull request #<n> head branch '<branch>' is no safe branch name`, exit `2` (E-LANDCMD-50).
- LANDCMD-51: A merged or queued pull request from another repository refuses `pull request #<n> proposes a branch of <repo>; cross-repository pull requests are not classified`, exit `2`, nothing written.
- LANDCMD-52: LANDCMD-50 and LANDCMD-51 refuse after the first read, before LANDCMD-02 (a queued or queue-merged one: after the reads of LANDCMD-69); LANDCMD-50 shows `<branch>` escaped, cut to 200 characters.
- LANDCMD-53: LANDCMD-51 comes before LANDCMD-11 and after LANDCMD-50, and the wait of LANDCMD-69 after both; a first run meets the same sentence at LANDCMD-07 (LAND-12).
- LANDCMD-33: A `--head` that is not 40 hex digits refuses `--head must be the full 40-digit sha`, exit `2`, at the argument parse: before any read, PIN-32, or LANDCMD-01, on a rerun too (E-LANDCMD-33).
- LANDCMD-44: An integer `<n>` below 1 refuses `argument pull_request: <n> is not a positive number`, exit `2`, at the argument parse, before any read.
- LANDCMD-01: Under `storage = "state-ref"`, `aco land <n>` refuses `aco land is a github command; storage = state-ref has no pull requests to land`, exit `2`, before any read.
- LANDCMD-19: `--coordinator-override` without `--role coordinator` refuses (CLAIM-39's sentence), exit `2`, at `aco land`'s own entry -- before any read, so also before a rerun skips the rest of preflight.
- LANDCMD-77: `--record` is checked before any merge or write, a rerun too: LANREC-31 at parse, LANREC-38, 39, 44, 99 after LANDCMD-19, LANREC-98 and the runs' 99 after LANDCMD-50; it writes its record (LANREC-42).
- LANDCMD-31: `--head <reviewed>` refuses `pull request #<n> head is <actual>, not the reviewed <reviewed>; review the new head before landing`, exit `2`, unless the head equals `<reviewed>` (E-LANDCMD-31).
- LANDCMD-32: Without `--head`, `aco land` refuses `aco land needs --head <sha>, the head the reviewers saw: it merges only that state`, exit `2`, before any read, on a rerun too (LANDCMD-18, 76).
- LANDCMD-02: A pull request that is not open refuses `pull request #<n> is not open; it cannot be landed`, exit `2`.
- LANDCMD-74: A draft pull request refuses `pull request #<n> is a draft; mark it ready with gh pr ready <n>`, exit `2`, after LANDCMD-02 and before LANDCMD-43, on the queue path (LANDCMD-60) too (E-LANDCMD-74).
- LANDCMD-43: If `<branch>`'s config has a `gate` key, no `quality / verdict` check refuses `pull request #<n> has no quality / verdict check; <branch> adopts the quality gate (quality/config.toml)`, exit `2`.
- LANDCMD-03: A pull request whose own `mergeable_state` is not `clean` (on the door path, `clean` or `blocked`) refuses `pull request #<n> is not mergeable (<state>)`, exit `2`.
- LANDCMD-45: While an open pull request's `mergeable_state` is `unknown`, `land` waits 3 seconds and reads the readiness again, at most 10 times; the last read is judged (LANDCMD-03), any other state at once.
- LANDCMD-46: A GitHub read before the merge failing unclassified, transiently or malformed refuses `pull request #<n> was not merged: reading <what> failed (<error>); re-run aco land <n> --head <sha>`, exit `2`.
  - a GitHub rate limit is such a transient failure: `<error>` is the sentence of OUT-13
- LANDCMD-49: `was not merged` means this run merged nothing: it also holds when an earlier run merged the pull request and a read of this rerun fails (LANDCMD-18).
- LANDCMD-47: `<what>` is `the pull request`, `its landing preconditions`, `its merge rules` or `its merge queue state`; `<error>` is escaped and cut alone to keep the refusal within 200 characters (E-LANDCMD-46).
- LANDCMD-48: `land` never repeats a failed read itself; a not-found, a permission or an unsupported answer keeps its own text (LANDCMD-43's unreadable or invalid `quality/config.toml` takes LANDCMD-46).
- LANDCMD-04: A pull request exposing no CI checks against its own head commit refuses `pull request #<n> exposes no CI checks; cannot verify green CI`, exit `2`.
- LANDCMD-05: A pull request with one or more checks not yet completed refuses `pull request #<n> has checks still running: <name>, <name>; wait for every check to succeed`, exit `2`.
- LANDCMD-06: Once all checks completed, one neither successful nor skipped refuses `pull request #<n> has non-successful checks: <name> (<conclusion>); land only after every check succeeds`, exit `2`.
- LANDCMD-56: Among the check runs LANDCMD-103 admits, of several with one name only the newest (highest id) counts: a red run a later green one replaced never refuses, a newer red one always does.
- LANDCMD-07: This pull request's own shape decides its classification, exactly as `check <pr>` reads it (LAND-06..13, 32, 91): a shape defect refuses `pull request #<n> <that same defect sentence>`, exit `2`.
- LANDCMD-22: After LANDCMD-07, a head without `<path>` refuses `pull request #<n> removes <path>; aco land cannot release its claim across that change`, exit `2` (E-LANDCMD-22).
- LANDCMD-23: A head changing `storage` or `canonical_remote` in `<path>` refuses `pull request #<n> changes <setting> in <path>; aco land cannot release its claim across that change`, exit `2`.
- LANDCMD-24: A head `<path>` the pin's own validator refuses prints `pull request #<n> carries an invalid <path>: <detail>`, exit `2`.
- LANDCMD-08: A classified work item that is not open refuses `work item #<n> is not open; it cannot be landed`, exit `2`; an issue-less pull request skips this check.
- LANDCMD-103: A check run of a workflow run that a newer run of the same workflow and event on the head superseded never counts, whatever its name; others count, unlisted suites too (LANDCMD-105, E-LANDCMD-103).
- LANDCMD-104: While the newest run of a workflow and event that superseded another is not completed, the landing treats it as one pending check named after its workflow (E-LANDCMD-103).
- LANDCMD-105: A newer run that completed without any check run (cancelled before its first job, a startup failure) supersedes nothing: the older runs' check runs keep counting (E-LANDCMD-103).
- LANDCMD-101: A work item that is a running attempt (BODY-158) refuses `work item #<n> is` and BODY-159's phrase, exit `2`, after LANDCMD-08, before LANDCMD-09; `aco check <pr>` does not judge it.
- LANDCMD-09: The classification's claim, parent and closing rules apply (LAND-14..28, LAND-70..77, LAND-79, LAND-92..97): defects refuse `pull request #<n> <that same defect sentence>`, exit `2`.
- LANDCMD-10: A claim held by another agent or role, no coordinator override, refuses (REL-12's sentence, naming REL-41's `aco handover` route, an item's or a lane's), exit `2`, before the merge.
- LANDCMD-78: After LANDCMD-10 and before LANDCMD-11, a claim storing no run, without `--record`, refuses as LANREC-100, exit `2`; a rerun finding the pull request merged or queued skips it (LANDCMD-18, 69).
- LANDCMD-102: Once preflight passes, before the merge, `aco land` prints CHECK-26's lines on stdout; a run that skips preflight (LANDCMD-18, LANDCMD-69) prints none, and its trailer still counts.
- LANDCMD-11: This checkout must sit on the forge's default branch with nothing uncommitted, or `aco land` refuses `land must run from a clean checkout of the default branch '<branch>'`, exit `2`.
- LANDCMD-25: A checkout without a git identity refuses `land must run from a checkout with a git identity; set user.name and user.email there so its release can commit to the claim state`, exit `2`.
- LANDCMD-20: The forge names `<branch>` even where the canonical remote records no `HEAD`; LANDCMD-11 never reads one.

## Merge, composed by `aco land`

Decided by the head.

- LANDCMD-12: `aco land` merges pinned to the head sha read during preflight, never an unpinned re-read, with the method LANDCMD-27 picks: a merge commit or one squash commit, never a rebase.
- LANDCMD-27: `merge_method` `"merge"`/`"squash"` in `<path>` picks the method; else a squash if GitHub's allowed methods (LANDCMD-39) include one, else a merge commit (E-LANDCMD-27).
- LANDCMD-39: GitHub's allowed methods are `allow_merge_commit`/`allow_squash_merge`/`allow_rebase_merge` (all three where withheld), narrowed by every rule on `<branch>` (LANDCMD-42).
- LANDCMD-42: A `pull_request` rule narrows them to its `allowed_merge_methods` (not at all without that list), a `required_linear_history` rule drops `merge`, and a plan without rulesets narrows nothing.
- LANDCMD-40: A pin non-empty allowed methods exclude refuses `board.toml merge_method <m> is not allowed on <branch>: GitHub allows <list>`, exit `2`, before any write, after LANDCMD-28 (E-LANDCMD-40).
- LANDCMD-41: Rules narrowing the settings to no method, or an unpinned land's to only a rebase, refuse `GitHub allows no merge method aco can use on <branch>`, exit `2`, before any write (E-LANDCMD-41).
- LANDCMD-28: Settings allowing neither refuse `pull request #<n> cannot land: this repository allows neither a merge commit nor a squash merge`, exit `2`, before any write (E-LANDCMD-28).
- LANDCMD-30: Any other `merge_method` refuses `board configuration <path> merge_method must be 'merge' or 'squash'`, exit `2`; a head carrying one refuses as LANDCMD-24.
- LANDCMD-29: The landed commit's title is `Merge pull request #<n>` for a merge commit and `<title> (#<n>)` for a squash commit.
- LANDCMD-13: Its message is the pull request body with its classification line removed, then that classification as the message's last line, nothing after it, for a merge and a squash commit alike (E-LANDCMD-13).
- LANDCMD-34: When that body ends in a trailer paragraph as git's trailer parsing reads it, the classification joins it as its last line, no blank line between, where git then reads both.
- LANDCMD-36: Any other body takes a blank line, then the classification alone as its last paragraph.
- LANDCMD-35: Removing the classification line leaves no run of blank lines where it stood: a paragraph it alone made goes with it, and a whitespace-only line counts as blank.
- LANDCMD-14: A pull request whose head changed since preflight (HTTP 409) refuses the pinned merge with `pull request #<n> changed while it was checked; re-run aco land <n> --head <sha>`, exit `2`.
- LANDCMD-37: A merge GitHub refuses (HTTP 405 other than LANDCMD-71's "Merge already in progress") refuses `GitHub refused the merge of pull request #<n>: <forge message>`, exit `2`; nothing merges (E-LANDCMD-37).
- LANDCMD-71: A merge call with HTTP 5xx or a 405 `Merge already in progress` refuses `pull request #<n> may still be merging (<error>); re-run aco land <n> --head <sha>`, exit `2`, claim kept (E-LANDCMD-71).
- LANDCMD-72: After a 5xx, one read of the pull request comes first: merged at the pinned head, `aco land` goes on as after a merge (LANDCMD-15); open or unreadable, it refuses as LANDCMD-71; a 405 reads nothing.
- LANDCMD-73: LANDCMD-71's `<error>` is escaped and cut alone like LANDCMD-47's; a rerun of a pull request merged in between resumes without a second merge (LANDCMD-18).

## Merge, through the merge queue

Ruled by the operator.

- LANDCMD-59: Where a `merge_queue` rule applies to the pull request's target branch, `aco land` queues it (LANDCMD-61..68) instead of LANDCMD-12; no flag or setting chooses, and it merges nothing directly.
- LANDCMD-60: The preflight and the checkout check run unchanged before any write, the head pin included; the merge method (LANDCMD-27..28, LANDCMD-39..42) is the queue's own and is never read.
- LANDCMD-61: After the checks passed, the body becomes the message LANDCMD-13, LANDCMD-34..36 compose, which the queue squash takes; a body already that message, apart from a trailing newline, is not written.
- LANDCMD-62: A body write that fails or is not verified refuses `pull request #<n> was not queued: writing its landing message failed (<error>); re-run aco land <n> --head <sha>`, exit `2`; nothing is queued.
- LANDCMD-63: `aco land` enqueues once, pinned to the head the preflight read; a pull request whose head moved refuses as LANDCMD-14 with the re-run hint, exit `2`.
- LANDCMD-64: Any other enqueue failure refuses `pull request #<n> was not queued: enqueueing it failed (<error>); re-run aco land <n> --head <sha>`, exit `2`; `aco land` never repeats an enqueue.
- LANDCMD-65: Then `aco land` reads the pull request's queue state every 60 seconds or slower; merged, it runs the steps after the merge (LANDCMD-15..17, LANDCMD-54..58) unchanged, and the claim stays until then.
- LANDCMD-75: A wait that begins with the pull request queued writes `waiting for pull request #<n> in the merge queue` once to stderr; one already merged writes nothing; stdout and exit codes stay.
- LANDCMD-66: An open pull request the queue removed after its last addition or absent twice refuses `pull request #<n> was removed from the merge queue (<reason>); re-run aco land <n> --head <sha>`, exit `2`.
- LANDCMD-67: A pull request closed after such a removal refuses `pull request #<n> was removed from the merge queue and closed (<reason>)`, exit `2`; `<reason>` is GitHub's or `no reason recorded`.
- LANDCMD-68: A queue state read that fails while waiting refuses `reading the merge queue state of pull request #<n> failed (<error>); re-run aco land <n> --head <sha>`, exit `2`, claim kept.
- LANDCMD-69: A rerun reads the queue state before the preflight: queued, it waits (LANDCMD-65) unless LANDCMD-76 refuses, writing nothing; merged, it releases (LANDCMD-18); else it preflights.
- LANDCMD-76: A queued rerun (LANDCMD-69) whose `--head` is not its head refuses `pull request #<n> is queued at head <queued>, not the pinned <pinned>; the queue lands the queued head`, exit `2`.
- LANDCMD-70: LANDCMD-60's preflight follows LANDCMD-69's reads; the branch rules are read once, serving LANDCMD-42 without a queue; a failed read refuses as LANDCMD-46 (`its merge rules`, `its merge queue state`).

## Merge, through the quality door

Ruled by the operator.

The door is `quality merge`, which merges a pull request whose required `quality / verdict` is red after judging the gate itself (quality's `docs/runbooks/merge.md`). `<code>` is its exit status. LANDCMD-91 names the runbook until quality's restore-only mode (its Q1) exists to name instead.

- LANDCMD-79: Where `<branch>`'s config has a `gate` key and every check completed, a pull request whose only unsuccessful checks are `quality / verdict`, alone or with `quality / sonar`, merges through the door.
- LANDCMD-92: No flag chooses between the door and LANDCMD-12; LANDCMD-79's checks alone decide.
- LANDCMD-80: On that path LANDCMD-03 also accepts `blocked` and LANDCMD-06 skips those two checks; every other preflight check runs first.
- LANDCMD-93: On that path no merge method is read (LANDCMD-27..42), a `merge_method` pin in `<path>` included.
- LANDCMD-81: A door path where a `merge_queue` rule applies refuses `pull request #<n> cannot merge through quality merge: <branch> requires the merge queue`, exit `2`, before any write (E-LANDCMD-81).
- LANDCMD-82: After LANDCMD-11, `aco land` runs `quality merge <owner>/<repo>#<n> --head <actual>` once, with no dry run and nothing on stdin.
- LANDCMD-94: The door's stdout and stderr reach the terminal unread, its rows, `error:` and `next:` lines whole.
- LANDCMD-83: A `quality` that cannot start refuses `pull request #<n> was not merged: quality merge could not start (<reason>); install quality, then re-run aco land <n> --head <sha>`, exit `2` (E-LANDCMD-83).
- LANDCMD-84: Open after `<code>` other than `0`, it refuses `pull request #<n> was not merged: quality merge exited <code>; <what to do>` (E-LANDCMD-84), exit `2`, claim kept.
- LANDCMD-85: The pull request is read once after every end of the door, exit `1` included, since quality exits `1` on an error that may follow its merge.
- LANDCMD-95: Open after exit `0`, or unreadable after it, it refuses as LANDCMD-71.
- LANDCMD-96: Unreadable after another exit it refuses `pull request #<n> may still be merging (<error>); quality merge exited <code>; <what to do>`, exit `2` (E-LANDCMD-85); `<what to do>` is LANDCMD-84's.
- LANDCMD-86: Merged at `<actual>` after `<code>` other than `0`, it goes through LANDCMD-15 to LANDCMD-17 and LANDCMD-54 to LANDCMD-58, then refuses as E-LANDCMD-86, exit `2`.
- LANDCMD-97: A step among those that fails refuses with its own LANDCMD-15 line followed by `; quality merge exited <code>; do what its next: lines say, quality_gate first`, as a re-run runs no door (LANDCMD-89).
- LANDCMD-87: The door runs in a session of its own; the first SIGINT or SIGTERM `aco land` receives meanwhile reaches it as one SIGINT, never a second.
- LANDCMD-98: After such a signal the door's lines print as usual and the exit status is `130`, also where a step after the merge fails (LANDCMD-86).
- LANDCMD-100: Where a signal ended the door, `exited <code>` reads `was ended by signal <n>` in LANDCMD-84, LANDCMD-96, LANDCMD-86 and LANDCMD-97.
- LANDCMD-90: A door still running after 1200 seconds gets the one SIGINT unless a signal already sent it, and its process group is killed 60 seconds after that.
- LANDCMD-91: A killed door prints `quality merge was killed after <seconds> s; quality_gate may still be off on <owner>/<repo>; switch it on as quality's docs/runbooks/merge.md, Rollback, says`.
- LANDCMD-99: LANDCMD-91's line goes to stderr, before LANDCMD-85's read.
- LANDCMD-88: The door composes its own message and method, so LANDCMD-13 and LANDCMD-36 hold and LANDCMD-29, LANDCMD-34 and LANDCMD-35 do not; LAND-62 and LAND-64 judge its merge commit.
- LANDCMD-89: A rerun that finds the pull request merged runs no door (LANDCMD-18), whoever merged it.

## After the merge

Decided by the head.

- LANDCMD-15: A failed branch delete, fast-forward, or delegated `release --merged` prints `MERGED pull request #<n> as <sha>; follow-up incomplete: <step> (<error>); re-run aco land <n> --head <sha>`, exit `2`.
- LANDCMD-26: LANDCMD-15's `<error>` is the failed step's own sentence (for `release`, the one `release --merged` would print, without `ERROR: `), display controls escaped as NEXT-37 shows them.
- LANDCMD-21: The fast-forward fetches the canonical remote `<remote>` once per run and moves `<branch>` to `<remote>/<branch>`; the delegated release walks that same ref.
- LANDCMD-16: Deleting the merged branch is idempotent: a forge already reporting it absent is success, not a refusal.
- LANDCMD-17: In this package's own repository, a successful landing's last line is `reinstall: uv tool install --force --from . overnightworks-aco`; any other repository prints nothing after LANDCMD-54's line.
- LANDCMD-18: A rerun skips every preflight check except LANDCMD-50, 51, 11, 19, 25, 33, LANREC-97 and LANREC-99, verifies the trailer as `release --merged` does (LAND-62), and resumes without a second merge.
- LANDCMD-38: A rerun whose delegated release meets REL-47 exits `0` with REL-49's lines, never LANDCMD-15, and no LANDCMD-57, LANDCMD-17 or LANDCMD-54 line follows (see E-LANDCMD-18a).
- LANDCMD-57: After every RELEASED ending, first landing or resumed rerun, `merged: <sha>` (the full 40-hex merge commit) follows the release's lines, before LANDCMD-54's and LANDCMD-17's.
- LANDCMD-54: After a RELEASED ending, a red trunk at the merge's first parent prints `trunk: red at <sha7>: <check> (<conclusion>)` for its first failed check, not skipped or neutral; else nothing (E-LANDCMD-54).
- LANDCMD-55: A trunk check read, or its workflow-run read, that fails after the merge prints `trunk: unreadable at <sha7>: <error>` instead and keeps exit `0`; the merge and release stand.
- LANDCMD-58: LANDCMD-54 counts an Actions check run only when its workflow run was triggered by `push`, every other check and status always, and picks the newest per name after (E-LANDCMD-58a, E-LANDCMD-58b).

Accepted residual: a squash-landed local branch behind or ahead of the pull request's recorded
head is no clean lane on it (REL-42, REL-43), so its worktree still reads `kept -- not merged into
the default branch` on every rerun; it is removed by hand. An adopted lane whose clean tip is
still the claim's `base` is removed on a first run, however far the bot's force-push moved the
pull request's head (REL-61); a rerun with no live claim has no `base` (REL-47).

## Never

- `aco land` never calls `gh pr merge`: a direct merge is a pinned REST call and a queued one a pinned enqueue, never a re-read of the pull request's current head at merge time.
- `aco land` never retries an enqueue, never merges directly where a `merge_queue` rule applies, and never writes the pull request's body before every preflight check passed (LANDCMD-59, LANDCMD-61, LANDCMD-64).
- `aco land` never runs the door before every other preflight check passed, never twice in one run, never sends it SIGTERM or a second SIGINT, and never reads a merge method for it (LANDCMD-79, LANDCMD-80, LANDCMD-82, LANDCMD-87, LANDCMD-90).
- `aco land` never runs `release`'s own close, store transition, `freed`/`next` report, or worktree cleanup a second time; it delegates to the one existing `release --merged` path (`docs/specs/release.spec.md`).
- A step after the merge never re-merges: recovery always resumes from the pull request's own already-merged state, read fresh on every rerun.
- Once merged, the delegated release never reads the pull request's own mutable body for routing: a fixer editing it away afterward changes nothing this pull request already landed (LAND-64).
- `aco land` never writes when any preflight check (LANDCMD-01..11, LANDCMD-22..25, LANDCMD-50..53, LANDCMD-77, LANDCMD-78, LANDCMD-28, LANDCMD-31, LANDCMD-33, LANDCMD-40, LANDCMD-41, LANDCMD-43, LANDCMD-46, LANDCMD-81, LANDCMD-83) refuses.
- `aco land` never takes its storage, canonical remote, forge, or claim store from a head's `<path>`: this checkout's own tracked copy governs, and the head's copy is only checked (LANDCMD-22..24).
- `aco land` never tells the head from its landing agent: both run under the claim's identity (LANDCMD-10), a Claude subagent inherits its session's `CLAUDE_CODE_SESSION_ID`, and Claude Code documents no fact a subagent's commands see that its session's do not. The contract's 'never land yourself' is held outside aco, in marketplace's tooling; LANDCMD-10, LANDCMD-78 and the landing checks of LANREC-99 and LANREC-100 are tripwires for cooperative agents (aco#1064 line 1), and they judge a door landing as they judge any other (LANDCMD-79).

## Examples

`Setup: bare-remote` is `docs/specs/landing-grammar.spec.md`'s own fixture: a
fresh work repository whose `origin` is a local bare repository with `main`
at one commit, a git identity, `origin/HEAD`, and `ACO_AGENT` set to `Ada`,
plus a fixed, deterministic fake `gh`, and the claim storing one run that approves the pull
request's head with risk `normal`, unless an example says otherwise.

### E-LANDCMD-13 — a body ending in a trailer block keeps one trailer paragraph

Setup: bare-remote, fake `gh`, pull request `#57` landed as a merge commit by `aco land 57 --head <sha>`, its body `Fixes it.`, a blank line, `Work-Item: #42`, `Co-Authored-By: A <a@x>`

```console
$ git log -1 --format=%B main
Merge pull request #57

Fixes it.

Co-Authored-By: A <a@x>
Work-Item: #42
$ git log -1 --format=%B main | git interpret-trailers --parse
Co-Authored-By: A <a@x>
Work-Item: #42
```

### E-LANDCMD-33 — a `--head` that is no sha refuses before any read

Setup: bare-remote, fake `gh`

```console
$ aco land 57 --head main
2> ERROR: --head must be the full 40-digit sha
exit 2
```

### E-LANDCMD-31 — a head that moved past the reviewed one refuses before any write

Setup: bare-remote, fake `gh`, pull request `#57` open, its head `1f23527c0ffee0ddba11ab1e5eed5ca1ab1edeed`, `<reviewed>` `9a6383f1c0ffee0ddba11ab1e5eed5ca1ab1e5ed`

```console
$ aco land 57 --head 9a6383f1c0ffee0ddba11ab1e5eed5ca1ab1e5ed
2> ERROR: pull request #57 head is 1f23527c0ffee0ddba11ab1e5eed5ca1ab1edeed, not the reviewed 9a6383f1c0ffee0ddba11ab1e5eed5ca1ab1e5ed; review the new head before landing
exit 2
```

### E-LANDCMD-02 — a closed pull request refuses

Setup: bare-remote, fake `gh`, pull request `#57` closed without merging

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 is not open; it cannot be landed
exit 2
```

### E-LANDCMD-101 — a work item whose attempt still runs refuses before the merge

Setup: bare-remote, fake `gh`, pull request `#57` open and green, naming work item `#12`, whose `aco` block carries an `[attempt]` table without its ending keys

```console
$ aco land 57 --head <sha>
2> ERROR: work item #12 is an attempt without its outcome: record it with aco outcome once it ended; while it runs, its work goes on a child or another item
exit 2
```

Nothing is merged, closed or released and the claim stands. After `aco outcome 12 <outcome> ...` the same command lands the pull request.

### E-LANDCMD-102 — a landing notes its uncovered paths and counts them

Setup: bare-remote, fake `gh`, an active claim on `#72` with scope `README.md`, pull request `#12` on its branch, body `Work-Item: #72\n\nCloses #72`, the branch committing `README.md` and `docs/x.md`, every check green, the lane's runs stored, and issue `#55` held by `Bob (builder)` on `bob/issue-55`, scoped to `docs/x.md`

```console
$ aco land 12 --head <sha>
uncovered: docs/x.md
overlaps issue #55 on docs/x.md
RELEASED issue #72: <claim-id>
freed: none
next: none
worktree: removed
merged: <sha>
exit 0
$ git log -1 --format=%B refs/aco/state | grep '^lane_uncovered'
lane_uncovered: 1
exit 0
```

### E-LANDCMD-103 — a superseded run's cancelled job does not refuse

Setup: bare-remote, fake `gh`, pull request `#12` whose head carries run A of the workflow `ci` (event `pull_request`, a check run `github.job` concluded `cancelled`) and a newer run B of `ci` on the same event (every check `success`, none named `github.job`)

```console
$ aco land 12 --head <sha>
RELEASED issue #72: <claim-id>
freed: none
next: none
worktree: removed
merged: <sha>
exit 0
```

With B queued or in progress, with or without check runs yet and beside a green external status, `aco land` refuses `pull request #12 has checks still running: ci; wait for every check to succeed`, exit `2`, never lands and never names `github.job`; B's own running check `verdict` is named the same way.

With B completed without any check run, beside a green external status, `aco land` refuses `pull request #12 has non-successful checks: github.job (cancelled); land only after every check succeeds`, exit `2`.

### E-LANDCMD-74 — a draft pull request refuses and names the step that readies it

Setup: bare-remote, fake `gh`, pull request `#57` open and a draft, `mergeable_state` `clean`, one completed check `build`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 is a draft; mark it ready with gh pr ready 57
exit 2
```

Nothing is written, merged or enqueued, and `aco land` never marks the pull request ready itself: a draft can be deliberate. The claim stands.

### E-LANDCMD-43 — a pull request without the quality verdict refuses where the default branch adopts the gate

Setup: bare-remote, fake `gh`, default branch `main` holding `quality/config.toml` with a `[gate]` table, pull request `#57` open, `mergeable_state` `blocked`, one completed check `build`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 has no quality / verdict check; main adopts the quality gate (quality/config.toml)
exit 2
```

The adoption read of LANDCMD-43 is one contents read of `quality/config.toml` on `<branch>`, the default branch -- never the pull request head, so a head that deletes the file is still refused and the pull request that adds it is not. Only a readable file decides: HTTP 404 (no file) is not adopted, and HTTP 200 adopts when the text is TOML with a top-level `gate` key (a `[gate]` header or any `[gate.…]` table), whatever the key holds, so a half-written gate table still asks for the verdict. A file holding only `[[root.allow]]` entries, an empty file and a missing file are not adopted, and the pull request lands on its own required checks. An unreadable, invalid-TOML or transient answer refuses as LANDCMD-46 (reading `its landing preconditions` failed), and none of them counts as not adopted; a permission or other error keeps the forge's own text. A check still running defers the refusal, the read runs only after LANDCMD-02 (a not-open pull request never reads it), and a rerun after the merge (LANDCMD-18) never reads it. The refusal stays within the 200-character bound like every other.

### E-LANDCMD-05 — a pull request with a check still running refuses

Setup: bare-remote, fake `gh`, pull request `#57` open, `mergeable_state` `clean`, one check `build` still running

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 has checks still running: build; wait for every check to succeed
exit 2
```

### E-LANDCMD-05a — a name list past three checks is capped

Setup: bare-remote, fake `gh`, pull request `#57` open, `mergeable_state` `clean`, five checks still running: `check-0` through `check-4`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 has checks still running: check-0, check-1, check-2, and 2 more; wait for every check to succeed
exit 2
```

### E-LANDCMD-22 — a head that removes the board configuration refuses before any write

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, its head deleting `.aco/board.toml`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 removes .aco/board.toml; aco land cannot release its claim across that change
exit 2
```

### E-LANDCMD-23 — a head that re-pins the storage refuses before any write

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, its head setting `storage = "state-ref"` in `.aco/board.toml`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 changes storage in .aco/board.toml; aco land cannot release its claim across that change
exit 2
```

### E-LANDCMD-24 — a head carrying an invalid board configuration refuses before any write

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, its head setting `storage = "gitlab"` in `.aco/board.toml`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 carries an invalid .aco/board.toml: board configuration .aco/board.toml storage must be 'github' or 'state-ref'
exit 2
```

### E-LANDCMD-10 — a foreign claim refuses before the merge

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, its own head branch's live claim held by `Grok`, not `Ada`

```console
$ aco land 57 --head <sha>
2> ERROR: only the original claimant may release; take the claim over with `aco handover 42 --from Grok --reason <text>`, or use an explicit coordinator override (holder='Grok (builder)', this session='Ada (builder)')
exit 2
```

### E-LANDCMD-11 — an unclean checkout refuses before any write

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, this checkout on `main` with an uncommitted change

```console
$ aco land 57 --head <sha>
2> ERROR: land must run from a clean checkout of the default branch 'main'
exit 2
```

### E-LANDCMD-25 — a landing clone without a git identity refuses before any write

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, `aco land` running from a second clean clone on `main` with no user.name or user.email

```console
$ aco land 57 --head <sha>
2> ERROR: land must run from a checkout with a git identity; set user.name and user.email there so its release can commit to the claim state
exit 2
```

### E-LANDCMD-28 — a repository allowing neither a merge commit nor a squash refuses before any write

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, no `merge_method` in `<path>`, the repository allowing only rebase merges

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 cannot land: this repository allows neither a merge commit nor a squash merge
exit 2
```

### E-LANDCMD-39 — a ruleset narrowing the settings picks a squash

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, no `merge_method` in `<path>`, the repository's settings allowing all three methods, a ruleset on `main` allowing only squash and rebase

```console
$ aco land 57 --head <sha>
RELEASED issue #42: <claim-id>
freed: none
next: none
merged: <sha>
exit 0
```

`main` gains one squash commit titled `<title> (#57)` (LANDCMD-29), never a merge commit the ruleset forbids.

### E-LANDCMD-27 — an unpinned repository allowing both methods lands one squash commit

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, no `merge_method` in `<path>`, the repository's settings allowing a merge commit and a squash, no ruleset

```console
$ aco land 57 --head <sha>
RELEASED issue #42: <claim-id>
freed: none
next: none
merged: <sha>
exit 0
```

`main` gains one squash commit titled `<title> (#57)` (LANDCMD-29) whose message is as LANDCMD-13 says, never a merge commit.

### E-LANDCMD-40 — a pin the default branch's rules exclude refuses before any write

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, `merge_method = "merge"` in `<path>`, a ruleset on `main` allowing only squash and rebase

```console
$ aco land 57 --head <sha>
2> ERROR: board.toml merge_method merge is not allowed on main: GitHub allows squash, rebase
exit 2
```

### E-LANDCMD-41 — rules leaving no usable method refuse before any write

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, no `merge_method` in `<path>`, the repository's settings allowing only merge commits, a ruleset on `main` allowing only squash and rebase

```console
$ aco land 57 --head <sha>
2> ERROR: GitHub allows no merge method aco can use on main
exit 2
```

### E-LANDCMD-45 — a state GitHub keeps recomputing is waited out, then refused

Setup: bare-remote, fake `gh`, pull request `#57` open, every read of its `mergeable_state` answering `unknown`, one completed check `build`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 is not mergeable (unknown)
exit 2
```

The command re-read the readiness 10 times, 3 seconds apart, before it refused; had the third read answered `clean`, it would have gone on after about 6 seconds, and a `dirty` answer refuses at once (LANDCMD-03).

### E-LANDCMD-46 — a read that fails before the merge says nothing was merged and a re-run helps

Setup: bare-remote, fake `gh`, pull request `#57` open, the fake `gh` answering the readiness read with the error `unexpected end of JSON input`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 was not merged: reading its landing preconditions failed (unexpected end of JSON input); re-run aco land 57 --head <sha>
exit 2
```

`aco land` read nothing again on its own and wrote nothing; the same refusal names `the pull request` for the first read and `its merge rules` for the allowed-method reads.

### E-LANDCMD-50 — a merged pull request from a fork refuses before anything is deleted

Setup: bare-remote, fake `gh`, pull request `#57` already merged, its head `release/1.x` of the repository `stranger/fork`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 proposes a branch of stranger/fork; cross-repository pull requests are not classified
exit 2
```

No branch of this repository is deleted, the checkout stays where it was and no claim is released. An unsafe head name such as `main#x` refuses `pull request #57 head branch 'main#x' is no safe branch name` the same way, on a first run too.

### E-LANDCMD-14 — the pull request changed since preflight refuses the merge

Setup: bare-remote, fake `gh`, pull request `#57` open and green during preflight, its head moved before the pinned merge request lands

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 changed while it was checked; re-run aco land 57 --head <sha>
exit 2
```

### E-LANDCMD-37 — a merge GitHub refuses names the forge's own reason

Setup: bare-remote, fake `gh`, pull request `#57` open and green during preflight, the pinned merge request answered `Repository rule violations found (HTTP 405)`

```console
$ aco land 57 --head <sha>
2> ERROR: GitHub refused the merge of pull request #57: gh: Repository rule violations found (HTTP 405)
exit 2
```

### E-LANDCMD-71 — a merge that may still be running says a re-run helps

Setup: bare-remote, fake `gh`, pull request `#57` open and green during preflight, the pinned merge request answered `gh: Server Error (HTTP 502)`, the following read finding the pull request still open

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 may still be merging (gh: Server Error (HTTP 502)); re-run aco land 57 --head <sha>
exit 2
```

The claim stands and nothing else was written. Had the read found the pull request merged at the pinned head, the command would have gone on to the steps after the merge (LANDCMD-15) with no refusal; the answer `Merge already in progress (HTTP 405)` refuses the same way without that read.

### E-LANDCMD-15 — a failed post-merge step names its own recovery line

Setup: bare-remote, fake `gh`, pull request `#57` merges cleanly, the delegated `release --merged` path then fails

```console
$ aco land 57 --head <sha>
2> ERROR: MERGED pull request #57 as <sha>; follow-up incomplete: release (forge unreachable); re-run aco land 57 --head <sha>
exit 2
```

### E-LANDCMD-18 — a rerun resumes without a second merge

Setup: bare-remote, fake `gh`, pull request `#57` already merged (LANDCMD-15's own scenario, resumed)

```console
$ aco land 57 --head <sha>
RELEASED issue #42: <claim-id>
freed: none
next: none
merged: <sha>
exit 0
```

### E-LANDCMD-54 — a red trunk is named after the release

Setup: bare-remote, fake `gh`, the default branch's tip `9b09880` before the merge has the check
`quality / verdict` concluded `failure`

```console
$ aco land 57 --head <sha>
RELEASED issue #42: <claim-id>
freed: none
next: none
worktree: removed
merged: <sha>
trunk: red at 9b09880: quality / verdict (failure)
exit 0
```

### E-LANDCMD-58a — a manual run's refusal is not a red trunk

Setup: bare-remote, fake `gh`, the default branch's tip `fc934d8` before the merge has the check
`Gate` concluded `failure` from a `workflow_dispatch` run and the check `CI` concluded `success`
from a `push` run

```console
$ aco land 57 --head <sha>
RELEASED issue #42: <claim-id>
freed: none
next: none
worktree: removed
merged: <sha>
exit 0
```

### E-LANDCMD-58b — a manual run's skipped job does not hide the push run's job

Setup: bare-remote, fake `gh`, the default branch's tip `127f26c` before the merge has the check
`Image` concluded `success` from a `push` run and, newer, the check `Image` concluded `skipped`
from a `workflow_dispatch` run

```console
$ aco land 57 --head <sha>
RELEASED issue #42: <claim-id>
freed: none
next: none
worktree: removed
merged: <sha>
exit 0
```

### E-LANDCMD-18a — a rerun after a completed release finishes

Setup: bare-remote, fake `gh`, pull request `#57` from `ada/issue-42` merged and released by an
earlier `aco land 57 --head <sha>` from this landing clone, which holds no worktree and no local `ada/issue-42`;
the lane worktree lives in the original checkout

```console
$ aco land 57 --head <sha>
LANDED pull request #57 already; nothing left to release
exit 0
```

No `worktree:` line: this checkout has no local branch of the lane, so it has no cleanup to report
(REL-65). With the branch here but no linked worktree, the rerun prints REL-30's `worktree: kept --
no linked worktree ...` line naming the `aco release` line to run in the checkout that holds it.

### E-LANDCMD-65 — a queued landing waits for the queue and releases

Setup: bare-remote, fake `gh`, pull request `#57` open, mergeable, every check green, a `merge_queue` rule on `main`, the queue merging it on its second read

```console
$ aco land 57 --head <sha>
2> waiting for pull request #57 in the merge queue
RELEASED issue #42: <claim-id>
freed: none
next: none
merged: <sha>
exit 0
```

The pull request's body was written once (LANDCMD-61), it was enqueued once pinned to the head the preflight read (LANDCMD-63), and the two reads were at least 60 seconds apart; no direct merge was requested.

### E-LANDCMD-62 — a body the forge does not take queues nothing

Setup: bare-remote, fake `gh`, as E-LANDCMD-65, the forge refusing the body write with `update item body failed`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 was not queued: writing its landing message failed (update item body failed); re-run aco land 57 --head <sha>
exit 2
```

### E-LANDCMD-64 — an enqueue GitHub refuses is not repeated

Setup: bare-remote, fake `gh`, as E-LANDCMD-65, the enqueue answered `HTTP 502`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 was not queued: enqueueing it failed (HTTP 502); re-run aco land 57 --head <sha>
exit 2
```

### E-LANDCMD-66 — a pull request the queue removed is refused with GitHub's reason

Setup: bare-remote, fake `gh`, as E-LANDCMD-65, the queue removing the entry for `failed_checks` while the pull request stays open

```console
$ aco land 57 --head <sha>
2> waiting for pull request #57 in the merge queue
2> ERROR: pull request #57 was removed from the merge queue (failed_checks); re-run aco land 57 --head <sha>
exit 2
```

The claim stands; the re-run starts at the preflight (LANDCMD-69). Where GitHub records no reason, two reads in a row without an entry refuse the same way with `(no reason recorded)`.

### E-LANDCMD-67 — a pull request removed and closed is refused

Setup: bare-remote, fake `gh`, as E-LANDCMD-65, the queue removing the entry for `failed_checks` and the pull request closed

```console
$ aco land 57 --head <sha>
2> waiting for pull request #57 in the merge queue
2> ERROR: pull request #57 was removed from the merge queue and closed (failed_checks)
exit 2
```

### E-LANDCMD-68 — a queue read that fails while waiting keeps the claim

Setup: bare-remote, fake `gh`, as E-LANDCMD-65, the second queue state read answered `HTTP 502`

```console
$ aco land 57 --head <sha>
2> waiting for pull request #57 in the merge queue
2> ERROR: reading the merge queue state of pull request #57 failed (HTTP 502); re-run aco land 57 --head <sha>
exit 2
```

### E-LANDCMD-69 — a rerun finds the pull request queued and waits again

Setup: bare-remote, fake `gh`, pull request `#57` already queued with its body holding the composed message, a `merge_queue` rule on `main`, the pull request not mergeable (`dirty`), the queue merging it on its next read

```console
$ aco land 57 --head <sha>
2> waiting for pull request #57 in the merge queue
RELEASED issue #42: <claim-id>
freed: none
next: none
merged: <sha>
exit 0
```

Nothing was written or enqueued, and the preflight did not run: its `dirty` refusal (LANDCMD-03) never showed.

### E-LANDCMD-79 — a pull request whose only red check is the verdict merges through the door

Setup: bare-remote, fake `gh`, default branch `main` holding `quality/config.toml` with a `[gate]` table, pull request `#57` open, `mergeable_state` `blocked`, `build` green and `quality / verdict` red, a `quality` that merges it and exits `0`

```console
$ aco land 57 --head <sha>
<the rows quality merge prints, whole>
RELEASED issue #42: <claim-id>
freed: none
next: none
merged: <sha>
exit 0
```

Every other preflight check ran before the door, the lane-record checks included, and `quality merge <owner>/<repo>#57 --head <actual>` ran once; no direct merge was requested and no merge method was read.

### E-LANDCMD-81 — the door refuses a branch that requires the merge queue

Setup: bare-remote, fake `gh`, as E-LANDCMD-79, a `merge_queue` rule on `main`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 cannot merge through quality merge: main requires the merge queue
exit 2
```

### E-LANDCMD-83 — a missing quality merges nothing

Setup: bare-remote, fake `gh`, as E-LANDCMD-79, no `quality` on `PATH`

```console
$ aco land 57 --head <sha>
2> ERROR: pull request #57 was not merged: quality merge could not start (quality is not on PATH); install quality, then re-run aco land 57 --head <sha>
exit 2
```

### E-LANDCMD-84 — a door that refused leaves the pull request open and the re-run to aco land

Setup: bare-remote, fake `gh`, as E-LANDCMD-79, a `quality` that prints its rows and `next:` lines and exits `1` with nothing merged

```console
$ aco land 57 --head <sha>
<the rows and lines quality merge prints, whole>
2> ERROR: pull request #57 was not merged: quality merge exited 1; do what its next: lines say, quality_gate first, then re-run aco land 57 --head <sha>, not quality merge
exit 2
```

The claim stands. A gate pinning a release of quality before v0.29.0 makes quality refuse `--head` with exit `2`, which ends the same way until the pin moves.

### E-LANDCMD-85 — a door that failed and a pull request that cannot be read name the gate

Setup: bare-remote, fake `gh`, as E-LANDCMD-79, a `quality` that exits `1` and a forge that answers the read of the pull request with HTTP 502

```console
$ aco land 57 --head <sha>
<the rows and lines quality merge prints, whole>
2> ERROR: pull request #57 may still be merging (HTTP 502); quality merge exited 1; do what its next: lines say, quality_gate first, then re-run aco land 57 --head <sha>, not quality merge
exit 2
```

### E-LANDCMD-86 — a door that failed after its merge releases the lane, then says so

Setup: bare-remote, fake `gh`, as E-LANDCMD-79, a `quality` that merges the pull request and then exits `1` on an unhandled error

```console
$ aco land 57 --head <sha>
<the rows and lines quality merge prints, whole>
RELEASED issue #42: <claim-id>
freed: none
next: none
merged: <sha>
2> ERROR: pull request #57 merged through quality merge, which exited 1; do what its next: lines say, quality_gate first
exit 2
```

### E-LANDCMD-87 — a signal reaches the door once and the exit status is 130

Setup: bare-remote, fake `gh`, as E-LANDCMD-79, `aco land` sent SIGINT and then SIGTERM while a `quality` that restores the gate on SIGINT runs and exits `1` with nothing merged

```console
$ aco land 57 --head <sha>
<the rows and lines quality merge prints, whole>
2> ERROR: pull request #57 was not merged: quality merge exited 1; do what its next: lines say, quality_gate first, then re-run aco land 57 --head <sha>, not quality merge
exit 130
```

The door received exactly one SIGINT and no SIGTERM.

### E-LANDCMD-91 — a door the cap killed names the way to switch the gate on

Setup: bare-remote, fake `gh`, as E-LANDCMD-79, a `quality` that ignores SIGINT and runs on

```console
$ aco land 57 --head <sha>
2> quality merge was killed after 1260 s; quality_gate may still be off on <owner>/<repo>; switch it on as quality's docs/runbooks/merge.md, Rollback, says
2> ERROR: pull request #57 was not merged: quality merge was ended by signal 9; do what its next: lines say, quality_gate first, then re-run aco land 57 --head <sha>, not quality merge
exit 2
```
