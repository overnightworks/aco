# Lane record

Every lane that releases its claim, landed or abandoned, leaves one record of how
it went: trailers on the release commit of `refs/aco/state`, so a later reader can
compare process experiments. This file owns those trailer keys and values, the
lane record file their routing figures are read from (LANREC-30..LANREC-46), the runs a lane
stores with its claim, what `aco lane-record show` prints of them and the record a release
computes from them (LANREC-52..LANREC-103), the `Routing:` line grammar they are read from where
neither a file nor stored runs are given, and what a figure that cannot be computed does. `docs/specs/release.spec.md` owns the release itself,
`docs/specs/land.spec.md` the landing, `docs/specs/storage-pin.spec.md` the `production_paths` key
(PIN-54..PIN-56), and `docs/specs/ref-store-cas.spec.md` the trailers every transition carries
(CAS-06). `<routing line>` is the one `Routing:` line of LANREC-16, read from the merge
commit's message (a landed lane) or the `--abandoned` reason (an abandoned one). `<file>` is
a lane record file, `<defect>` the first thing wrong with it, `<full>` the 40-digit sha its
last verdict judged and `<reviewed>` the `--head` value of `aco land`.

## Behavior table

| state \ trigger | landed lane (`--merged`) | abandoned lane (`--abandoned`) |
|---|---|---|
| a claim released | LANREC-01, LANREC-06 | LANREC-01, LANREC-06 |
| nothing left to release (REL-47) | LANREC-02 | — |
| the merge commit | LANREC-07 | — |
| wall time | LANREC-08 | LANREC-08 |
| production size | LANREC-09, LANREC-10, LANREC-25 | — |
| uncovered paths | LANREC-112, LANREC-113 | LANREC-113 |
| item size class | LANREC-28 | — |
| the routing line, without `--record` or stored runs | LANREC-13..LANREC-15 | LANREC-13, LANREC-14 |
| the routing fields | LANREC-11, LANREC-12, LANREC-17..LANREC-20, LANREC-23, LANREC-24, LANREC-26, LANREC-27 | LANREC-11, LANREC-12, LANREC-17..LANREC-20, LANREC-23, LANREC-24, LANREC-26, LANREC-27 |
| `aco lane-record check <file>` | LANREC-30..LANREC-37, LANREC-45, LANREC-46, LANREC-48, LANREC-104, LANREC-105, LANREC-107 | LANREC-30..LANREC-37, LANREC-45, LANREC-46, LANREC-48, LANREC-104, LANREC-105, LANREC-107 |
| `--record <file>` | LANREC-31, LANREC-38..LANREC-40, LANREC-42..LANREC-46, LANREC-49, LANREC-50, LANREC-99, LANREC-107, LANREC-108 | LANREC-31, LANREC-41..LANREC-43, LANREC-45, LANREC-46, LANREC-49, LANREC-50, LANREC-107, LANREC-108 |
| `aco lane-record begin <claim> --run <run>` | LANREC-52..LANREC-54, LANREC-58..LANREC-60, LANREC-62..LANREC-65, LANREC-68..LANREC-70, LANREC-89, LANREC-106, LANREC-115 | LANREC-52..LANREC-54, LANREC-58..LANREC-60, LANREC-62..LANREC-65, LANREC-68..LANREC-70, LANREC-89, LANREC-106, LANREC-115 |
| `aco lane-record add <claim> <file> --run <run>` | LANREC-31, LANREC-49, LANREC-55..LANREC-60, LANREC-62, LANREC-63, LANREC-66, LANREC-68..LANREC-70, LANREC-89, LANREC-106, LANREC-107, LANREC-115..LANREC-118 | LANREC-31, LANREC-49, LANREC-55..LANREC-60, LANREC-62, LANREC-63, LANREC-66, LANREC-68..LANREC-70, LANREC-89, LANREC-106, LANREC-107, LANREC-115..LANREC-118 |
| `aco lane-record show <claim>` | LANREC-71..LANREC-89, LANREC-106, LANREC-110 | LANREC-71..LANREC-89, LANREC-106, LANREC-110 |
| stored runs and a handover, a rescope, a release or a landing | LANREC-61, LANREC-67 | LANREC-61, LANREC-67 |
| a release of a claim with stored runs | LANREC-90..LANREC-96, LANREC-108, LANREC-109 | LANREC-90..LANREC-96, LANREC-108, LANREC-109 |
| a landing of a claim with stored runs | LANREC-97..LANREC-99, LANREC-103 | — |
| a landing of a claim with neither stored runs nor `--record` | LANREC-100..LANREC-102 | — |
| a figure read back from a release commit | LANREC-51, LANREC-111, LANREC-114 | LANREC-51, LANREC-111, LANREC-114 |
| a figure that cannot be computed | LANREC-21 | LANREC-21 |
| a malformed `production_paths` | LANREC-22 | LANREC-22 |

## The record

Ruled by the operator.

