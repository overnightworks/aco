# `aco stats`

`aco stats A B [--json]` compares two groups of lanes by the records their releases left on `refs/aco/state` (`docs/specs/lane-record.spec.md`), so a process experiment shows its effect. It is read-only:
it writes nothing, asks no forge and keeps no cache. It reads this checkout's repository alone, no other repository on the machine. Lanes released before the record existed have none, and nothing backfills the
append-only state ref. Its figures by stage choice are lane counts and sums, never medians, so the runs of several repositories add up. `docs/specs/output.spec.md` owns the `--json` envelope (OUT-nn).

## Behavior table

| state \ trigger | text | `--json` |
|---|---|---|
| two valid groups | STATS-01, STATS-06..STATS-10 | STATS-01, STATS-11 |
| a range group | STATS-02 | STATS-02 |
| a tag group | STATS-03 | STATS-03 |
| a lane in both groups, in neither, or a group with no lane | STATS-04 | STATS-04 |
| a group that is neither a range nor a tag | STATS-05, STATS-16, STATS-17 | STATS-05, STATS-16, STATS-17 |
| a commit that records no lane | STATS-12 | STATS-12 |
| the global `--repo` | STATS-13 | STATS-13 |
| a state ref that cannot be read | STATS-14 | STATS-14 |
| a checkout without a usable configuration, or none | STATS-18, STATS-19 | STATS-18, STATS-19 |
| `--help` | STATS-20 | — |
| a stage's choices | STATS-10, STATS-27 | STATS-21 |
| a group with a control character | STATS-22 | STATS-22 |
| no state ref, or none with a record | STATS-15 | STATS-15 |
| a risk class and its stage figures | STATS-23..STATS-25 | STATS-26 |
| a risk class's sample, leak and re-cuts | STATS-28..STATS-30, STATS-32 | STATS-31, STATS-32 |
| a risk class's figures by stage choice | STATS-33..STATS-37 | STATS-35..STATS-37, STATS-40 |
| a risk class's figures by build and fix choice, and each choice's findings and leak | STATS-42..STATS-45 | STATS-40, STATS-43, STATS-45, STATS-46 |
| a risk class's lanes with a miss | STATS-38, STATS-39 | STATS-39, STATS-41 |

## Reading the lanes

Ruled by the operator.

- STATS-01: The command walks the first-parent history of the checkout's `refs/aco/state` once; every commit that records a lane (STATS-12) is one lane. It changes no ref, file or claim (see E-STATS-01).
- STATS-02: `FROM..TO` takes two `YYYY-MM-DD` days and selects the lanes whose release commit is dated from FROM to TO, both days inclusive, by UTC calendar day (see E-STATS-01).
- STATS-03: `tag:NAME` selects the lanes whose record states `lane_experiment: NAME`; NAME is 1 to 40 lowercase letters, digits and `-` (see E-STATS-01).
- STATS-04: A lane in neither group is ignored; a lane both select counts in both; a group no lane selects prints `lanes 0` and every figure with `n 0` and `unknown 0` (see E-STATS-02).
- STATS-12: A commit records a lane when it states exactly one `lane_outcome` of `landed` or `abandoned`; every other commit, and a lane released before the record existed, is no lane.
- STATS-15: A repository whose state ref does not exist, or holds no recorded lane, prints both groups with `lanes 0`, exit `0` (see E-STATS-02).

## The figures

Ruled by the operator.

- STATS-06: Text prints group A, then group B; each starts `<A|B> <group>: lanes <n> (landed <n>, abandoned <n>)`, `<group>` as the argument selected it (see E-STATS-01).
- STATS-07: Each group then prints the lines `  <figure>: median <m>, n <n>, unknown <u>` for `wall_seconds`, `fix_rounds`, `blocking`, `files`, `added` and `deleted`, in that order (see E-STATS-01).
- STATS-08: `n` counts the lanes that state the figure, `unknown` those that do not; a missing, repeated or malformed line is unknown (LANREC-04), and `files`, `added`, `deleted` are known only together.
- STATS-09: `<m>` is the median of the known values, the mean of the middle two for an even `n` (so it can end in `.5`), `unknown` with none (see E-STATS-01).
- STATS-10: Each group then prints `  <stage>: <choice> <count>, ..., unknown <u>` for `build`, `fix`, `review`, `test`, `gate`, `land`; choices by count descending, ties by name (see E-STATS-01).
- STATS-23: Each group then prints a block per risk class its lanes state, by name, then `(none)` for lanes with no risk; a block starts `  risk <class>: lanes <n> (landed <n>, abandoned <n>)` (see E-STATS-06).
- STATS-24: Each block then has, for `review`, `gate`, `ci`, `test`: `    fix_rounds_<stage>: total <t>, n <n>, unknown <u>`, then `    misses_<stage>: ...`; `<t>` sums the known values, `unknown` if `n` is 0.
- STATS-25: A risk class none of a group's lanes states has no block, so an empty group has none (see E-STATS-02); `(none)` is for a lane with no valid `lane_risk` (LANREC-51), never a tag (LANREC-20).
- STATS-28: Each block then prints `    sample: <value> <count>, ..., unknown <u>` from its lanes' `lane_sample` lines; only stated values print, ordered as STATS-10 orders choices (see E-STATS-06).
- STATS-29: Every block but `material`'s then prints `    leak: total <t>, n <n>, unknown <u>`: `taken` lanes' `lane_blocking_gate`; `taken` without it or no `lane_sample` is unknown, `skipped` or `none` neither.
- STATS-30: Then `    recuts: total <t>, n <n>, unknown <u>`: a lane stating `lane_recut: yes` counts 1, `no` 0, a lane stating neither is `unknown`; `<t>` is `unknown` if `n` is 0.
- STATS-32: A `material` block prints `    leak: —` and its JSON `leak` is `null`: the head contract defines the leak only through a normal lane's sampled final gate, and a material lane's gate is no sample.
- STATS-33: After `misses_<stage>` of `review`, `gate`, `test`, a block prints `    lanes_<stage>: <choice> <count>, ..., unknown <u>` for its lanes' choices at that stage, ordered as STATS-10 (see E-STATS-07).
- STATS-34: Then, per choice in that order, `    <figure>_<stage> <choice>: total <t>, n <n>, unknown <u>` for `fix_rounds`, `misses`, `lanes_with_miss`, `lanes_with_miss_not_ci`; `ci` has no choice.
- STATS-35: A choice's figures count the block's lanes stating it, `none` too (STATS-27), and a lane stating no choice is in none; its `fix_rounds` and `misses` are that stage's own, as STATS-24 counts them.
- STATS-36: A choice's two counts follow STATS-39 over the stages after its own, whose misses it let through: `gate`, `ci`, `test` after `review`, `ci`, `test` after `gate`, the second without `ci`.
- STATS-37: `test` has no later finding stage, so a `test` choice's two counts are no figure: they print `—`, as STATS-32's leak does, and are `null` in `--json`.
- STATS-38: After the stage lines a block prints `    lanes_with_miss: total <t>, n <n>, unknown <u>` over `gate`, `ci`, `test`, then `    lanes_with_miss_not_ci: ...` over `gate`, `test` (see E-STATS-07).
- STATS-39: A lane counts 1 when its misses at the counted stages total 1 or more, else 0; it is known only when it states all of them (STATS-08). `review` is in neither: a miss is a later stage's finding.

## `--json`

Decided by the head.

- STATS-11: Success is `{"ok": true, "reason": "compared", "a": <group>, "b": <group>}`; a group has `group`, `lanes`, `outcomes`, `figures` (`median` `null` if unknown, `n`, `unknown`), `stages` and `risks`.
- STATS-26: `risks` lists the blocks as `{risk, lanes, outcomes, stages}`, `risk` `null` for `(none)`; `stages` maps a stage to `fix_rounds` and `misses`, each `{total, n, unknown}`, `total` `null` if unknown.
- STATS-31: `--json` adds to each `risks` block `sample` as `{choices, unknown}`, its order meaningless as STATS-21's, and `leak` and `recuts` each as `{total, n, unknown}`, `total` `null` if unknown.
- STATS-27: A stage a lane states as `none` counts under `none` for that stage, `build` included, as `fix: none 1` does; `none` is no model and no count names one for it.
- STATS-40: `--json` adds `by_choice` to a block's `stages` entries, each choice to `{lanes, fix_rounds, misses, lanes_with_miss, lanes_with_miss_not_ci, blocking, leak}`, totals as STATS-26, order as STATS-21;
  `ci`'s is `null`, and `leak` is `null` as STATS-45 says.
- STATS-41: `--json` adds to each block, after `stages`, `lanes_with_miss` and `lanes_with_miss_not_ci`, each `{total, n, unknown}` as STATS-26 shapes a total, `total` `null` if unknown.

## Figures by build and fix choice, findings and leak

Decided by the head. Every finding stage judges what build and fix made, so a `build` or `fix` choice shows its lanes' totals and its two lane counts are STATS-39's; every choice shows its findings and leak.

- STATS-42: After its `risk` line a block prints `    lanes_build: <choice> <count>, ..., unknown <u>`, then per choice in that order STATS-34's four lines and STATS-44's two with `build` as the stage,
  then the same for `fix`, all before `fix_rounds_review` (see E-STATS-07).
- STATS-43: A `build` or `fix` choice counts the block's lanes stating it, `none` too; `fix_rounds`, `blocking` sum `lane_fix_rounds`, `lane_blocking`, `misses` those at `gate`, `ci`, `test`; counts as STATS-39.
- STATS-44: After STATS-34's lines a choice prints `    blocking_<stage> <choice>: total <t>, n <n>, unknown <u>` and `    leak_<stage> <choice>: ...`; `review`, `gate`, `test` use `lane_blocking_<stage>`.
- STATS-45: A choice's `leak` is STATS-29's over the lanes stating it; in a `material` block it prints `—` and is `null` in `--json`, as STATS-32 says.
- STATS-46: `--json` adds to each block, after `outcomes`, `by_choice` mapping `build` and `fix` to their choices, each an entry of STATS-40's keys; a stage no lane states maps to `{}`.

## Refusals

Decided by the head.

- STATS-05: A group that is neither form refuses `group <text> must be FROM..TO as YYYY-MM-DD days or tag:NAME`, exit `2`, `invalid_usage` (see E-STATS-03).
- STATS-16: A range with an impossible day refuses `group <text> holds an impossible day`, one that ends before it starts `group <text> ends before it starts`; exit `2`, `invalid_usage`.
- STATS-17: A tag that does not fit STATS-03 refuses `group <text> names no tag: a tag is 1 to 40 lowercase letters, digits or '-'`, exit `2`, `invalid_usage`.
- STATS-13: The global `--repo` refuses `aco stats reads this checkout's own state ref; --repo does not apply to it`, exit `2`; `--json` has `reason` `invalid_usage` (see E-STATS-04).
- STATS-14: A checkout that cannot read the state ref (no canonical remote, a failed fetch or `git log`) prints `ERROR: <sentence>` on stderr, exit `2`; `--json` has `reason` `unavailable` (see E-STATS-05).
- STATS-18: The shared configuration read refuses before any lane is read: no tracked `.aco/board.toml` with PIN-32's sentence, a malformed `production_paths` with PIN-55's or PIN-56's; exit `2`, `unavailable`.
- STATS-19: Run outside a git checkout, stats refuses with `<no-checkout sentence>` of `docs/specs/check.spec.md`, which names the configuration it reads, never a body contract; exit `2`, `unavailable`.
- STATS-20: `aco stats --help` says that a day is a UTC calendar day and gives STATS-03's tag grammar.
- STATS-21: The order of a stage's `choices` in `--json` carries no meaning; only the text form is ordered (STATS-10).
- STATS-22: A refusal prints a group argument as Python's `repr` writes it (`'yesterday'`), so a newline in it prints escaped and the `ERROR:` line stays one line.

`reason`, by which refusal fired:

| refusal | `reason` |
|---|---|
| STATS-05, STATS-16, STATS-17 (a group) | `invalid_usage` |
| STATS-13 (`--repo`) | `invalid_usage` |
| STATS-14, STATS-18, STATS-19 (the state ref or the configuration cannot be read) | `unavailable` |

## Never

- `aco stats` never writes: no ref, file, claim, comment or trailer, and it asks no forge.
- It never guesses a figure: a lane that does not state one is counted `unknown`, never `0` (a stage total no lane states is `unknown`), and no figure is read from another source than the lane's own record.
- It never prints a cost or token figure: the record holds none (`docs/specs/lane-record.spec.md`).
- It reads the `lane_*` lines of the commit messages itself, by key: they are underscore keys, which git's trailer tooling does not read (`docs/specs/ref-store-cas.spec.md`, CAS-06).
- It never compares repositories: one run reads one checkout's state ref.

## Examples