- LANREC-01: A release that releases a claim, `--merged` or `--abandoned`, under either storage, writes one record as trailers of its own release commit, after CAS-06's trailers.
- LANREC-02: A release with nothing left to release (REL-47) writes no commit and so no record.
- LANREC-03: The record is computed once, before the release commit is pushed: a push repeated after a lost race carries the same record.
- LANREC-04: A trailer line is `<key>: <value>`. A figure that cannot be computed has no line: a missing line means unknown, and `0` is written only for a measured zero.
- LANREC-05: A value is a validated token: an outcome, a sha, a model or effort name, a size class, a sample, `yes`, `no`, a whole number or a tag. A finding, a reason or other free text never reaches a trailer.
- LANREC-06: `lane_outcome` is `landed` for `--merged` and `abandoned` for `--abandoned`; every record carries it.
- LANREC-07: `lane_merge` is the 40-character sha of the merge commit the lane landed as: the forge's recorded one under `github` storage, the resolved trunk commit under `state-ref`. An abandoned lane has none.
- LANREC-08: `lane_wall_seconds` is the whole seconds from the state-ref commit that added the claim (adopted: its adoption) to the merge commit's committer date, or the release commit's if abandoned.
- LANREC-09: `lane_files`, `lane_added` and `lane_deleted` count the files and lines the merge commit changes against its first parent under `production_paths`, outside `dependency_paths`.
- LANREC-10: A renamed file counts once, with only its changed lines; a binary file counts as one file, no lines. Without `production_paths`, with an unreadable diff or an abandoned lane, the three have no line.
- LANREC-112: `lane_uncovered` counts the paths the merge commit changes against its first parent, a rename's two paths apart, left uncovered by LAND-88 under the `lane_shared` its first parent commits.
- LANREC-113: `lane_uncovered` stands after `lane_deleted`'s place, `0` when none; an abandoned lane, no merge commit, an unreadable diff or first parent's board configuration or defective `lane_shared` has none.
- LANREC-114: A reader reads `lane_uncovered` as `lane_files`, a whole number without cap, a missing, repeated or malformed line unknown; an unknown `lane_` key is skipped across aco versions.
- LANREC-11: `lane_build`, `lane_fix`, `lane_review`, `lane_test`, `lane_gate` and `lane_land` hold the `<model>/<effort>` or `none` that stage names in the routing line, one trailer for each stage that parses.
- LANREC-12: `lane_fix_rounds` holds the routing line's fix rounds, `lane_blocking` its count of blocking findings, `lane_experiment` its experiment tag; each has a line only when it parses.
- LANREC-28: `lane_size` is `S`, `M` or `L`: the item's top-level `size` from the read the release already makes; an unsized item, an abandoned lane or a release without an issue has no line.
- LANREC-29: A reader tells a lane's issue from its release commit's subject `release issue <n>`; a lane release and any other transition name none.

## The routing line

Ruled by the operator.

The routing line is the form below; `<model>` and `<effort>` name a stage's model and effort,
and the bracketed part comes from the third fix round on. The line `Experiment: <tag>.`
may stand anywhere after the stages and before `Blocking:`.

```text
Routing: build <model>/<effort>|none; fix <model>/<effort>|none; review <model>/<effort>; test <model>/<effort>|none; gate <model>/<effort>|none; land <model>/<effort>. Fix rounds: <n>[, hard: <why>]. Experiment: <tag>. Blocking: <finding> → <stage>; …|none
```

- LANREC-13: Without stored runs, a landed lane's routing line is read from its merge commit's message, never from the pull request's body, which stays editable after the merge (LAND-64).
- LANREC-14: Without stored runs, a message or reason with no `Routing:` line, or with more than one, records no routing figure; so does a merge made outside `aco land` that lost the line.
- LANREC-15: Without stored runs, an abandoned lane's routing line is read from its `--abandoned` reason, which the reason's bound (REL-02) already keeps to one line.
- LANREC-16: The routing line is one line that starts `Routing: `; the stages `build`, `fix`, `review`, `test`, `gate` and `land` follow in that order, each as `<name> <model>/<effort>`, separated by `; `.
- LANREC-17: `<model>` is lowercase letters, digits, `.` and `-`, `<effort>` lowercase letters, digits and `-`; all but `review` and `land` may be `none`. A stage that does not fit has no trailer.
- LANREC-18: `Fix rounds: <n>` takes `<n>` of one to three digits; any other value records no rounds. The text after `, hard:` is never read.
- LANREC-19: `Blocking:` is `none` (count `0`) or findings split by `; `, each ending one `→ <stage>`. `<n>× <text> → <stage>`, `<n>` 1 to 999, counts `<n>`; any other finding one; `0×` or no arrow: unknown.
- LANREC-20: `Experiment: <tag>` takes `<tag>` of lowercase letters, digits and `-`, one to 40 characters, as a sentence of its own; any other value records no tag.
- LANREC-23: A doubled `Fix rounds:`, `Experiment:` or `Blocking:` sentence, `Blocking: none` plus more, or stages out of LANREC-16's order record that field as unknown; the others still read.
- LANREC-24: The word after a finding's `→` is never checked against the six stages: `ci`, `head` and any other word count the finding, because the line's writer owns the destinations.
- LANREC-25: `production_paths = []` is the key left unset: the three size figures have no line (LANREC-10), never a measured zero.
- LANREC-26: Stages out of LANREC-16's order leave all six stage fields unknown, those standing in order included; `Fix rounds:`, `Blocking:` and `Experiment:` still record.
- LANREC-27: A `×` counts only when a space follows it: `3×3 matrix → ci` is one finding.

## The lane record file

Decided by the head.

The lane record file is the JSON file a lane hands `aco land` or `aco release` with
`--record`: counts, model names, tags and shas, never a finding's text (LANREC-05). A file larger than 1048576 bytes `cannot be read` (LANREC-31).