`Setup: recorded` is a fresh work repository whose `origin` is a local bare repository with `main` at one commit, a git identity and a bootstrapped state ref. Its release commits record four lanes. Lane 1, dated
2026-11-02, landed: wall time 1800 s, 2 files, 40 lines added, 5 deleted, build `sonnet-5.5/high`, fix `none`, review `opus-5.5/medium`, land `haiku-5.5/low`, 1 fix round, 2 blocking findings, experiment `builder-sonnet`.
Lane 2, dated 2026-11-03 at 23:59:59 UTC, landed: 3000 s, 4 files, 100 added, 20 deleted, build `sonnet-5.5/high`, review `opus-5.5/medium`, 2 fix rounds, experiment `builder-sonnet`, no blocking line. Lane 3, dated
2026-11-09, landed: 1200 s, build `opus-5.5/high`, 0 fix rounds, 0 blocking findings, experiment `builder-opus`, no size lines. Lane 4, dated 2026-11-10, abandoned: 60 s.

### E-STATS-01 — a range against a tag

Setup: recorded

```console
$ aco stats 2026-11-01..2026-11-07 tag:builder-opus
A 2026-11-01..2026-11-07: lanes 2 (landed 2, abandoned 0)
  wall_seconds: median 2400, n 2, unknown 0
  fix_rounds: median 1.5, n 2, unknown 0
  blocking: median 2, n 1, unknown 1
  files: median 3, n 2, unknown 0
  added: median 70, n 2, unknown 0
  deleted: median 12.5, n 2, unknown 0
  build: sonnet-5.5/high 2, unknown 0
  fix: none 1, unknown 1
  review: opus-5.5/medium 2, unknown 0
  test: unknown 2
  gate: unknown 2
  land: haiku-5.5/low 1, unknown 1
  risk (none): lanes 2 (landed 2, abandoned 0)
    lanes_build: sonnet-5.5/high 2, unknown 0
    fix_rounds_build sonnet-5.5/high: total 3, n 2, unknown 0
    misses_build sonnet-5.5/high: total unknown, n 0, unknown 2
    lanes_with_miss_build sonnet-5.5/high: total unknown, n 0, unknown 2
    lanes_with_miss_not_ci_build sonnet-5.5/high: total unknown, n 0, unknown 2
    blocking_build sonnet-5.5/high: total 2, n 1, unknown 1
    leak_build sonnet-5.5/high: total unknown, n 0, unknown 2
    lanes_fix: none 1, unknown 1
    fix_rounds_fix none: total 1, n 1, unknown 0
    misses_fix none: total unknown, n 0, unknown 1
    lanes_with_miss_fix none: total unknown, n 0, unknown 1
    lanes_with_miss_not_ci_fix none: total unknown, n 0, unknown 1
    blocking_fix none: total 2, n 1, unknown 0
    leak_fix none: total unknown, n 0, unknown 1
    fix_rounds_review: total unknown, n 0, unknown 2
    misses_review: total unknown, n 0, unknown 2
    lanes_review: opus-5.5/medium 2, unknown 0
    fix_rounds_review opus-5.5/medium: total unknown, n 0, unknown 2
    misses_review opus-5.5/medium: total unknown, n 0, unknown 2
    lanes_with_miss_review opus-5.5/medium: total unknown, n 0, unknown 2
    lanes_with_miss_not_ci_review opus-5.5/medium: total unknown, n 0, unknown 2
    blocking_review opus-5.5/medium: total unknown, n 0, unknown 2
    leak_review opus-5.5/medium: total unknown, n 0, unknown 2
    fix_rounds_gate: total unknown, n 0, unknown 2
    misses_gate: total unknown, n 0, unknown 2
    lanes_gate: unknown 2
    fix_rounds_ci: total unknown, n 0, unknown 2
    misses_ci: total unknown, n 0, unknown 2
    fix_rounds_test: total unknown, n 0, unknown 2
    misses_test: total unknown, n 0, unknown 2
    lanes_test: unknown 2
    lanes_with_miss: total unknown, n 0, unknown 2
    lanes_with_miss_not_ci: total unknown, n 0, unknown 2
    sample: unknown 2
    leak: total unknown, n 0, unknown 2
    recuts: total unknown, n 0, unknown 2
B tag:builder-opus: lanes 1 (landed 1, abandoned 0)
  wall_seconds: median 1200, n 1, unknown 0
  fix_rounds: median 0, n 1, unknown 0
  blocking: median 0, n 1, unknown 0
  files: median unknown, n 0, unknown 1
  added: median unknown, n 0, unknown 1
  deleted: median unknown, n 0, unknown 1
  build: opus-5.5/high 1, unknown 0
  fix: unknown 1
  review: unknown 1
  test: unknown 1
  gate: unknown 1
  land: unknown 1
  risk (none): lanes 1 (landed 1, abandoned 0)
    lanes_build: opus-5.5/high 1, unknown 0
    fix_rounds_build opus-5.5/high: total 0, n 1, unknown 0
    misses_build opus-5.5/high: total unknown, n 0, unknown 1
    lanes_with_miss_build opus-5.5/high: total unknown, n 0, unknown 1
    lanes_with_miss_not_ci_build opus-5.5/high: total unknown, n 0, unknown 1
    blocking_build opus-5.5/high: total 0, n 1, unknown 0
    leak_build opus-5.5/high: total unknown, n 0, unknown 1
    lanes_fix: unknown 1
    fix_rounds_review: total unknown, n 0, unknown 1
    misses_review: total unknown, n 0, unknown 1
    lanes_review: unknown 1
    fix_rounds_gate: total unknown, n 0, unknown 1
    misses_gate: total unknown, n 0, unknown 1
    lanes_gate: unknown 1
    fix_rounds_ci: total unknown, n 0, unknown 1
    misses_ci: total unknown, n 0, unknown 1
    fix_rounds_test: total unknown, n 0, unknown 1
    misses_test: total unknown, n 0, unknown 1
    lanes_test: unknown 1
    lanes_with_miss: total unknown, n 0, unknown 1
    lanes_with_miss_not_ci: total unknown, n 0, unknown 1
    sample: unknown 1
    leak: total unknown, n 0, unknown 1
    recuts: total unknown, n 0, unknown 1
exit 0
$ aco stats 2026-11-01..2026-11-07 tag:builder-opus --json
{"ok": true, "reason": "compared", "a": {"group": "2026-11-01..2026-11-07", "lanes": 2, "outcomes": {"landed": 2, "abandoned": 0}, "figures": {"wall_seconds": {"median": 2400, "n": 2, "unknown": 0}, "fix_rounds": {"median": 1.5, "n": 2, "unknown": 0}, "blocking": {"median": 2, "n": 1, "unknown": 1}, "files": {"median": 3, "n": 2, "unknown": 0}, "added": {"median": 70, "n": 2, "unknown": 0}, "deleted": {"median": 12.5, "n": 2, "unknown": 0}}, "stages": {"build": {"choices": {"sonnet-5.5/high": 2}, "unknown": 0}, "fix": {"choices": {"none": 1}, "unknown": 1}, "review": {"choices": {"opus-5.5/medium": 2}, "unknown": 0}, "test": {"choices": {}, "unknown": 2}, "gate": {"choices": {}, "unknown": 2}, "land": {"choices": {"haiku-5.5/low": 1}, "unknown": 1}}, "risks": [{"risk": null, "lanes": 2, "outcomes": {"landed": 2, "abandoned": 0}, "by_choice": {"build": {"sonnet-5.5/high": {"lanes": 2, "fix_rounds": {"total": 3, "n": 2, "unknown": 0}, "misses": {"total": null, "n": 0, "unknown": 2}, "lanes_with_miss": {"total": null, "n": 0, "unknown": 2}, "lanes_with_miss_not_ci": {"total": null, "n": 0, "unknown": 2}, "blocking": {"total": 2, "n": 1, "unknown": 1}, "leak": {"total": null, "n": 0, "unknown": 2}}}, "fix": {"none": {"lanes": 1, "fix_rounds": {"total": 1, "n": 1, "unknown": 0}, "misses": {"total": null, "n": 0, "unknown": 1}, "lanes_with_miss": {"total": null, "n": 0, "unknown": 1}, "lanes_with_miss_not_ci": {"total": null, "n": 0, "unknown": 1}, "blocking": {"total": 2, "n": 1, "unknown": 0}, "leak": {"total": null, "n": 0, "unknown": 1}}}}, "stages": {"review": {"fix_rounds": {"total": null, "n": 0, "unknown": 2}, "misses": {"total": null, "n": 0, "unknown": 2}, "by_choice": {"opus-5.5/medium": {"lanes": 2, "fix_rounds": {"total": null, "n": 0, "unknown": 2}, "misses": {"total": null, "n": 0, "unknown": 2}, "lanes_with_miss": {"total": null, "n": 0, "unknown": 2}, "lanes_with_miss_not_ci": {"total": null, "n": 0, "unknown": 2}, "blocking": {"total": null, "n": 0, "unknown": 2}, "leak": {"total": null, "n": 0, "unknown": 2}}}}, "gate": {"fix_rounds": {"total": null, "n": 0, "unknown": 2}, "misses": {"total": null, "n": 0, "unknown": 2}, "by_choice": {}}, "ci": {"fix_rounds": {"total": null, "n": 0, "unknown": 2}, "misses": {"total": null, "n": 0, "unknown": 2}, "by_choice": null}, "test": {"fix_rounds": {"total": null, "n": 0, "unknown": 2}, "misses": {"total": null, "n": 0, "unknown": 2}, "by_choice": {}}}, "lanes_with_miss": {"total": null, "n": 0, "unknown": 2}, "lanes_with_miss_not_ci": {"total": null, "n": 0, "unknown": 2}, "sample": {"choices": {}, "unknown": 2}, "leak": {"total": null, "n": 0, "unknown": 2}, "recuts": {"total": null, "n": 0, "unknown": 2}}]}, "b": {"group": "tag:builder-opus", "lanes": 1, "outcomes": {"landed": 1, "abandoned": 0}, "figures": {"wall_seconds": {"median": 1200, "n": 1, "unknown": 0}, "fix_rounds": {"median": 0, "n": 1, "unknown": 0}, "blocking": {"median": 0, "n": 1, "unknown": 0}, "files": {"median": null, "n": 0, "unknown": 1}, "added": {"median": null, "n": 0, "unknown": 1}, "deleted": {"median": null, "n": 0, "unknown": 1}}, "stages": {"build": {"choices": {"opus-5.5/high": 1}, "unknown": 0}, "fix": {"choices": {}, "unknown": 1}, "review": {"choices": {}, "unknown": 1}, "test": {"choices": {}, "unknown": 1}, "gate": {"choices": {}, "unknown": 1}, "land": {"choices": {}, "unknown": 1}}, "risks": [{"risk": null, "lanes": 1, "outcomes": {"landed": 1, "abandoned": 0}, "by_choice": {"build": {"opus-5.5/high": {"lanes": 1, "fix_rounds": {"total": 0, "n": 1, "unknown": 0}, "misses": {"total": null, "n": 0, "unknown": 1}, "lanes_with_miss": {"total": null, "n": 0, "unknown": 1}, "lanes_with_miss_not_ci": {"total": null, "n": 0, "unknown": 1}, "blocking": {"total": 0, "n": 1, "unknown": 0}, "leak": {"total": null, "n": 0, "unknown": 1}}}, "fix": {}}, "stages": {"review": {"fix_rounds": {"total": null, "n": 0, "unknown": 1}, "misses": {"total": null, "n": 0, "unknown": 1}, "by_choice": {}}, "gate": {"fix_rounds": {"total": null, "n": 0, "unknown": 1}, "misses": {"total": null, "n": 0, "unknown": 1}, "by_choice": {}}, "ci": {"fix_rounds": {"total": null, "n": 0, "unknown": 1}, "misses": {"total": null, "n": 0, "unknown": 1}, "by_choice": null}, "test": {"fix_rounds": {"total": null, "n": 0, "unknown": 1}, "misses": {"total": null, "n": 0, "unknown": 1}, "by_choice": {}}}, "lanes_with_miss": {"total": null, "n": 0, "unknown": 1}, "lanes_with_miss_not_ci": {"total": null, "n": 0, "unknown": 1}, "sample": {"choices": {}, "unknown": 1}, "leak": {"total": null, "n": 0, "unknown": 1}, "recuts": {"total": null, "n": 0, "unknown": 1}}]}}
exit 0
```

### E-STATS-02 — a group no lane selects

Setup: recorded

```console
$ aco stats 2026-11-04..2026-11-08 tag:unused
A 2026-11-04..2026-11-08: lanes 0 (landed 0, abandoned 0)
  wall_seconds: median unknown, n 0, unknown 0
  fix_rounds: median unknown, n 0, unknown 0
  blocking: median unknown, n 0, unknown 0
  files: median unknown, n 0, unknown 0
  added: median unknown, n 0, unknown 0
  deleted: median unknown, n 0, unknown 0
  build: unknown 0
  fix: unknown 0
  review: unknown 0
  test: unknown 0
  gate: unknown 0
  land: unknown 0
B tag:unused: lanes 0 (landed 0, abandoned 0)
  wall_seconds: median unknown, n 0, unknown 0
  fix_rounds: median unknown, n 0, unknown 0
  blocking: median unknown, n 0, unknown 0
  files: median unknown, n 0, unknown 0
  added: median unknown, n 0, unknown 0
  deleted: median unknown, n 0, unknown 0
  build: unknown 0
  fix: unknown 0
  review: unknown 0
  test: unknown 0
  gate: unknown 0
  land: unknown 0
exit 0
```

### E-STATS-03 — a group that is neither

Setup: recorded

```console
$ aco stats yesterday tag:builder-opus --json
2> ERROR: group 'yesterday' must be FROM..TO as YYYY-MM-DD days or tag:NAME
{"ok": false, "reason": "invalid_usage", "message": "group 'yesterday' must be FROM..TO as YYYY-MM-DD days or tag:NAME"}
exit 2
```