- LANREC-30: `aco lane-record check <file>` reads the file alone, writes nothing, needs no checkout, and prints `lane record <file> is valid`, exit `0`.
- LANREC-31: A file `check`, `land` or `release` cannot use refuses `lane record <file> is invalid: <defect>`, exit `2`: `cannot be read (<reason>)`, `not valid JSON`, LANREC-32..37, 46, 48, 104 (E-LANREC-03).
- LANREC-32: The file is one JSON object of `version`, `stages`, `fix_rounds`, `blocking`, `verdicts` and the optional `risk`, `misses`, `experiment`, `sample`, `recut`; an extra, missing or doubled key refuses.
- LANREC-33: `version` is judged first: `1` passes; a whole number of up to 20 digits refuses `version <n> is unknown; this aco reads version 1`, any other `version must be the whole number 1`.
- LANREC-34: `stages` names `build`, `fix`, `review`, `test`, `gate` and `land`, each `<model>/<effort>` as LANREC-17 reads it, or `none` but for `review` and `land`; `land` is the model dispatched.
- LANREC-104: A stage value that does not fit refuses `stage <stage> must be <model>/<effort> or none` where LANREC-34 allows `none`, else `stage <stage> must be <model>/<effort>` (E-LANREC-23).
- LANREC-105: `none` for `build` means no agent built the lane, as for `fix`: a pull request a bot or a person outside the fleet built is adopted with `"build": "none"` and writes `lane_build: none`.
- LANREC-35: `fix_rounds` and `blocking` each hold a whole number from `0` to `999` for each finding stage `review`, `gate`, `ci` and `test`; a finding a stand-in raised counts under `gate`.
- LANREC-47 (retired).
- LANREC-36: `verdicts` lists each review and gate verdict, oldest first, as `stage` (`review` or `gate`), `verdict` (`approve` or `revise`) and the full commit `sha` it judged; the list may be empty.
- LANREC-37: `experiment`, optional, is a tag as LANREC-20 reads one; `risk`, optional, is the lane's risk class, `material` or `normal`, else refused `risk must be material or normal`; no value holds whitespace.
- LANREC-48: `misses`, optional, holds a whole number from `0` to `999` for each finding stage: how many of its blocking findings the head contract's Misses rule counts, its exclusions applied by the writer.
- LANREC-38: `aco land <n> --head <reviewed> --record <file>` refuses `the lane record's last verdict judged <full>, not the reviewed <reviewed>`, exit `2`, unless `<full>` equals `<reviewed>`.
- LANREC-39: A record that states no verdict refuses `the lane record states no review or gate verdict, so it judged no head to land`, exit `2`.
- LANREC-40: LANREC-31 at parse; LANREC-38, 39, 44, 99 after board.toml; LANREC-97, 98, 99 after LANDCMD-50; LANREC-100 after LANDCMD-10; all before any merge or write, a rerun too but LANREC-100 (E-LANREC-04).
- LANREC-41: Without stored runs, `aco release --abandoned <reason> --record <file>` writes the file's record; `--merged` refuses `--record applies to --abandoned only`, exit `2`; neither, REL-01 (E-LANREC-05).
- LANREC-42: With `--record` and without stored runs, LANREC-11 and LANREC-12 hold the file's figures, `lane_fix_rounds` and `lane_blocking` summed over the finding stages; no routing line is read.
- LANREC-43: A file also writes `lane_risk`, then `lane_fix_rounds_<stage>` and `lane_blocking_<stage>` for `review`, `gate`, `ci` and `test`, each a whole number; an omitted `risk` has no line.
- LANREC-44: `aco land` also refuses a last verdict of `revise`: `the lane record's last verdict is revise at <stage>, not approve`, exit `2`; `release --abandoned` takes any last verdict (E-LANREC-08).
- LANREC-45: A refusal line holds 200 characters: a `<file>` that does not fit loses the front of its directory (`…/`) while the file name and `<defect>` stay whole, so only those two can pass 200 (E-LANREC-10).
- LANREC-46: A file that starts with a UTF-8 byte order mark refuses the defect `begins with a UTF-8 byte order mark; save it without one` (E-LANREC-09).
- LANREC-50: A file that states `misses` also writes `lane_misses_<stage>` for `review`, `gate`, `ci` and `test` after the `lane_blocking_<stage>` lines; a file without it and a lane without file or runs has none.
- LANREC-51: A reader reads `lane_risk` and each `lane_fix_rounds_`, `lane_blocking_`, `lane_misses_` line by stage; a missing, repeated or malformed line, a count above `999` or a non-tag risk is unknown alone.
- LANREC-107: `sample`, optional, is `taken`, `skipped` or `none`, else LANREC-31 refuses `sample must be taken, skipped or none`; `recut`, optional, is `true` or `false`, else `recut must be true or false`.
- LANREC-108: A file that states them writes `lane_sample: <value>` and `lane_recut: yes` or `no` after the `lane_misses_<stage>` lines, as do stored runs (LANREC-109); an omitted or unknown key has no line.
- LANREC-111: A reader reads `lane_sample` and `lane_recut` as LANREC-51 reads its keys: a missing, repeated or malformed line, or a value LANREC-108 never writes, is unknown alone.

A fix round counts under the stage whose report raised the blocking findings it fixes; one fixing only folded follow-ups, under the stage that raised them, the first of `review`, `gate`, `ci`, `test`. That rule and the writer's part of LANREC-48 (Misses and its exclusions) bind the lane writer: `aco` cannot check them, so their proof is `plugins/atelier/lane/record.js` in overnightworks/marketplace, and the figures stay unknown until it writes them.

`sample` is `taken` when the lane's final gate ran as the sample or as the re-check an earlier run owed, `skipped` when the sampled look gave no verdict, `none` when no look was due. `recut` is `true` only on the first lane that does the work of a re-cut or of a redone landing that followed the item's plan review (a landing redone through a new fix item included; where the claim continues through the re-cut, its first run after it), so each event counts once; the two kinds are deliberately one value. Both bind the lane writer: `aco` cannot check them, so their proof is `plugins/atelier/lane/record.js` and the `aco` skill's hand-written record in overnightworks/marketplace, and the figures stay unknown until they write them.

## Stored runs

Decided by the head.