### E-STATS-04 — `--repo`

Setup: recorded

```console
$ aco --repo acme/here stats 2026-11-01..2026-11-07 tag:builder-opus --json
2> ERROR: aco stats reads this checkout's own state ref; --repo does not apply to it
{"ok": false, "reason": "invalid_usage", "message": "aco stats reads this checkout's own state ref; --repo does not apply to it"}
exit 2
```

### E-STATS-05 — no canonical remote

Setup: recorded, `git remote remove origin`

```console
$ aco stats 2026-11-01..2026-11-07 tag:builder-opus
2> ERROR: cannot determine the trunk: canonical remote 'origin' is not configured
exit 2
```

### E-STATS-06 — risk blocks

Setup: recorded, four more release commits. Lane 5, dated 2026-12-01, landed, 100 s, risk `material`, fix rounds `2`, `0`, `1`, `0` and misses `0`, `0`, `1`, `0` for `review`, `gate`, `ci`, `test`, sample `none`, recut `true`. Lane 6, dated 2026-12-02, abandoned, 50 s, risk `normal`, fix rounds `1`, `0`, `0`, `0`, no misses lines. Lane 7, dated 2026-12-03, landed, 70 s, no risk line. Lane 8, dated 2026-12-04, landed, 80 s, risk `normal`, fix rounds `0`, `1`, `0`, `0`, blocking `0`, `1`, `0`, `0`, no misses lines, sample `taken`, recut `false`

```console
$ aco stats 2026-12-01..2026-12-31 tag:unused
A 2026-12-01..2026-12-31: lanes 4 (landed 3, abandoned 1)
  wall_seconds: median 75, n 4, unknown 0
  fix_rounds: median unknown, n 0, unknown 4
  blocking: median unknown, n 0, unknown 4
  files: median unknown, n 0, unknown 4
  added: median unknown, n 0, unknown 4
  deleted: median unknown, n 0, unknown 4
  build: unknown 4
  fix: unknown 4
  review: unknown 4
  test: unknown 4
  gate: unknown 4
  land: unknown 4
  risk material: lanes 1 (landed 1, abandoned 0)
    lanes_build: unknown 1
    lanes_fix: unknown 1
    fix_rounds_review: total 2, n 1, unknown 0
    misses_review: total 0, n 1, unknown 0
    lanes_review: unknown 1
    fix_rounds_gate: total 0, n 1, unknown 0
    misses_gate: total 0, n 1, unknown 0
    lanes_gate: unknown 1
    fix_rounds_ci: total 1, n 1, unknown 0
    misses_ci: total 1, n 1, unknown 0
    fix_rounds_test: total 0, n 1, unknown 0
    misses_test: total 0, n 1, unknown 0
    lanes_test: unknown 1
    lanes_with_miss: total 1, n 1, unknown 0
    lanes_with_miss_not_ci: total 0, n 1, unknown 0
    sample: none 1, unknown 0
    leak: —
    recuts: total 1, n 1, unknown 0
  risk normal: lanes 2 (landed 1, abandoned 1)
    lanes_build: unknown 2
    lanes_fix: unknown 2
    fix_rounds_review: total 1, n 2, unknown 0
    misses_review: total unknown, n 0, unknown 2
    lanes_review: unknown 2
    fix_rounds_gate: total 1, n 2, unknown 0
    misses_gate: total unknown, n 0, unknown 2
    lanes_gate: unknown 2
    fix_rounds_ci: total 0, n 2, unknown 0
    misses_ci: total unknown, n 0, unknown 2
    fix_rounds_test: total 0, n 2, unknown 0
    misses_test: total unknown, n 0, unknown 2
    lanes_test: unknown 2
    lanes_with_miss: total unknown, n 0, unknown 2
    lanes_with_miss_not_ci: total unknown, n 0, unknown 2
    sample: taken 1, unknown 1
    leak: total 1, n 1, unknown 1
    recuts: total 0, n 1, unknown 1
  risk (none): lanes 1 (landed 1, abandoned 0)
    lanes_build: unknown 1
    lanes_fix: unknown 1
    fix_rounds_review: total unknown, n 0, unknown 1
    misses_review: total unknown, n 0, unknown 1
    lanes_review: unknown 1
    fix_rounds_gate: total unknown, n 0, unknown 1
    misses_gate: total unknown, n 0, unknown 1
    lanes_gate: unknown 1
    fix_rounds_ci: total unknown, n 0, unknown 1
    misses_ci: total unknown, n 0, unknown 1
    fix_rounds_test: total unknown, n 0, unknown 1
    misses_test: total unknown, n 0, unknown 1
    lanes_test: unknown 1
    lanes_with_miss: total unknown, n 0, unknown 1
    lanes_with_miss_not_ci: total unknown, n 0, unknown 1
    sample: unknown 1
    leak: total unknown, n 0, unknown 1
    recuts: total unknown, n 0, unknown 1
B tag:unused: lanes 0 (landed 0, abandoned 0)
  wall_seconds: median unknown, n 0, unknown 0
  fix_rounds: median unknown, n 0, unknown 0
  blocking: median unknown, n 0, unknown 0
  files: median unknown, n 0, unknown 0
  added: median unknown, n 0, unknown 0
  deleted: median unknown, n 0, unknown 0
  build: unknown 0
  fix: unknown 0
  review: unknown 0
  test: unknown 0
  gate: unknown 0
  land: unknown 0
exit 0
```

### E-STATS-07 — stage figures by choice and lanes with a miss

Setup: as `recorded`, but its release commits record these four lanes instead of its four. Each lane states fix `sonnet-5.5/medium` unless noted, land `haiku-5.5/low` and risk `normal`, and no size or re-cut lines. Counts are given for `review`, `gate`, `ci`, `test`.
- Lane 1, dated 2026-12-10, landed: 90 s, build `sonnet-5.5/medium`, sample `taken`, review `sonnet-5.5/high`, gate `opus-5.5/high`, test `sonnet-5.5/medium`. Fix rounds `1`, `1`, `0`, `0` (2 in all), blocking `2`, `1`, `0`, `0` (3), misses `0`, `1`, `0`, `0`.
- Lane 2, dated 2026-12-11, landed: 60 s, build `sonnet-5.5/medium`, sample `none`, review `opus-5.5/medium`, gate `none`, test `sonnet-5.5/medium`. Fix rounds `0`, `0`, `0`, `1` (1), blocking `0`, `0`, `0`, `1` (1), misses `0`, `0`, `0`, `1`.
- Lane 3, dated 2026-12-12, landed: 40 s, build `sonnet-5.5/high`, sample `taken`, review `sonnet-5.5/high`, gate `opus-5.5/high`, test `none`. Fix rounds `0`, `0`, `1`, `0` (1), blocking `0`, `0`, `1`, `0` (1), misses `0`, `0`, `1`, `0`.
- Lane 4, dated 2026-12-13, abandoned: 30 s, build `sonnet-5.5/medium`, fix `sonnet-5.5/high`, no sample line, review `sonnet-5.5/high`, gate `none`, test `none`. Fix rounds `2`, `0`, `0`, `0` (2), blocking `2`, `0`, `0`, `0` (2), no misses lines.