A stored run is one span of a lane's stages, begun and added once; one workflow run may store several in sequence, and a lane may span several workflow runs. `aco lane-record begin` marks a run and `aco lane-record add` stores its record, both under the claim's id: the claim's runs file `runs/<claim-id>.json` of `refs/aco/state` (CAS-27, CAS-28), one file per live claim that has runs, which no command but these, `aco lane-record show` and a release reads. `<run>` is a run id, `<tip>` a full 40-digit commit sha, `<label>` the item as its storage names it (`#42`, `aco-xxxxxx`) or `lane <branch>`, and `<stage>` one of `build`, `review`, `fix`, `test`, `gate`. `<handover>` is the `aco handover` line of REL-41, by item or `--branch` for a lane claim, and `<claim>` names the claim a command works on: an `<item>`, or `--branch <branch>` for an issue-less or adopted lane; an `add` takes the item, if any, before its `<file>`.
- LANREC-52: `aco lane-record begin <claim> --run <run> [--start-tip <tip>] [--json]` adds a begun entry and prints `BEGAN run <run> of <label>` (E-LANREC-12, E-LANREC-24).
- LANREC-63: Another session refuses `only the holder may begin a run of <label>; take the claim over with <handover> (holder='…', this session='…')`, `add a run to` for an add (E-LANREC-13).
- LANREC-68: A begin or an add for an unclaimed item, or for a `--branch` without a live lane claim (an issue claim's branch included), refuses with REL-09's sentence, exit `2` (E-LANREC-25).
- LANREC-106: A begin, an add or a show naming both an item and `--branch`, or neither, refuses `name either an item or --branch, not both and not neither`, exit `2`, before any read (E-LANREC-25).
- LANREC-53: The same run id and start tip prints `ALREADY BEGUN run <run> of <label>` and changes nothing; another refuses `run <run> of <label> was begun with start tip <tip>, not <tip>`, `none` if missing.
- LANREC-64: A begin of a run already added refuses `run <run> of <label> was added already; it cannot be begun again`, exit `2`.
- LANREC-54: An entry stores whether it follows, judged at its begin and by LANREC-116: the first entry when it has no start tip, a later one when the run before it ended at its start tip or an ancestor.
- LANREC-116: An add judges the entry begun right after the added run again while it does not follow: it follows when the added end tip is its start tip or an ancestor (LANREC-54), in the add's own commit.
- LANREC-117: An entry that does not follow for another reason, and a run begun and never added, stay as they are.
- LANREC-118: A hand step between two runs is stored as its own begin and add (LANREC-52, LANREC-55).
- LANREC-65: A start tip or end tip git cannot read, a first entry with a start tip and an earlier entry without an end tip do not follow.
- LANREC-55: `aco lane-record add <claim> <file> --run <run> --end-tip <tip> --ran <stage>... [--json]` stores the file's record on that run and prints `ADDED run <run> to <label>: <n> stored`.
- LANREC-66: An add judges the file as `aco lane-record check` does (LANREC-31); a `--ran` stage whose slot in the file is `none` refuses `the record's stage <stage> is none, which --ran contradicts`.
- LANREC-49: A run whose misses at a stage exceed its blocking refuses `misses.<stage> exceeds blocking.<stage>`, storing nothing: `--record` judges its file, an add the sums of LANREC-81 (E-LANREC-11).
- LANREC-56: The same entry again prints `ALREADY ADDED run <run> to <label>: <n> stored` and changes nothing; another entry under an added run id refuses `run <run> of <label> has another entry stored already`.
- LANREC-57: An add for a run that was not begun refuses `run <run> of <label> was not begun; run aco lane-record begin first`, exit `2` (E-LANREC-14).
- LANREC-58: A `<run>` is 1 to 128 characters of the claim id's grammar, a `<tip>` 40 lowercase hexadecimal digits, `--ran` given once, naming one or more of the five stages once each; a breach is a usage refusal.
- LANREC-59: A write that finds the stored runs changed since the command read them refuses `the stored runs of <label> were written since this command read them; run the same command again`.
- LANREC-60: A begin or add lands one commit, `lane-record issue <n>` or `lane-record lane <branch>`, with CAS-06's trailers (intent `lane_record`), `run: <run>` and no `lane_` trailer, so no stats lane.
- LANREC-69: With `--json` the successes report `begun`, `already_begun`, `added`, `already_added` or `shown`, and carry the claim's `branch` beside `item`, which is `null` for a lane.
- LANREC-70: A begin or an add without an agent identity in the environment refuses as every writing command does, before it reads anything.
- LANREC-61: Stored runs survive `aco handover` (the new holder may begin and add, the previous holder's add refuses as a non-holder's) and `aco rescope`.
- LANREC-67: A release and a landing remove the claim's runs file in the release's own commit; a re-claimed item starts empty.
- LANREC-62: A stored runs file that is not exactly the stored shape refuses `the stored runs of <label> cannot be used: <defect>` and writes nothing.

The runs file is `{"version": 1, "runs": [...]}` in begin order; an entry holds the run id, its start tip or `null`, whether it follows (judged again when the run before it is added late) and, once added, its end tip, the stages that ran and the record exactly as the file stated it. A run that worked without a begin is invisible, and commits made by hand between two runs belong to no run's figures unless the hand step is stored as its own begin and add.

## Showing a lane

Decided by the head.

A lane's stored runs make a sequence in begin order, which `aco lane-record show` judges and sums; a run that was lost counts as unknown, never as zero.

- LANREC-71: `aco lane-record show <claim> [--json]` prints the runs stored with the live claim, whether the lane is complete and the computed record (E-LANREC-15, E-LANREC-16).
- LANREC-72: Any session may call `show`, which needs no more identity than every command does and writes nothing.
- LANREC-73: The text is one line per run, `run <run> of <label>: start <tip>|none, end <tip>, ran <stage>..., follows|does not follow`; a run not added has `no record` for `end <tip>, ran <stage>...`.
- LANREC-74: A run's line is followed by its indented `record <compact JSON>` line, then `lane <label>: complete|incomplete` (a label that begins `lane` is printed as is) and the computed record, indented.
- LANREC-75: Before each entry that does not follow stands one lost run, and an entry without a record is one.
- LANREC-76: The lane is complete when no run is lost, judged when `show` runs: a run that shows after its own begin sees an incomplete lane.
- LANREC-77: `stages.build` is the choice in the record of the first run that is lost or ran `build`; a lost run gives unknown, and where no run ran it LANREC-79 holds.
- LANREC-78: `stages.review`, `fix`, `test` and `gate` are the choice in the record of the last run that is lost or ran the stage; a lost run gives unknown.
- LANREC-79: Where no run ran a stage, `build`, `fix`, `test` and `gate` are `none` and `review` is unknown; a run's `ran`, never its record's slots, says which stages it ran.
- LANREC-80: `stages.land` is the newest entry's record's, unknown when that entry has no record; `risk` is the record's of the newest entry that has one, unknown when none has or it states none.
- LANREC-81: `fix_rounds`, `blocking` and `misses` per finding stage are the sums over the known records, clamped at `999`.
- LANREC-82: A count kind is unknown for all four finding stages when a run is lost, and `misses` also when a known record states none; an unknown count is not judged by LANREC-49, nor is `check`.
- LANREC-83: `verdicts` are the known records' concatenated in run order; `experiment` is the tag when no run is lost and every known record states the same tag, else unknown.
- LANREC-84: With `--json` the output is `{"ok": true, "reason": "shown", "item", "branch", "claim_id", "runs", "complete", "lane"}`, unknown being `null`.
- LANREC-85: A run is `{"run", "start_tip", "follows", "end_tip", "ran", "record"}`, the record as its file stated it (an omitted key stays absent), the last three `null` for a run not added.
- LANREC-86: `lane` is `{"stages", "fix_rounds", "blocking", "misses", "verdicts", "risk", "experiment", "sample", "recut"}`: `stages` holds every stage, a count kind the four finding stages' object or `null`.
- LANREC-87: An item or branch without a live claim refuses with the sentence of REL-09, `precondition_failed`; stored runs that cannot be used refuse as LANREC-62, `unavailable`.
- LANREC-89: With `--json`, LANREC-57, 63..68, 70 and 87's unclaimed item or branch report `precondition_failed`; LANREC-106 `invalid_usage`; LANREC-62 and 87's unusable stored runs `unavailable`.
- LANREC-115: With `--json`, LANREC-56's second, different entry under an added run id reports `entry_conflict` and LANREC-59 `runs_changed`, so a caller tells a rerun's refusal from one that needs the head.
- LANREC-110: `lane-record show` states the lane's `sample` and `recut` as LANREC-109 computes them, `null` when unknown; a run's `record` holds them only where its file stated them (LANREC-85).
- LANREC-88: A claim without stored runs prints `<label> has no stored runs`, and its JSON has `runs` `[]` with `complete` and `lane` `null`.

## Releasing a lane with stored runs

Decided by the head.

- LANREC-90: A release of a claim whose runs file holds an entry (one with none is no stored runs) writes its routing trailers from those runs, never from a routing line or a file (E-LANREC-17).
- LANREC-91: With stored runs and `--record <file>` a release refuses `<label> has stored runs, so aco computes its record from them; drop --record`, exit `2`, before it writes, in LANREC-96's order (E-LANREC-18).
- LANREC-92: A release carries the runs file it read; a state whose file for the claim differs refuses LANREC-59's sentence, exit `2`, and its rerun reads the new runs; an unrelated write is applied over.
- LANREC-93: A runs file a release cannot read states every routing figure unknown, is removed and refuses nothing (LANREC-21); with `--record`, LANREC-91 refuses.
- LANREC-94: A lane with a lost run (a begun run without a record, or one not following) writes its known stage lines, `lane_risk` and LANREC-109's known lines; no count, total, misses or experiment (E-LANREC-19).
- LANREC-95: `lane_fix_rounds` and `lane_blocking` sum the four per-stage figures, each clamped at `999` before the sum and the sum not; a total is unknown where a per-stage figure is.
- LANREC-109: With stored runs, a key is `taken` or `true` if a known record states that; else unknown with a lost run or a known record omitting it; else `skipped` if one states it, else `none` or `false`.
- LANREC-96: A release refuses in this order: `--merged` with `--record` (LANREC-41), the missing claim (REL-09), the releaser's authorization, LANREC-91, then LANREC-92 at the push.

## Landing with stored runs

Decided by the head.

- LANREC-97: `aco land` judges the verdicts of the stored runs in run order, the last stored one where the newest run has none, as LANREC-38, 39 and 44 judge a file's; an unreadable file refuses as LANREC-62.
- LANREC-98: With stored runs and `--record <file>` `aco land` refuses as LANREC-91; both refusals come after LANDCMD-50 and before any merge, on every path, and leave a queued pull request queued (E-LANREC-20).

## What a landing needs

Decided by the head.

- LANREC-99: `aco land` refuses a lane whose record, file or stored runs (LANREC-80), states no risk class: `the lane record states no risk class; record risk as material or normal`, exit `2` (E-LANREC-21).
- LANREC-100: `aco land` refuses a claim without runs or `--record`: `<label> has no lane record (no stored runs, no --record), so no review is known to have judged <reviewed>`, nothing merged, enqueued or written.
- LANREC-101: LANREC-100 judges the claim LANDCMD-10 authorized, only where `aco land` merges or enqueues, so a rerun finding it merged or queued (LANDCMD-18, LANDCMD-69) skips it; a routing line is no record.
- LANREC-102: LANREC-99 and LANREC-100 hold for every claim kind, the latter with exit `2` (E-LANREC-22); such a lane lands from its stored runs (E-LANREC-24), or with `--record` when it stored none.
- LANREC-103: A stored `risk` not `material` or `normal` is unreadable (LANREC-37): `aco land` refuses it as LANREC-62, `lane-record show` too, a release writes unknown figures (LANREC-93); nothing rewrites it.

## Failure

Ruled by the operator.

- LANREC-21: A figure that cannot be computed (no or unparsable routing line, an unreadable merge commit, a failed diff or forge read) has no line and never refuses, delays or changes the output of the release.
- LANREC-22: A `production_paths` that is malformed refuses when the configuration is read, like every key of it (PIN-55, PIN-56), before any release writes; the record never softens that refusal.

## Never

- The record is never stored anywhere but the release commit of `refs/aco/state`; no file, comment or second ref holds it. Each run's entry is stored only under its claim's id in the state tree, until the release that removes the claim, which computes the record from them. A lane record file is read once, at `land`, `release` or `add`; `add` stores its validated record as the run's entry, never the file.
- aco never computes a miss: `show` sums what each run's record states, and a finding raised again in a later run counts again.
- A count of an incomplete lane is never a partial sum: with a lost run it is unknown.
- A trailer never carries a finding, a reason, a `hard:` text, a title or a path.
- A missing figure is never written as `0`, and no figure is guessed from another source.
- aco never decides which lane was sampled or which follows a re-cut; it reads what the lane writer states.
- A lane released before this record existed has none, and nothing backfills the append-only state ref.
- The record holds no cost or token figure: no source aco can read has one.
- LANREC-99 and LANREC-100 are tripwires for cooperative agents, not boundaries (aco#1064 line 1): the boundary is agents under their own OS user (platform#885), not built. aco reads the class and verdicts the lane's writer states and cannot tell a review that ran from one written, and a merge outside `aco land` (`gh pr merge`, a `quality merge` run by hand) released with `aco release --merged` is judged by neither; every agent acts under the operator's identity, so no forge setting requires a review either.

## Examples

`Setup: bare-remote` is a fresh work repository whose `origin` is a local bare repository
with `main` at one commit, a git identity, `origin/HEAD` and `ACO_AGENT` set to `Ada`;
`<sha>` is a full commit sha.

### E-LANREC-01 — a landed lane leaves its record

Setup: bare-remote, fake `gh`, `.aco/board.toml` naming `production_paths = ["src/"]`, issue `#42`, whose body declares `size: M`, claimed on `ada/issue-42`, its scope `src/a.py`, pull request `#57` merged outside `aco land` and released with `aco release 42 --merged 57`, its body `Routing: build sonnet-5.5/high; fix none; review opus-5.5/medium; test sonnet-5.5/medium; gate none; land haiku-5.5/low. Fix rounds: 0. Experiment: builder-sonnet. Blocking: none` and `Work-Item: #42`, changing `src/a.py` by 3 added lines

```console
$ git log -1 --format=%B refs/aco/state | grep '^lane_'
lane_outcome: landed
lane_merge: <sha>
lane_wall_seconds: 1840
lane_files: 1
lane_added: 3
lane_deleted: 0
lane_uncovered: 0
lane_size: M
lane_build: sonnet-5.5/high
lane_fix: none
lane_review: opus-5.5/medium
lane_test: sonnet-5.5/medium
lane_gate: none
lane_land: haiku-5.5/low
lane_fix_rounds: 0
lane_blocking: 0
lane_experiment: builder-sonnet
```

### E-LANREC-02 — an abandoned lane without a routing line

Setup: bare-remote, a linked worktree on `docs/tidy-readme`, its claim live

```console
$ aco release --abandoned "stopped for the day"
RELEASED lane docs/tidy-readme: <claim-id>
exit 0
$ git log -1 --format=%B refs/aco/state | grep '^lane_'
lane_outcome: abandoned
lane_wall_seconds: 95
```

### E-LANREC-03 — a lane record file with an unknown version

Setup: a file `lane-record.json` stating `"version": 2`, no checkout

```console
$ aco lane-record check lane-record.json
ERROR: lane record lane-record.json is invalid: version 2 is unknown; this aco reads version 1
exit 2
```

### E-LANREC-04 — a landing whose record judged another head

Setup: bare-remote, fake `gh`, pull request `#57` open with every check green, its head `<head>`, a file `lane-record.json` whose last verdict judged `<full>`

```console
$ aco land 57 --head <head> --record lane-record.json
ERROR: the lane record's last verdict judged <full>, not the reviewed <head>
exit 2
```

Nothing is merged, deleted or written; the claim stands.

### E-LANREC-05 — an abandoned lane leaves the file's record

Setup: bare-remote, a linked worktree on `docs/tidy-readme`, its claim live, a file `lane-record.json` with `build sonnet-5.5/high`, `fix none`, `review opus-5.5/medium`, `test sonnet-5.5/medium`, `gate none`, `land haiku-5.5/low`, fix rounds `1`, `0`, `2`, `0` and blocking counts `3`, `0`, `1`, `0` and misses `0`, `0`, `1`, `0` for `review`, `gate`, `ci`, `test`, risk `normal` and experiment `builder-sonnet`

```console
$ aco release --abandoned "stopped for the day" --record lane-record.json
RELEASED lane docs/tidy-readme: <claim-id>
exit 0
$ git log -1 --format=%B refs/aco/state | grep '^lane_'
lane_outcome: abandoned
lane_wall_seconds: 95
lane_build: sonnet-5.5/high
lane_fix: none
lane_review: opus-5.5/medium
lane_test: sonnet-5.5/medium
lane_gate: none
lane_land: haiku-5.5/low
lane_fix_rounds: 3
lane_blocking: 4
lane_experiment: builder-sonnet
lane_risk: normal
lane_fix_rounds_review: 1
lane_fix_rounds_gate: 0
lane_fix_rounds_ci: 2
lane_fix_rounds_test: 0
lane_blocking_review: 3
lane_blocking_gate: 0
lane_blocking_ci: 1
lane_blocking_test: 0
lane_misses_review: 0
lane_misses_gate: 0
lane_misses_ci: 1
lane_misses_test: 0
```

### E-LANREC-06 — a record for a landing is not taken by release

Setup: bare-remote, a linked worktree on `docs/tidy-readme`, its claim live, a valid file `lane-record.json`

```console
$ aco release --merged 57 --record lane-record.json
ERROR: --record applies to --abandoned only
exit 2
```

### E-LANREC-07 — a landing whose record states no verdict

Setup: bare-remote, fake `gh`, pull request `#57` open with every check green, a valid file `lane-record.json` stating `"verdicts": []`

```console
$ aco land 57 --head <head> --record lane-record.json
ERROR: the lane record states no review or gate verdict, so it judged no head to land
exit 2
```

### E-LANREC-08 — a landing whose record ends in a revise verdict

Setup: bare-remote, fake `gh`, pull request `#57` open with every check green, a valid file `lane-record.json` whose last verdict is `revise` at `gate` on `<full>`

```console
$ aco land 57 --head <head> --record lane-record.json
ERROR: the lane record's last verdict is revise at gate, not approve
exit 2
```

Nothing is merged, deleted or written; the claim stands.

### E-LANREC-09 — a lane record file that starts with a byte order mark

Setup: a file `lane-record.json` whose first three bytes are a UTF-8 byte order mark, no checkout

```console
$ aco lane-record check lane-record.json
ERROR: lane record lane-record.json is invalid: begins with a UTF-8 byte order mark; save it without one
exit 2
```

### E-LANREC-10 — a lane record file in a deep directory

Setup: a file `lane-record.json` stating `"version": 2`, in a directory path longer than a refusal line, no checkout

```console
$ aco lane-record check /long/…/directory/lane-record.json
ERROR: lane record …/directory/lane-record.json is invalid: version 2 is unknown; this aco reads version 1
exit 2
```

### E-LANREC-11 — a run whose misses exceed its blocking findings

Setup: a file `lane-record.json` stating `"blocking": {"review": 3, "gate": 0, "ci": 1, "test": 0}` and `"misses": {"review": 0, "gate": 0, "ci": 2, "test": 0}`, no checkout; for the add, bare-remote, issue `#42` claimed by `Ada`, `ACO_AGENT` set to `Ada`, run `run-1` begun and run `run-2` begun, `run-1` added with a valid file stating no blocking findings and no misses

```console
$ aco lane-record check lane-record.json
lane record lane-record.json is valid
$ aco land 57 --head <head> --record lane-record.json
ERROR: lane record lane-record.json is invalid: misses.ci exceeds blocking.ci
exit 2
$ aco lane-record add 42 lane-record.json --run run-2 --end-tip <sha> --ran build
ERROR: misses.ci exceeds blocking.ci
exit 2
```

### E-LANREC-12 — a run is begun and added twice

Setup: bare-remote, issue `#42` claimed by `Ada`, a valid file `lane-record.json` stating `build sonnet-5.5/high` and `review opus-5.5/medium`, `ACO_AGENT` set to `Ada`

```console
$ aco lane-record begin 42 --run run-1
BEGAN run run-1 of #42
exit 0
$ aco lane-record add 42 lane-record.json --run run-1 --end-tip <sha> --ran build review
ADDED run run-1 to #42: 1 stored
exit 0
$ aco lane-record begin 42 --run run-2 --start-tip <sha>
BEGAN run run-2 of #42
exit 0
$ aco lane-record add 42 lane-record.json --run run-2 --end-tip <sha> --ran build review
ADDED run run-2 to #42: 2 stored
exit 0
$ git log -1 --format=%B refs/aco/state | head -1
lane-record issue 42
```

### E-LANREC-13 — a session that does not hold the claim stores no run

Setup: bare-remote, issue `#42` claimed by `Ada`, a valid file `lane-record.json`, `ACO_AGENT` set to `Bea`

```console
$ aco lane-record begin 42 --run run-1
ERROR: only the holder may begin a run of #42; take the claim over with `aco handover 42 --from Ada --reason <text>` (holder='Ada', this session='Bea')
exit 2
$ aco lane-record add 42 lane-record.json --run run-1 --end-tip <sha> --ran build
ERROR: only the holder may add a run to #42; take the claim over with `aco handover 42 --from Ada --reason <text>` (holder='Ada', this session='Bea')
exit 2
```

### E-LANREC-14 — an add without a begin

Setup: bare-remote, issue `#42` claimed by `Ada`, a valid file `lane-record.json`, `ACO_AGENT` set to `Ada`

```console
$ aco lane-record add 42 lane-record.json --run run-1 --end-tip <sha> --ran build
ERROR: run run-1 of #42 was not begun; run aco lane-record begin first
exit 2
```

### E-LANREC-15 — a lane of two chained runs

Setup: bare-remote, issue `#42` claimed by `Ada`, a valid file `lane-record.json` stating `build sonnet-5.5/high`, `fix none`, `review opus-5.5/medium`, `test none`, `gate none`, `land haiku-5.5/low`, no fix rounds and no blocking findings, no `misses` and no verdicts, `ACO_AGENT` set to `Ada`; run `run-1` begun and added with `--end-tip <sha> --ran build review`, run `run-2` begun with `--start-tip <sha>` and added the same way

```console
$ aco lane-record show 42 --json | jq -c '{reason, complete, lane}'
{"reason":"shown","complete":true,"lane":{"stages":{"build":"sonnet-5.5/high","fix":"none","review":"opus-5.5/medium","test":"none","gate":"none","land":"haiku-5.5/low"},"fix_rounds":{"review":0,"gate":0,"ci":0,"test":0},"blocking":{"review":0,"gate":0,"ci":0,"test":0},"misses":null,"verdicts":[],"risk":null,"experiment":null,"sample":null,"recut":null}}
exit 0
```

### E-LANREC-16 — a lane whose second run has no record

Setup: as E-LANREC-15, but `run-2` is begun and not added

```console
$ aco lane-record show 42
run run-1 of #42: start none, end <sha>, ran build review, follows
  record {"version":1,"stages":{"build":"sonnet-5.5/high","fix":"none","review":"opus-5.5/medium","test":"none","gate":"none","land":"haiku-5.5/low"},"fix_rounds":{"review":0,"gate":0,"ci":0,"test":0},"blocking":{"review":0,"gate":0,"ci":0,"test":0},"verdicts":[]}
run run-2 of #42: start <sha>, no record, follows
lane #42: incomplete
  record {"stages":{"build":"sonnet-5.5/high","fix":null,"review":null,"test":null,"gate":null,"land":null},"fix_rounds":null,"blocking":null,"misses":null,"verdicts":[],"risk":null,"experiment":null,"sample":null,"recut":null}
exit 0
```

### E-LANREC-17 — a lane of two stored runs is released with the summed trailers

Setup: as E-LANREC-15, but each run's record states one fix round at `review`

```console
$ aco release 42 --abandoned "stopped for the day"
RELEASED issue #42: <claim-id>
exit 0
$ git log -1 --format=%B refs/aco/state | grep '^lane_'
lane_outcome: abandoned
lane_wall_seconds: 95
lane_build: sonnet-5.5/high
lane_fix: none
lane_review: opus-5.5/medium
lane_test: none
lane_gate: none
lane_land: haiku-5.5/low
lane_fix_rounds: 2
lane_blocking: 0
lane_fix_rounds_review: 2
lane_fix_rounds_gate: 0
lane_fix_rounds_ci: 0
lane_fix_rounds_test: 0
lane_blocking_review: 0
lane_blocking_gate: 0
lane_blocking_ci: 0
lane_blocking_test: 0
```

The reason's routing line is not read, and the claim's runs file is gone from the release commit.

### E-LANREC-18 — stored runs and a record file together refuse

Setup: as E-LANREC-15, a valid file `lane-record.json`

```console
$ aco release 42 --abandoned "stopped for the day" --record lane-record.json
ERROR: #42 has stored runs, so aco computes its record from them; drop --record
exit 2
```

Nothing is written: the claim stands and its runs file is unchanged.

### E-LANREC-19 — a second run that does not follow writes no counted line

Setup: as E-LANREC-15, but `run-2` is begun with a `--start-tip` that is not a descendant of `run-1`'s end tip and added the same way

```console
$ aco release 42 --abandoned "stopped for the day"
RELEASED issue #42: <claim-id>
exit 0
$ git log -1 --format=%B refs/aco/state | grep '^lane_'
lane_outcome: abandoned
lane_wall_seconds: 95
lane_build: sonnet-5.5/high
lane_review: opus-5.5/medium
lane_land: haiku-5.5/low
```

### E-LANREC-20 — a land with stored runs and a record file refuses before it merges

Setup: as E-LANREC-18, pull request `#12` open with every check green on the claim's branch, its head `<head>`, `lane-record.json` approving `<head>`

```console
$ aco land 12 --head <head> --record lane-record.json
ERROR: #42 has stored runs, so aco computes its record from them; drop --record
exit 2
```

Nothing is merged, enqueued or deleted: the pull request stays open or queued, the branch and the claim stand and the runs file is unchanged. The same land of a merged pull request refuses the same way; its way out is `aco release 42 --merged 12`, then `aco land 12 --head <head>` again, which judges nothing once no live claim is left.

### E-LANREC-21 — a landing whose record states no risk class

Setup: bare-remote, fake `gh`, pull request `#57` open with every check green, its head `<head>`, a valid file `lane-record.json` approving `<head>` that states no `risk`

```console
$ aco land 57 --head <head> --record lane-record.json
ERROR: the lane record states no risk class; record risk as material or normal
exit 2
```

Nothing is merged, deleted or written; the claim stands.

### E-LANREC-22 — a landing of a claim with no lane record

Setup: bare-remote, fake `gh`, issue `#42` claimed with no stored run, pull request `#57` open with every check green on its branch, its head `<head>`, a valid file `lane-record.json` approving `<head>` and stating `risk` `normal`

```console
$ aco land 57 --head <head>
ERROR: #42 has no lane record (no stored runs, no --record), so no review is known to have judged <head>
exit 2
```

Nothing is merged, enqueued or written; the claim stands. The same land with `--record lane-record.json` merges.

### E-LANREC-23 — a stage that may not be none

Setup: a file `lane-record.json` stating `"review": "none"`, no checkout

```console
$ aco lane-record check lane-record.json
ERROR: lane record lane-record.json is invalid: stage review must be <model>/<effort>
exit 2
```

### E-LANREC-24 — a fix lane stores runs and lands without a record file

Setup: bare-remote, fake `gh`, a linked worktree on `fix/tidy`, its lane claim held by `Ada`, a valid file `lane-record.json` approving `<head>` and stating `risk` `normal`, pull request `#57` open with every check green on that branch, its head `<head>`, `ACO_AGENT` set to `Ada`

```console
$ aco lane-record begin --branch fix/tidy --run run-1
BEGAN run run-1 of lane fix/tidy
exit 0
$ aco lane-record add --branch fix/tidy lane-record.json --run run-1 --end-tip <head> --ran build review
ADDED run run-1 to lane fix/tidy: 1 stored
exit 0
$ git log -1 --format=%B refs/aco/state | head -1
lane-record lane fix/tidy
$ aco land 57 --head <head>
exit 0
```

### E-LANREC-26 — a landed lane counts the paths its claim left uncovered

Setup: as E-LANREC-01, the pull request also changing `docs/x.md`

```console
$ git log -1 --format=%B refs/aco/state | grep '^lane_uncovered'
lane_uncovered: 1
exit 0
```

### E-LANREC-25 — a claim named by both an item and a branch, by neither, or by a branch without a lane claim

Setup: bare-remote, a lane claim held by `Ada` on `fix/tidy`, `ACO_AGENT` set to `Ada`

```console
$ aco lane-record show 42 --branch fix/tidy
ERROR: name either an item or --branch, not both and not neither
exit 2
$ aco lane-record show
ERROR: name either an item or --branch, not both and not neither
exit 2
$ aco lane-record show --branch fix/other
ERROR: lane 'fix/other' has no active build claim
exit 2
```