```console
$ aco stats 2026-12-10..2026-12-13 tag:unused
A 2026-12-10..2026-12-13: lanes 4 (landed 3, abandoned 1)
  wall_seconds: median 50, n 4, unknown 0
  fix_rounds: median 1.5, n 4, unknown 0
  blocking: median 1.5, n 4, unknown 0
  files: median unknown, n 0, unknown 4
  added: median unknown, n 0, unknown 4
  deleted: median unknown, n 0, unknown 4
  build: sonnet-5.5/medium 3, sonnet-5.5/high 1, unknown 0
  fix: sonnet-5.5/medium 3, sonnet-5.5/high 1, unknown 0
  review: sonnet-5.5/high 3, opus-5.5/medium 1, unknown 0
  test: none 2, sonnet-5.5/medium 2, unknown 0
  gate: none 2, opus-5.5/high 2, unknown 0
  land: haiku-5.5/low 4, unknown 0
  risk normal: lanes 4 (landed 3, abandoned 1)
    lanes_build: sonnet-5.5/medium 3, sonnet-5.5/high 1, unknown 0
    fix_rounds_build sonnet-5.5/medium: total 5, n 3, unknown 0
    misses_build sonnet-5.5/medium: total 2, n 2, unknown 1
    lanes_with_miss_build sonnet-5.5/medium: total 2, n 2, unknown 1
    lanes_with_miss_not_ci_build sonnet-5.5/medium: total 2, n 2, unknown 1
    blocking_build sonnet-5.5/medium: total 6, n 3, unknown 0
    leak_build sonnet-5.5/medium: total 1, n 1, unknown 1
    fix_rounds_build sonnet-5.5/high: total 1, n 1, unknown 0
    misses_build sonnet-5.5/high: total 1, n 1, unknown 0
    lanes_with_miss_build sonnet-5.5/high: total 1, n 1, unknown 0
    lanes_with_miss_not_ci_build sonnet-5.5/high: total 0, n 1, unknown 0
    blocking_build sonnet-5.5/high: total 1, n 1, unknown 0
    leak_build sonnet-5.5/high: total 0, n 1, unknown 0
    lanes_fix: sonnet-5.5/medium 3, sonnet-5.5/high 1, unknown 0
    fix_rounds_fix sonnet-5.5/medium: total 4, n 3, unknown 0
    misses_fix sonnet-5.5/medium: total 3, n 3, unknown 0
    lanes_with_miss_fix sonnet-5.5/medium: total 3, n 3, unknown 0
    lanes_with_miss_not_ci_fix sonnet-5.5/medium: total 2, n 3, unknown 0
    blocking_fix sonnet-5.5/medium: total 5, n 3, unknown 0
    leak_fix sonnet-5.5/medium: total 1, n 2, unknown 0
    fix_rounds_fix sonnet-5.5/high: total 2, n 1, unknown 0
    misses_fix sonnet-5.5/high: total unknown, n 0, unknown 1
    lanes_with_miss_fix sonnet-5.5/high: total unknown, n 0, unknown 1
    lanes_with_miss_not_ci_fix sonnet-5.5/high: total unknown, n 0, unknown 1
    blocking_fix sonnet-5.5/high: total 2, n 1, unknown 0
    leak_fix sonnet-5.5/high: total unknown, n 0, unknown 1
    fix_rounds_review: total 3, n 4, unknown 0
    misses_review: total 0, n 3, unknown 1
    lanes_review: sonnet-5.5/high 3, opus-5.5/medium 1, unknown 0
    fix_rounds_review sonnet-5.5/high: total 3, n 3, unknown 0
    misses_review sonnet-5.5/high: total 0, n 2, unknown 1
    lanes_with_miss_review sonnet-5.5/high: total 2, n 2, unknown 1
    lanes_with_miss_not_ci_review sonnet-5.5/high: total 1, n 2, unknown 1
    blocking_review sonnet-5.5/high: total 4, n 3, unknown 0
    leak_review sonnet-5.5/high: total 1, n 2, unknown 1
    fix_rounds_review opus-5.5/medium: total 0, n 1, unknown 0
    misses_review opus-5.5/medium: total 0, n 1, unknown 0
    lanes_with_miss_review opus-5.5/medium: total 1, n 1, unknown 0
    lanes_with_miss_not_ci_review opus-5.5/medium: total 1, n 1, unknown 0
    blocking_review opus-5.5/medium: total 0, n 1, unknown 0
    leak_review opus-5.5/medium: total unknown, n 0, unknown 0
    fix_rounds_gate: total 1, n 4, unknown 0
    misses_gate: total 1, n 3, unknown 1
    lanes_gate: none 2, opus-5.5/high 2, unknown 0
    fix_rounds_gate none: total 0, n 2, unknown 0
    misses_gate none: total 0, n 1, unknown 1
    lanes_with_miss_gate none: total 1, n 1, unknown 1
    lanes_with_miss_not_ci_gate none: total 1, n 1, unknown 1
    blocking_gate none: total 0, n 2, unknown 0
    leak_gate none: total unknown, n 0, unknown 1
    fix_rounds_gate opus-5.5/high: total 1, n 2, unknown 0
    misses_gate opus-5.5/high: total 1, n 2, unknown 0
    lanes_with_miss_gate opus-5.5/high: total 1, n 2, unknown 0
    lanes_with_miss_not_ci_gate opus-5.5/high: total 0, n 2, unknown 0
    blocking_gate opus-5.5/high: total 1, n 2, unknown 0
    leak_gate opus-5.5/high: total 1, n 2, unknown 0
    fix_rounds_ci: total 1, n 4, unknown 0
    misses_ci: total 1, n 3, unknown 1
    fix_rounds_test: total 1, n 4, unknown 0
    misses_test: total 1, n 3, unknown 1
    lanes_test: none 2, sonnet-5.5/medium 2, unknown 0
    fix_rounds_test none: total 0, n 2, unknown 0
    misses_test none: total 0, n 1, unknown 1
    lanes_with_miss_test none: —
    lanes_with_miss_not_ci_test none: —
    blocking_test none: total 0, n 2, unknown 0
    leak_test none: total 0, n 1, unknown 1
    fix_rounds_test sonnet-5.5/medium: total 1, n 2, unknown 0
    misses_test sonnet-5.5/medium: total 1, n 2, unknown 0
    lanes_with_miss_test sonnet-5.5/medium: —
    lanes_with_miss_not_ci_test sonnet-5.5/medium: —
    blocking_test sonnet-5.5/medium: total 1, n 2, unknown 0
    leak_test sonnet-5.5/medium: total 1, n 1, unknown 0
    lanes_with_miss: total 3, n 3, unknown 1
    lanes_with_miss_not_ci: total 2, n 3, unknown 1
    sample: taken 2, none 1, unknown 1
    leak: total 1, n 2, unknown 1
    recuts: total unknown, n 0, unknown 4
B tag:unused: lanes 0 (landed 0, abandoned 0)
  wall_seconds: median unknown, n 0, unknown 0
  fix_rounds: median unknown, n 0, unknown 0
  blocking: median unknown, n 0, unknown 0
  files: median unknown, n 0, unknown 0
  added: median unknown, n 0, unknown 0
  deleted: median unknown, n 0, unknown 0
  build: unknown 0
  fix: unknown 0
  review: unknown 0
  test: unknown 0
  gate: unknown 0
  land: unknown 0
exit 0
$ aco stats 2026-12-10..2026-12-13 tag:unused --json | jq -c '.a.risks[0] | {by_choice, stages, lanes_with_miss, lanes_with_miss_not_ci}'
{"by_choice":{"build":{"sonnet-5.5/medium":{"lanes":3,"fix_rounds":{"total":5,"n":3,"unknown":0},"misses":{"total":2,"n":2,"unknown":1},"lanes_with_miss":{"total":2,"n":2,"unknown":1},"lanes_with_miss_not_ci":{"total":2,"n":2,"unknown":1},"blocking":{"total":6,"n":3,"unknown":0},"leak":{"total":1,"n":1,"unknown":1}},"sonnet-5.5/high":{"lanes":1,"fix_rounds":{"total":1,"n":1,"unknown":0},"misses":{"total":1,"n":1,"unknown":0},"lanes_with_miss":{"total":1,"n":1,"unknown":0},"lanes_with_miss_not_ci":{"total":0,"n":1,"unknown":0},"blocking":{"total":1,"n":1,"unknown":0},"leak":{"total":0,"n":1,"unknown":0}}},"fix":{"sonnet-5.5/high":{"lanes":1,"fix_rounds":{"total":2,"n":1,"unknown":0},"misses":{"total":null,"n":0,"unknown":1},"lanes_with_miss":{"total":null,"n":0,"unknown":1},"lanes_with_miss_not_ci":{"total":null,"n":0,"unknown":1},"blocking":{"total":2,"n":1,"unknown":0},"leak":{"total":null,"n":0,"unknown":1}},"sonnet-5.5/medium":{"lanes":3,"fix_rounds":{"total":4,"n":3,"unknown":0},"misses":{"total":3,"n":3,"unknown":0},"lanes_with_miss":{"total":3,"n":3,"unknown":0},"lanes_with_miss_not_ci":{"total":2,"n":3,"unknown":0},"blocking":{"total":5,"n":3,"unknown":0},"leak":{"total":1,"n":2,"unknown":0}}}},"stages":{"review":{"fix_rounds":{"total":3,"n":4,"unknown":0},"misses":{"total":0,"n":3,"unknown":1},"by_choice":{"sonnet-5.5/high":{"lanes":3,"fix_rounds":{"total":3,"n":3,"unknown":0},"misses":{"total":0,"n":2,"unknown":1},"lanes_with_miss":{"total":2,"n":2,"unknown":1},"lanes_with_miss_not_ci":{"total":1,"n":2,"unknown":1},"blocking":{"total":4,"n":3,"unknown":0},"leak":{"total":1,"n":2,"unknown":1}},"opus-5.5/medium":{"lanes":1,"fix_rounds":{"total":0,"n":1,"unknown":0},"misses":{"total":0,"n":1,"unknown":0},"lanes_with_miss":{"total":1,"n":1,"unknown":0},"lanes_with_miss_not_ci":{"total":1,"n":1,"unknown":0},"blocking":{"total":0,"n":1,"unknown":0},"leak":{"total":null,"n":0,"unknown":0}}}},"gate":{"fix_rounds":{"total":1,"n":4,"unknown":0},"misses":{"total":1,"n":3,"unknown":1},"by_choice":{"none":{"lanes":2,"fix_rounds":{"total":0,"n":2,"unknown":0},"misses":{"total":0,"n":1,"unknown":1},"lanes_with_miss":{"total":1,"n":1,"unknown":1},"lanes_with_miss_not_ci":{"total":1,"n":1,"unknown":1},"blocking":{"total":0,"n":2,"unknown":0},"leak":{"total":null,"n":0,"unknown":1}},"opus-5.5/high":{"lanes":2,"fix_rounds":{"total":1,"n":2,"unknown":0},"misses":{"total":1,"n":2,"unknown":0},"lanes_with_miss":{"total":1,"n":2,"unknown":0},"lanes_with_miss_not_ci":{"total":0,"n":2,"unknown":0},"blocking":{"total":1,"n":2,"unknown":0},"leak":{"total":1,"n":2,"unknown":0}}}},"ci":{"fix_rounds":{"total":1,"n":4,"unknown":0},"misses":{"total":1,"n":3,"unknown":1},"by_choice":null},"test":{"fix_rounds":{"total":1,"n":4,"unknown":0},"misses":{"total":1,"n":3,"unknown":1},"by_choice":{"none":{"lanes":2,"fix_rounds":{"total":0,"n":2,"unknown":0},"misses":{"total":0,"n":1,"unknown":1},"lanes_with_miss":null,"lanes_with_miss_not_ci":null,"blocking":{"total":0,"n":2,"unknown":0},"leak":{"total":0,"n":1,"unknown":1}},"sonnet-5.5/medium":{"lanes":2,"fix_rounds":{"total":1,"n":2,"unknown":0},"misses":{"total":1,"n":2,"unknown":0},"lanes_with_miss":null,"lanes_with_miss_not_ci":null,"blocking":{"total":1,"n":2,"unknown":0},"leak":{"total":1,"n":1,"unknown":0}}}}},"lanes_with_miss":{"total":3,"n":3,"unknown":1},"lanes_with_miss_not_ci":{"total":2,"n":3,"unknown":1}}
exit 0
```

Arithmetic for E-STATS-07. L1 to L4 are the four lanes; "?" means L4 states no misses lines.

| stage choice | lanes | own fix rounds | own misses | stages after | lanes_with_miss | lanes_with_miss_not_ci |
|---|---|---|---|---|---|---|
| review sonnet-5.5/high | L1, L3, L4 = 3 | 1+0+2 = 3, n 3 | 0+0, L4 ? = 0, n 2, u 1 | gate, ci, test | L1 1 (gate), L3 1 (ci), L4 ? = 2, n 2, u 1 | L1 1, L3 0, L4 ? = 1, n 2, u 1 |
| review opus-5.5/medium | L2 = 1 | 0, n 1 | 0, n 1 | gate, ci, test | L2 1 (test) = 1, n 1 | L2 1 = 1, n 1 |
| gate none | L2, L4 = 2 | 0+0 = 0, n 2 | L2 0, L4 ? = 0, n 1, u 1 | ci, test | L2 1 (test), L4 ? = 1, n 1, u 1 | L2 1, L4 ? = 1, n 1, u 1 |
| gate opus-5.5/high | L1, L3 = 2 | 1+0 = 1, n 2 | 1+0 = 1, n 2 | ci, test | L1 0 (its gate miss is not after the gate), L3 1 (ci) = 1, n 2 | L1 0, L3 0 = 0, n 2 |
| test none | L3, L4 = 2 | 0+0 = 0, n 2 | L3 0, L4 ? = 0, n 1, u 1 | none | — | — |
| test sonnet-5.5/medium | L1, L2 = 2 | 0+1 = 1, n 2 | 0+1 = 1, n 2 | none | — | — |
| block | 4 | stage lines | stage lines | gate, ci, test | L1 1, L2 1, L3 1, L4 ? = 3, n 3, u 1 | L1 1, L2 1, L3 0, L4 ? = 2, n 3, u 1 |

| build or fix choice | lanes | fix rounds | misses at gate, ci, test | lanes_with_miss | lanes_with_miss_not_ci | blocking | leak |
|---|---|---|---|---|---|---|---|
| build sonnet-5.5/medium | L1, L2, L4 = 3 | 2+1+2 = 5, n 3 | L1 1, L2 1, L4 ? = 2, n 2, u 1 | L1 1, L2 1, L4 ? = 2, n 2, u 1 | L1 1, L2 1, L4 ? = 2, n 2, u 1 | 3+1+2 = 6, n 3 | L1 1 (taken), L2 none adds nothing, L4 ? (no sample) = 1, n 1, u 1 |
| build sonnet-5.5/high | L3 = 1 | 1, n 1 | 1 (ci), n 1 | 1, n 1 | 0, n 1 | 1, n 1 | L3 0 (taken) = 0, n 1 |
| fix sonnet-5.5/medium | L1, L2, L3 = 3 | 2+1+1 = 4, n 3 | 1+1+1 = 3, n 3 | 3, n 3 | L1 1, L2 1, L3 0 = 2, n 3 | 3+1+1 = 5, n 3 | L1 1, L3 0, L2 adds nothing = 1, n 2 |
| fix sonnet-5.5/high | L4 = 1 | 2, n 1 | L4 ?: unknown, n 0, u 1 | unknown, n 0, u 1 | unknown, n 0, u 1 | 2, n 1 | L4 ?: unknown, n 0, u 1 |

| stage choice | blocking (the stage's own) | leak |
|---|---|---|
| review sonnet-5.5/high | L1 2, L3 0, L4 2 = 4, n 3 | L1 1, L3 0, L4 ? = 1, n 2, u 1 |
| review opus-5.5/medium | L2 0 = 0, n 1 | L2 adds nothing: unknown, n 0, u 0 |
| gate none | L2 0, L4 0 = 0, n 2 | L2 adds nothing, L4 ? = unknown, n 0, u 1 |
| gate opus-5.5/high | L1 1, L3 0 = 1, n 2 | L1 1, L3 0 = 1, n 2 |
| test none | L3 0, L4 0 = 0, n 2 | L3 0, L4 ? = 0, n 1, u 1 |
| test sonnet-5.5/medium | L1 0, L2 1 = 1, n 2 | L1 1, L2 adds nothing = 1, n 1 |

Group figures:
- `wall_seconds`: 30, 40, 60, 90 gives a median of 50.
- `fix_rounds`: 1, 1, 2, 2 gives 1.5.
- `blocking`: 1, 1, 2, 3 gives 1.5.
- `sample`: `taken` for L1, L3, `none` for L2, no line for L4 gives `taken 2, none 1, unknown 1`; `leak`: L1 1, L3 0 (L4 unknown, L2 adds nothing) gives total 1, n 2, unknown 1.
- Ties in a `lanes_<stage>` line sort by name: `none` before `opus-5.5/high` and before `sonnet-5.5/medium`.
