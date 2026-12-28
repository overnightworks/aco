# Body block

The `aco` fenced TOML block inside a work item's body: the one grammar
`aco board`, `aco next`, issue-mode `aco claim`, `aco cut`, `aco rulings` and
`aco check` read a work item from. This file owns the block's shape, its
defect sentences, and the two verdicts a body can carry (`malformed`,
`incomplete`). The commands appear here only as far as they make the contract
visible; each command's own spec owns its flags and its other output and cites
these IDs instead of restating them.

Every defect sentence below is printed by `aco check -` on stderr, one
line per defect, and by a reader as the item's own reason (BODY-50..BODY-52).
`<n>` is an item number, `<path>` a repository-relative path, `<keys>` the
empty projection keys, comma-joined in the order `Now, Next, Done when`,
`<line>` a 1-based line number counted as `str.splitlines` counts lines, `<header>`
a bracketed table header alone, as written, with no surrounding space and no comment.

## Behavior table

| body state \ trigger | `aco check -` | `aco board` | `aco claim <n>` |
|---|---|---|---|
| no `aco` fence | BODY-01 | BODY-50 | BODY-52 |
| fence opened, never closed | BODY-02 | BODY-50 | BODY-52 |
| two `aco` fences | BODY-03 | BODY-50 | BODY-52 |
| fence content is not TOML | BODY-04 | BODY-50 | BODY-52 |
| block quoted inside a documentation fence | BODY-05 | BODY-50 | BODY-52 |
| valid block, prose around it | BODY-06, BODY-07 | — | — |
| `version` missing or not `1` | BODY-08, BODY-09 | BODY-50 | BODY-52 |
| `now`/`next`/`done_when` missing or not a string | BODY-10, BODY-11 | BODY-50 | BODY-52 |
| every projection key present, one or more empty | BODY-12 | BODY-51 | BODY-52 |
| unknown top-level key | BODY-13 | BODY-50 | BODY-52 |
| `[record]` under `storage = "github"` | BODY-15 | BODY-50 | BODY-52 |
| `[record]` under `storage = "state-ref"` | BODY-16..BODY-20 | — | — |
| `wait` defective | BODY-21..BODY-24, BODY-112, BODY-113 | BODY-50 | BODY-52 |
| `handover` defective | BODY-114..BODY-117 | BODY-50 | BODY-52 |
| `step` valid or defective | BODY-122..BODY-128, BODY-144, BODY-145, BODY-182, BODY-183 | BODY-50 (defective only) | BODY-52 (defective only) |
| `attempt` valid or defective | BODY-129..BODY-137, BODY-158..BODY-162, BODY-170..BODY-176 | BODY-50 (defective only) | BODY-52 (defective only) |
| `said_twice` valid or defective | BODY-146..BODY-157, BODY-169 | BODY-50 (defective only) | BODY-52 (defective only) |
| `caller` valid or defective | BODY-164..BODY-168 | BODY-50 (defective only) | BODY-52 (defective only) |
| `[[expectation]]` defective | BODY-25..BODY-33 | BODY-50 | BODY-52 |
| card field defective | BODY-34, BODY-36..BODY-42 | BODY-50 | BODY-52 |
| `question` of exactly 160 characters | BODY-35 | — | — |
| option line defective | BODY-69..BODY-84, BODY-86, BODY-87, BODY-90, BODY-91, BODY-93, BODY-101, BODY-102, BODY-107, BODY-108, BODY-139, BODY-140, BODY-142, BODY-178..BODY-180 | BODY-50 | BODY-52 |
| complete option line, open or ruled | BODY-85, BODY-89, BODY-138, BODY-141, BODY-177, BODY-181 | — | — |
| option line ruled `other` | BODY-92 | — | — |
| an open option line with its head | BODY-94 | — | — |
| an open or returned option line breaking line 14's card rules | BODY-95..BODY-99 | BODY-50 | BODY-52 |
| an open or returned option line keeping them, a ruled line | BODY-100 | — | — |
| a ruled option line without `asked_on`, and the card hash with or without it | BODY-103 | — | — |
| a rewrite of a block carrying expectation lines | BODY-88, BODY-143 | — | — |
| a withdrawn line | BODY-104 | — | — |
| a withdrawn line defective | BODY-105, BODY-106 | BODY-50 | BODY-52 |
| `[[slice]]` defective | BODY-43..BODY-48, BODY-65 | BODY-50 | BODY-52 |
| a `[[slice]]` title holding a display control (`docs/specs/next.spec.md`) | BODY-63 | BODY-64 | BODY-64 |
| a `[[slice]]` `done_when` holding a display control | BODY-66 | BODY-64 | BODY-64 |
| `slice = []` | BODY-49, BODY-67 | — | — |
| a key or message of any defect holding a display control | BODY-68 | BODY-68 | BODY-68 |
| `scope` defective | BODY-53..BODY-56, BODY-111 | BODY-50 | BODY-52 |
| `size` valid or defective | BODY-57..BODY-59 | BODY-50 (defective only) | BODY-52 (defective only) |
| `whole` valid or defective | BODY-60..BODY-62 | BODY-50 (defective only) | BODY-52 (defective only) |
| `planned_at_first_cut` valid or defective | BODY-118..BODY-121 | BODY-50 (defective only) | BODY-52 (defective only) |
| a block table header outside every fence | BODY-109, BODY-163 | BODY-50 | BODY-52 |
| complete valid block | BODY-14 | — | — |

## Fence and surroundings

Decided by the head.

- BODY-01: A body with no `aco` fence makes `aco check -` print `body malformed: aco: no aco block` on stderr, exit `2` — never a sentence about another grammar.
- BODY-02: A body whose `aco` fence is opened and never closed makes `aco check -` print `body malformed: aco: unclosed aco block` on stderr, exit `2`.
- BODY-03: A body with two `aco` fences makes `aco check -` print `body malformed: aco: multiple aco blocks; exactly one is allowed` on stderr, exit `2`.
- BODY-04: A fence whose content is not TOML makes `aco check -` print `body malformed: aco: aco block is not valid TOML: <reason>` on stderr, exit `2`.
- BODY-05: An `aco` fence quoted inside a longer documentation fence is not the item's block, so a body carrying only that one prints `body malformed: aco: no aco block`, exit `2`.
- BODY-06: Prose beside the block — headings, a `Blocked by: nichts` line, another tool's section — carries no contract: prose plus one complete block prints `body ok`, exit `0`, except BODY-109.
- BODY-07: A block whose lines end in CRLF is read like any other: a complete CRLF body prints `body ok`, exit `0`; a rewrite keeps CRLF but re-renders the block's fields canonically, not byte-for-byte.
- BODY-109: A header line (BODY-110) outside every fence prints `body malformed: aco: <header> on line <line> is outside the aco block` per line in body order, exit `2`, after BODY-01..04, alone (see E-BODY-20).
- BODY-110: A header line: `[[expectation]]`, `[[expectation.option]]`, `[[slice]]` or a table header BODY-163 lists, up to 3 spaces before, blanks within and after, a `#` comment.
- BODY-163: The table headers BODY-109 refuses outside every fence: `[record]`, `[caller]`, `[attempt]`, `[said_twice]` and `[said_twice.words]`.

## Projection keys

Decided by the head.

- BODY-08: A block without `version` prints `body malformed: version: version is required and must be 1` on stderr, exit `2`.
- BODY-09: A block whose `version` is any value but the integer `1` prints `body malformed: version: version must be exactly 1` on stderr, exit `2`.
- BODY-10: A block missing `now`, `next` or `done_when` prints one `body malformed: <key>: <key> is required` line per missing key on stderr, exit `2`.
- BODY-11: A block whose `now`, `next` or `done_when` is not a string prints `body malformed: <key>: <key> must be a string` on stderr, exit `2`.
- BODY-12: A block whose projection keys are present but not all filled is valid but unfilled: `aco check -` prints `body incomplete: <keys>` on stderr, exit `2` (see E-BODY-02).
- BODY-13: A top key no section of this file names, or `record` under `storage = "github"` (BODY-15), is `unknown top-level key`, exit 2.
- BODY-14: A block whose three projection keys are all non-empty and whose optional tables are valid prints `body ok` on stdout, exit `0`, with nothing on stderr (see E-BODY-01).

## `[record]`, the state-ref item identity

Decided by the head.

- BODY-15: Under `storage = "github"` a `[record]` table is an unknown key: `aco check -` prints `body malformed: record: unknown top-level key record` on stderr, exit `2`.
- BODY-16: Under `storage = "state-ref"` a `[record]` carrying `title`, `state`, `created_at`, `updated_at` is valid: `aco check -` prints `body ok`, exit `0` (see E-BODY-05).
- BODY-17: A `[record]` whose `state` is neither `open` nor `closed` prints `body malformed: record.state: record.state must be open or closed` on stderr, exit `2`.
- BODY-18: A `[record]` with `state = "closed"` and no `closed_at` prints `body malformed: record.closed_at: record.closed_at is required when record.state is closed`, exit `2`.
- BODY-19: A `[record]` timestamp that is not an RFC 3339 UTC instant prints `body malformed: record.created_at: record.created_at must be an RFC 3339 UTC timestamp`, exit `2`.
- BODY-20: A `[record]` key outside the ten allowed keys prints `body malformed: record.<key>: unknown key record.<key>`, exit `2`.

## `wait`

Ruled by the operator.

- BODY-21: A `wait` that is not a table prints `body malformed: wait: wait must be a table` on stderr, exit `2`.
- BODY-22: A `wait` naming none or more than one of `operator`, `until`, `trigger` prints `body malformed: wait: wait must name exactly one of operator, until, trigger`, exit `2`.
- BODY-23: A `wait.since` that is missing or not a TOML local date prints `body malformed: wait.since: wait.since must be a TOML local date`, exit `2`.
- BODY-24: A `wait` key outside `operator`, `until`, `trigger` and `since` prints `body malformed: wait.<key>: unknown key wait.<key>` on stderr, exit `2`.
- BODY-112: A blank or non-string `wait.operator` or `wait.trigger` prints `body malformed: wait.<key>: wait.<key> must be a non-empty string`, exit `2`.
- BODY-113: A `wait.until` that is not a TOML local date prints `body malformed: wait.until: wait.until must be a TOML local date`, exit `2`.

## `handover`

Decided by the head.

- BODY-114: A `handover` that is not a table prints `body malformed: handover: handover must be a table` on stderr, exit `2`; the table is `aco handover`'s record (see HANDOVER-04).
- BODY-115: A blank, non-string or multi-line `handover.from`, `handover.to` or `handover.reason` prints `body malformed: handover.<key>: handover.<key> must be a non-empty one-line string`, exit `2`.
- BODY-116: A `handover.on` that is missing or not a TOML local date prints `body malformed: handover.on: handover.on must be a TOML local date`, exit `2`.
- BODY-117: A `handover` key outside `from`, `to`, `reason` and `on` prints `body malformed: handover.<key>: unknown key handover.<key>` on stderr, exit `2`.

## `[[expectation]]`

Ruled by the operator.

- BODY-25: An `expectation` key that is not an array of tables prints `body malformed: expectation: expectation must be an array of tables` on stderr, exit `2`.
- BODY-26: An `[[expectation]]` entry that is not a table prints `body malformed: expectation[0]: expectation[0] must be a table` on stderr, exit `2`.
- BODY-27: An entry whose `text` is missing, blank or not a string prints `body malformed: expectation[0].text: expectation[0].text must be a non-empty string`, exit `2`.
- BODY-28 (retired).
- BODY-29: A yes/no entry carrying neither `ruling` nor `ruled_on` prints `body malformed: expectation[0]: expectation[0] is an open yes/no line; write an option card`, exit `2` (see E-BODY-18).
- BODY-30 (retired).
- BODY-31: A yes/no entry whose `ruling` is not `yes`, `no` or `later` prints `body malformed: expectation[0].ruling: expectation[0].ruling must be yes, no, or later`, exit `2`.
- BODY-32: A ruled entry whose `ruled_on` is not a TOML local date prints `body malformed: expectation[0].ruled_on: expectation[0].ruled_on must be a TOML local date`, exit `2`.
- BODY-33: An entry key its form does not know (a yes/no line: the six keys above) prints `body malformed: expectation[0].<key>: unknown key expectation[0].<key>`, exit `2`; BODY-79/83/84 come first.

## The card fields `question`, `example`, `picture`

Ruled by the operator.

- BODY-34: A `question` longer than 160 characters prints `body malformed: expectation[0].question: expectation[0].question must be at most 160 characters` on stderr, exit `2`.
- BODY-35: A `question` of exactly 160 characters is inside the bound: `aco check -` prints `body ok` on stdout, exit `0`.
- BODY-36: An `example` that is blank or not a string prints `body malformed: expectation[0].example: expectation[0].example must be a non-empty string` on stderr, exit `2`.
- BODY-37: A `picture` whose text does not start with `<svg` prints `body malformed: expectation[0].picture: expectation[0].picture must be inline SVG rooted at <svg>`, exit `2`.
- BODY-38: A `picture` over 8192 bytes prints `body malformed: expectation[0].picture: expectation[0].picture must be at most 8192 bytes` on stderr, exit `2`.
- BODY-39: A `picture` containing `<script` in any casing prints `body malformed: expectation[0].picture: expectation[0].picture must not contain <script>`, exit `2`.
- BODY-40: A `picture` carrying an event-handler attribute prints `body malformed: expectation[0].picture: expectation[0].picture must not contain an event-handler attribute`, exit `2`.
- BODY-41: A `picture` whose `href` or `xlink:href` does not start with `#` prints `body malformed: expectation[0].picture: expectation[0].picture must not reference an href outside the document`, exit `2`.
- BODY-42: A `picture` matching two refused contents names the earlier one in the order `<script>, <foreignObject>, on…=, javascript:, data:, href, animated href, url(), <iframe>, <embed>, <object>, srcdoc`.

## Option lines

Ruled by the operator.

An entry carrying `withdrawn_on` is a withdrawn line (BODY-104..BODY-106);
otherwise one carrying `option` is an option line; any other is a ruled yes/no
line, read-only history judged by BODY-26..BODY-42. Its keys, in the order a rewrite
writes them:

- `text`, then `asked_on` (a TOML local date: today's UTC date when the head asked the line, as `ruled_on` is dated, required until it is ruled, never covered by the card hash; the head writes it with the card, or the `ask` tool writes today's UTC date, and aco never changes it, and a line sent back and asked again carries the day it is asked again), then optionally `asked_by` (the role that asked, an opaque name of BODY-141's limits, never covered by the card hash, kept on a ruled line), then the decided state `ruling`, `ruled_on`, `card_hash`, `via` (all four, or none while open), and `other` exactly when `ruling` is `other`, then `returned_on` and an optional `returned_note` while the line is open and with its head;
- `question`, `problem`, `decision_kind`, `area`, `topic`, `recommended`, `reason`, each required, and `picture` (TODAY) with its `caption`, each optional, then `recording` (the content hash of a stored recording the card presents) with its `rollback` (what is rolled back if he rejects the recording), optional and valid only together (BODY-138..BODY-140), then `attachments` (the content hashes of the files shown with the card, in their order), optional (BODY-177..BODY-181);
- 2 to 4 `[[expectation.option]]` tables, each `name`, `effect`, then at most one of `picture` with an optional `caption` and `same_as_today = true`, then `notice`, `cost`, `undo`, `undo_how`, `contract`.

`decision_kind` names what the choice puts at stake. Pick the first that fits, in this order:

- `data_risk`: stored data can be lost, exposed or corrupted, or security is weakened;
- `money`: something is paid or earned;
- `access`: who may see or do what, including a step only the operator can take;
- `release`: what goes live or is published, and when;
- `product`: what a person can do or sees happen;
- `technical`: how the work is built, with nothing a person notices;
- `wording`: only visible text changes.

`area` names the part of the product the line belongs to, in the operator's
words, for example `Song page`. Points of one card share it. `topic` names this
one decision in two to five words, for example `Song stays open`.

The options' letters are `A`..`D` by position and never stored; `<L>` below
is the present letters, for example `A, B`. A line ruled `other` is bound by
`other`, not by its `text` or options. Inside one entry the refusals print
in this order: `text`, `asked_on`, `asked_by`, decided state (BODY-108 right after its `ruled_on`), line keys, options, pictures, picture
budget, unknown keys, the card rules of BODY-95..BODY-99, and last BODY-87, only when no
other refusal fired.

- BODY-69: An `option` that is not an array of tables prints `body malformed: expectation[0].option: expectation[0].option must be an array of tables`, exit `2` (see E-BODY-11).
- BODY-70: Fewer than 2 or more than 4 options print `body malformed: expectation[0].option: expectation[0] must carry 2 to 4 options`, exit `2` (see E-BODY-11).
- BODY-71: An option that is not a table prints `body malformed: expectation[0].option[1]: expectation[0].option[1] must be a table`, exit `2` (see E-BODY-11).
- BODY-72: A missing line key other than `picture`, `caption`, `recording`, `rollback` and `attachments` prints `body malformed: expectation[0].<key>: expectation[0].<key> is required`, exit `2` (see E-BODY-11).
- BODY-73: An option missing a key prints `body malformed: expectation[0].option[1].<key>: expectation[0].option[1].<key> is required`, exit `2` (see E-BODY-11).
- BODY-74: A blank or non-string text key of the line or an option prints `body malformed: <field>: <field> must be a non-empty string`, exit `2`; a long `question` stays BODY-34 (see E-BODY-11).
- BODY-75: Another `decision_kind` prints `body malformed: expectation[0].decision_kind: expectation[0].decision_kind must be product, technical, data_risk, money, access, wording, or release` (see E-BODY-11).
- BODY-76: An `undo` other than `reversible` or `final` prints `body malformed: expectation[0].option[0].undo: expectation[0].option[0].undo must be reversible or final` (see E-BODY-11).
- BODY-77: A `recommended` that is not a present letter prints `body malformed: expectation[0].recommended: expectation[0].recommended must be one of <L>`, exit `2` (see E-BODY-11).
- BODY-78: A `ruling` outside <L> and `other` prints `body malformed: expectation[0].ruling: expectation[0].ruling must be one of <L>, or other`, exit `2`; a bad `ruled_on` keeps BODY-32 (see E-BODY-12).
- BODY-79: An `example` on an option line prints `body malformed: expectation[0].example: expectation[0].example does not belong on an option line`, exit `2`.
- BODY-80: An option's result breaking one rule prints that rule's sentence below, exit `2` (see E-BODY-11):
  - both `picture` and `same_as_today`: `body malformed: expectation[0].option[1].same_as_today: expectation[0].option[1] must carry at most one of picture and same_as_today = true`; an option with neither has no result picture and is `body ok`
  - `same_as_today` not `true`: `body malformed: expectation[0].option[1].same_as_today: expectation[0].option[1].same_as_today must be true`
  - a `caption` without a picture: `body malformed: expectation[0].option[1].caption: expectation[0].option[1].caption needs a picture beside it`
- BODY-107: A line `caption` without a line `picture` prints `body malformed: expectation[0].caption: expectation[0].caption needs a picture beside it`, exit `2` (see E-BODY-11).
- BODY-81: Every picture, TODAY's and each option's, keeps BODY-37..BODY-42 under its own path, as `expectation[0].option[0].picture must not contain <script>` (see E-BODY-11).
- BODY-82: All of a line's pictures over 16384 UTF-8 bytes together print `body malformed: expectation[0]: expectation[0] pictures must total at most 16384 bytes`, exit `2` (see E-BODY-11).
- BODY-83: An option-line key (`problem` to `attachments`) on a yes/no line prints `body malformed: expectation[0].<key>: expectation[0].<key> belongs to an option line; this line has none` (see E-BODY-11).
- BODY-84: An option key it does not know, `letter` included, prints `body malformed: expectation[0].option[0].<key>: unknown key expectation[0].option[0].<key>`, exit `2` (see E-BODY-11).
- BODY-85: A complete option line, open or ruled with its card's hash, prints `body ok` on stdout, exit `0`; one with no picture at all, TODAY's or any option's, is complete too (see E-BODY-10).
- BODY-86: A partial decided state prints exactly one sentence, by which keys it carries, exit `2`; a ruled line's `card_hash` must be `sha256:` and 64 lowercase hex digits (see E-BODY-12):
  - `ruling` without `ruled_on`: `body malformed: expectation[0].ruled_on: expectation[0] carries ruling without ruled_on`
  - `ruling` and `ruled_on`: `body malformed: expectation[0].card_hash: expectation[0] is ruled without card_hash`
  - `ruled_on`, no `ruling`: `body malformed: expectation[0].ruling: expectation[0] carries ruled_on without ruling`
  - `card_hash` alone: `body malformed: expectation[0].ruling: expectation[0] carries card_hash without ruling`
  - another `card_hash`: `body malformed: expectation[0].card_hash: expectation[0].card_hash must be sha256: followed by 64 lowercase hex digits`
  - `ruling`, `ruled_on` and `card_hash`: `body malformed: expectation[0].via: expectation[0] is ruled without via`
  - `via` alone: `body malformed: expectation[0].ruling: expectation[0] carries via without ruling`
- BODY-87: A ruled card edited later prints `body malformed: expectation[0].card_hash: expectation[0] was edited after its ruling; a changed ruling is a new line` until reverted (see E-BODY-13).
- BODY-88: A rewrite writes each present key in the order above, `withdrawn_on` right after `text`, line keys before option tables; it re-reads alike, a second rewrite changes no byte, LF or CRLF.
- BODY-89: `card_hash` is `sha256:` and the SHA-256 hex of the shown card's present keys as compact, key-sorted UTF-8 JSON, the option tables under `options` (see E-BODY-10).
- BODY-90: A `via` other than `board`, `chat` or `default` prints `body malformed: expectation[0].via: expectation[0].via must be board, chat, or default`, exit `2` (see E-BODY-12).
- BODY-91: An `other` breaking one rule prints that rule's sentence below, exit `2`; it is checked after the rest of the decided state (see E-BODY-14):
  - `expectation[0].other is required when ruling is other`
  - `expectation[0].other belongs only to a line ruled other`
  - `expectation[0].other must be a non-empty string`

  Each is prefixed `body malformed: expectation[0].other: `.
- BODY-92: An option line ruled `other` with `ruled_on`, its card's `card_hash`, `via` and a non-empty `other` prints `body ok`, exit `0`; its card edited later prints BODY-87 (see E-BODY-14).
- BODY-93: A `returned_on` or `returned_note` breaking one rule prints that rule's sentence below, exit `2`; it is checked right after `other` (see E-BODY-15):
  - `expectation[0].<key> belongs only to an open line`
  - `expectation[0].returned_on must be a TOML local date`
  - `expectation[0].returned_note needs returned_on beside it`
  - `expectation[0].returned_note must be a non-empty string`

  Each is prefixed `body malformed: expectation[0].<key>: `.
- BODY-94: An open option line with a `returned_on` date and an optional non-empty `returned_note` prints `body ok`, exit `0`; neither key enters `card_hash`, so editing the card stays legal (see E-BODY-15).
- BODY-95: Judged on an open or returned option line: `question`, `problem`, `caption`, `area`, `topic`, `reason`, `rollback`, option `name`, `effect`, `caption`, `notice`, `cost`, `undo_how` (see E-BODY-16).
- BODY-96: A judged field holding one of the following prints `body malformed: <field>: <field> must not contain <what>`, exit `2` (see E-BODY-16):
  - `an issue number`: `#` and digits, as in `#13`
  - `a path`: a word starting `./`, `~/` or `/` and a letter, holding `://`, or with a `/` and a file name after it
  - `a file name`: a word ending `.py`, `.ts`, `.svelte`, `.js`, `.md`, `.toml`, `.json`, `.yml`, `.yaml`, `.html`, `.css` or `.sh`
  - `a backtick`
  - `a snake case name`: lower letters, `_`, lower letters or digits, as in `card_hash`
  - `a camel case name`: two or more lower letters, then an upper and a lower letter, as in `cardHash`
  - `a flag`: `--` and a letter at the start or after a space
- BODY-97: A `problem` or `rollback` of more than 20 words, split at white space, prints `body malformed: <field>: <field> must be at most 20 words`, exit `2` (see E-BODY-16).
- BODY-98: An option `name` of fewer than 2 or more than 5 words prints `body malformed: <field>: <field> must be 2 to 5 words`, exit `2` (see E-BODY-16).
- BODY-99: An `area`, `topic` or option `name` holding a line break, or a space at either end, prints `body malformed: <field>: <field> must be one line without spaces around it`, exit `2` (see E-BODY-16).
- BODY-100: `Ja/Nein`, `A/B/C`, `E-Mail`, `iPhone`, `v5.2` and `C#` break no rule; a ruled line, `contract`, `text`, a picture, `other` and `returned_note` are not judged: `body ok`, exit `0` (see E-BODY-16).
- BODY-101: An open or returned option line without `asked_on` prints `body malformed: expectation[0].asked_on: expectation[0].asked_on is required`, exit `2` (see E-BODY-17).
- BODY-102: An `asked_on` that is no TOML local date (a datetime too) prints `body malformed: expectation[0].asked_on: expectation[0].asked_on must be a TOML local date`, exit `2` (see E-BODY-17).
- BODY-103: A ruled option line may lack `asked_on`: `body ok`, exit `0`; its card hash is the same with and without the key, so BODY-87 never fires on it (see E-BODY-17).
- BODY-108: A ruled line whose `ruled_on` is before its `asked_on` prints `body malformed: expectation[0].ruled_on: expectation[0].ruled_on <date> is before asked_on <date>`, exit `2` (see E-BODY-17).
- BODY-138: A line carrying `recording` and `rollback`, open, returned or ruled, prints `body ok`, exit `0`; both keys are in the card hash (see E-BODY-24).
- BODY-139: `recording` without `rollback` prints `body malformed: expectation[0].rollback: expectation[0].rollback is required beside recording`, exit `2`; so does `rollback` alone, ruled or not (see E-BODY-24).
- BODY-140: A `recording` that is no content hash prints `body malformed: expectation[0].recording: expectation[0].recording must be sha256: followed by 64 lowercase hex digits`, exit `2` (see E-BODY-24).
- BODY-141: An option line carrying `asked_by`, an unpadded line of 1 to 512 characters, open, returned or ruled, prints `body ok`, exit `0`; its card hash is the same with and without the key (see E-BODY-25).
- BODY-142: Any other `asked_by` prints `body malformed: expectation[0].asked_by: expectation[0].asked_by must be one unpadded non-empty line of at most 512 characters`, exit `2` (see E-BODY-25).
- BODY-143: Every rewrite that keeps a line's state keeps its `asked_by` value for value, right after its `asked_on`, on a ruled line too (see E-BODY-25).

The card hash belongs to option lines and covers every key listed above except
the decided state. It never covers the item title, the index, `asked_on`, `asked_by`, `ruling`, `ruled_on`,
`card_hash`, `via`, `other`, `returned_on` or `returned_note`, and it reads parsed values, so TOML quoting, key order and line
endings cannot change it.

`rollback` is a line key and not an option key because a rejection in his own words picks no option, so the option keys cannot say what it takes back; `aco` refuses a recording without it. The check reads only the form of `recording`: whether the store holds that file is not the body's to say.

## Attachments of an option line

Decided by the head.

- BODY-177: An option line carrying `attachments`, a non-empty array of different content hashes, open, returned or ruled, with or without `recording`, prints `body ok`, exit `0` (see E-BODY-33).
- BODY-178: An empty or non-array `attachments` prints `body malformed: expectation[0].attachments: expectation[0].attachments must be a non-empty array of content hashes`, exit `2` (see E-BODY-33).
- BODY-179: An entry that is no content hash prints `body malformed: expectation[0].attachments: expectation[0].attachments entries must be sha256: followed by 64 lowercase hex digits`, exit `2` (see E-BODY-33).
- BODY-180: One naming a content hash twice prints `body malformed: expectation[0].attachments: expectation[0].attachments must not name a content hash twice`, exit `2` (see E-BODY-33).
- BODY-181: The card hash covers `attachments` in its order, so another order is another hash; a line without the key hashes as BODY-89 says, the key left out.

`attachments` stands beside `recording` and takes over none of its rules. The check reads only the form of `attachments`: whether the centre holds those files is not the body's to say.

## Withdrawn lines

Ruled by the operator.

A head withdraws a line nobody has ruled with `aco withdraw`
(`docs/specs/withdraw.spec.md`): the entry
keeps its place and its `text` and gains `withdrawn_on`, so every later line
keeps its index. Inside one entry the refusals print in this order: `text`,
`withdrawn_on`, then every other key in the order the entry writes them.

- BODY-104: An entry of `text` and a local-date `withdrawn_on`, nothing else, prints `body ok`, exit `0`, its index kept; BODY-29..33 and BODY-69..103 do not judge it (see E-BODY-19).
- BODY-105: Any other key beside them prints `body malformed: expectation[0].<key>: expectation[0].<key> does not belong on a withdrawn line`, one per key, exit `2` (see E-BODY-19).
- BODY-106: A `withdrawn_on` that is no TOML local date (a datetime too) prints `body malformed: expectation[0].withdrawn_on: expectation[0].withdrawn_on must be a TOML local date`, exit `2` (see E-BODY-19).

## `[[slice]]`

Decided by the head.

- BODY-43: A `slice` key that is not an array of tables prints `body malformed: slice: slice must be an array of tables` on stderr, exit `2`.
- BODY-44: A `[[slice]]` entry that is not a table prints `body malformed: slice[0]: slice[0] must be a table` on stderr, exit `2`.
- BODY-45: An entry whose `index` is missing, zero, negative or not an integer prints `body malformed: slice[0].index: slice[0].index must be a positive integer`, exit `2`.
- BODY-46: A second entry repeating an earlier `index` prints `body malformed: slice[1].index: slice[1].index duplicates slice index 4` on stderr, exit `2`.
- BODY-47: An entry whose `title` is missing, blank or not a string prints `body malformed: slice[0].title: slice[0].title must be a non-empty string`, exit `2`; one line only (BODY-63).
- BODY-63: A title holding a display control (NEXT-37) prints `body malformed: slice[0].title: slice[0].title of row <i> holds U+000B; a slice title stays on one line`, exit `2` (see E-BODY-06).
- BODY-64: BODY-63 applies wherever a body's shape is judged — `aco check -`, `aco check <n>`, `aco item new`, `aco item edit`; `board`/`next` keep reading a stored body, `next` naming its row (NEXT-32).
- BODY-48: An entry key outside `index`, `title`, `done_when` and `scope` prints `body malformed: slice[0].<key>: unknown key slice[0].<key>`, exit `2`; per-slice dependencies stay in the prose.
- BODY-65: An entry may carry `done_when`, its child's done-when (CUT-25); a blank or non-string one prints `body malformed: slice[0].done_when: slice[0].done_when must be a non-empty string` (E-BODY-07).
- BODY-66: A row `done_when` holding a display control prints `body malformed: slice[0].done_when: slice[0].done_when of row <i> holds U+000B; a slice done_when stays on one line`, exit `2`, as BODY-64.
- BODY-49: A block carrying `slice = []` is valid with nothing left to cut: `aco check -` prints `body ok`, exit `0`, and the empty table stays present in the body.
- BODY-67: A rewrite keeps `slice = []` among the top-level keys, ahead of the first `[[expectation]]` table, so a body whose last row was cut still prints `body ok` (see E-BODY-08).

## What a reader does with a defect

Ruled by the operator.

- BODY-50: An item whose body carries any defect above is named by `aco board` with its first defect sentence as its reason, `body malformed: <field>: <message>`, and is never proposed as a cut or a close.
- BODY-51: An item whose block is valid but carries an empty projection key is skipped by `aco next`, which names it `SKIPPED` with BODY-12's `body incomplete: <keys>`.
- BODY-52: Issue-mode `aco claim <n>` against such an item refuses before any write with the same sentence as a `body-contract` check, exit `2` (see E-BODY-03); under `state-ref` PIN-15 refuses, `unavailable`.
- BODY-68: Every sentence and `--json` field naming a malformed body's defect shows each display control as NEXT-37 does; all other text is byte for byte the same (see E-BODY-09).

## `scope`, the item's own files

Decided by the head.

- BODY-53: A block carrying `scope = ["README.md", "docs"]` is valid, and a `[[slice]]` row may carry its own `scope = ["docs"]` under the same grammar: `aco check -` prints `body ok`, exit `0`.
- BODY-54: `scope = []` prints `body malformed: scope: scope must name at least one path`, exit `2`; an empty `[[slice]]` row `scope` prints the `slice[0].scope` form. Absent `scope` means unknown, never empty.
- BODY-55: A `scope = ["/etc/passwd"]` entry fails the same way `claim --scope` would: `body malformed: scope: claim scope must be repository-relative: '/etc/passwd'`.
- BODY-111: A `scope = ["frontend/**"]` entry fails as CLM-38 does: `body malformed: scope: claim scope entries are paths or directories, not glob patterns: 'frontend/**'`.
- BODY-56: A valid `scope` renders sorted ahead of the first `[[expectation]]`/`[[slice]]` table — else TOML binds a bare key to the prior table — so a re-read names the same canonical `scope`.

## `size`, the item's own estimate class

Decided by the head.

- BODY-57: A block with no `size` key is valid: absence means "no estimate", never a default class, and `aco check -` prints `body ok`, exit `0`.
- BODY-58: `size = "S"`, `"M"`, or `"L"` is valid: `aco check -` prints `body ok`, exit `0`.
- BODY-59: A `size` outside `S`/`M`/`L` prints `body malformed: size: size must be S, M, or L`, exit `2`, the same sentence for every invalid shape.

  ```
  size = "XL"    # not one of S, M, L
  size = ["S"]   # a list, not a scalar
  size = {}      # a table, not a scalar
  ```

## `whole`, the item's own wide-scope justification

Ruled by the operator.

- BODY-60: A block with no `whole` key is valid: absence means no stored reason, never a default one, and `aco check -` prints `body ok`, exit `0`.
- BODY-61: `whole = "<reason>"` is valid for one non-empty line of at most 512 characters, unpadded, with no control character or display control (NEXT-37): `aco check -` prints `body ok`, exit `0`.
- BODY-62: A `whole` outside BODY-61, or not a string, prints `body malformed: whole: whole reason must be one bounded non-empty line`, exit `2`, the same sentence for every invalid shape.

  ```
  whole = ""
  whole = "   "
  whole = " one lock"
  whole = "one\nlock"
  whole = "one\u0007lock"
  whole = 1
  # any reason over 512 characters
  ```

## `planned_at_first_cut`, a container's planned count at its first cut

Ruled by the operator.

- BODY-118: A block with no `planned_at_first_cut` key is valid: an older container carries none, and `aco check -` prints `body ok`, exit `0`.
- BODY-119: `planned_at_first_cut = <n>` is valid for an integer `n` of at least 1 (`aco cut` writes it, CUT-45): `aco check -` prints `body ok`, exit `0`.
- BODY-120: Any other value (`0`, a negative integer, a boolean, a string, a float, an array) prints `body malformed: planned_at_first_cut: planned_at_first_cut must be a positive integer`, exit `2`.
- BODY-121: A rewrite of the block (BODY-07) keeps the key, ahead of `slice = []` and every table.

## `step`, the detail of a step only the operator can take

Decided by the head.

- BODY-122: A block with no `[step]` table is valid unless its `wait` names `operator` (BODY-182): `aco check -` prints `body ok`, exit `0`.
- BODY-123 (retired).
- BODY-124: A `[step]` that is no table, or lacks or blanks `purpose`, `paste` or `expected`, prints `body malformed: step: ...` or `body malformed: step.<key>: ...`, exit `2` (see E-BODY-21).
- BODY-125: A rewrite of the block (BODY-07) keeps the table ahead of every `[[expectation]]` and `[[slice]]` table.
- BODY-126: `[step]` with `purpose`, `paste` and `expected`, each a non-empty string, is valid even when `paste` spans lines: `aco check -` prints `body ok`, exit `0`.
- BODY-127: A `[step]` key other than `purpose`, `paste`, `expected` and `asked_by` prints `body malformed: step.<key>: unknown key step.<key>`, exit `2` (see E-BODY-22).
- BODY-128: Any write of the block that neither answers nor takes back the step keeps its `[step]` table key for key and value for value, so a rewrite never drops a key.
- BODY-144: `[step]` with `asked_by`, as BODY-141 limits it, as a key of its own prints `body ok`, exit `0`; a rewrite keeps it as the table's last key (see E-BODY-26).
- BODY-145: A `[step]` whose `asked_by` BODY-141 refuses prints `body malformed: step.asked_by: step.asked_by must be one unpadded non-empty line of at most 512 characters`, exit `2` (see E-BODY-26).
- BODY-182: A valid `wait` that names `operator` in a block with no `[step]` prints `body malformed: step: step is required when wait names operator`, exit `2` (see E-BODY-34).
- BODY-183: A `[step]` in a block whose `wait` names no `operator`, or that has no `wait`, is valid and waits on nobody: `aco check -` prints `body ok`, exit `0`.

## `attempt`, a trial item's what was tried and how it ended

Decided by the head.

- BODY-129: A block with no `[attempt]` table is valid and no attempt: `aco check -` prints `body ok`, exit `0`, and every reader treats the item as before.
- BODY-130: An `attempt` that is no table prints `body malformed: attempt: attempt must be a table`; a key but the eight below prints `attempt.<key>: unknown key attempt.<key>`, exit `2`.
- BODY-131: `tried` and `before` (`none` if nothing before) must be one-line strings; a missing, blank or two-line one prints `body malformed: attempt.<key>: ...`, exit `2`. These alone: valid but for BODY-160.
- BODY-132: The ending keys `outcome`, `ended_on`, `why`, `evidence`, `reopens_when` come all together or none; some prints `body malformed: attempt: attempt lacks <missing keys>: ...`, exit `2`.
- BODY-133: `outcome` is `kept`, `taken_back`, `dropped` or `replaced`; any other value prints `body malformed: attempt.outcome: attempt.outcome must be kept, taken_back, dropped, or replaced`, exit `2`.
- BODY-134: `ended_on` is a TOML local date; a string, datetime or number prints `body malformed: attempt.ended_on: ...`, exit `2`. The grammar reads no clock: a date in the future is valid.
- BODY-135: A blank or non-string `why`, or a blank or multi-line `reopens_when`, prints `body malformed: attempt.<key>: attempt.<key> must be a non-empty string` (`one-line string` for `reopens_when`), exit `2`.
- BODY-136: `evidence` is an array of one or more non-blank one-line strings; anything else prints `body malformed: attempt.evidence: attempt.evidence must be an array of one or more ...`, exit `2`.
- BODY-170: `kept` with `shown = { line = <N> }`, `<N>` as BODY-174 accepts it, prints `body ok`, exit `0`; a write renders `shown` so, as the table's last key, byte-stable (see E-BODY-31).
- BODY-171: `outcome = "kept"` without `shown` prints `body malformed: attempt.shown: attempt.shown is required beside outcome kept`, exit `2` (see E-BODY-31).
- BODY-172: `shown` beside any other outcome, or in a running attempt, prints `body malformed: attempt.shown: attempt.shown belongs only to outcome kept`, exit `2` (see E-BODY-31).
- BODY-173: Beside `kept`, a `shown` that is no table of one positive-integer key `line` prints `body malformed: attempt.shown: attempt.shown must be a table whose one key line is a positive integer`, exit `2`.
- BODY-174: `line` is accepted exactly when the block's `[[expectation]]` entry at that 1-based index (as `aco rulings` prints it) carries `via = "board"`: ruled on the board, with a letter or `other` (ABRD-78).
- BODY-175: Any other `line` prints `body malformed: attempt.shown.line: attempt.shown.line <N> names no line of this item ruled on the board`, exit `2` (see E-BODY-31).
- BODY-176: BODY-175 covers an index past the end, a yes/no, withdrawn, open or returned line, and a line ruled with `via` `chat` or `default`.
- BODY-137: Any write of the block keeps the `[attempt]` table key for key and value for value, after `[step]` and ahead of every `[[expectation]]` and `[[slice]]` table, byte-stable through a second write.
- BODY-158: An `[attempt]` without the ending keys runs, one with them has ended; aco's refusal to close, land, release or store a running attempt names its subject, `is`, and BODY-159's phrase.
- BODY-159: The refusal phrase is `an attempt without its outcome: record it with aco outcome once it ended; while it runs, its work goes on a child or another item`.
- BODY-160: Under `storage = "state-ref"`, a `[record]` with `state = "closed"` beside a running `[attempt]` prints `body malformed: attempt: a closed item is` and BODY-159's phrase, exit `2`.
- BODY-161: A closed `[record]` beside an ended `[attempt]`, or an open one beside a running `[attempt]`, prints `body ok`, exit `0` (see E-BODY-29).
- BODY-162: Under `state-ref`, `aco item close` or `aco item edit` that would store BODY-160's defect refuses it before any write: by ITEM-74 for a piped closed `[record]`, else in ITEM-52's frame.
- The subjects BODY-158 names are `work item #<n>` (land, release), `a closed item` (a state-ref read) and `it` (the parent a landing closes, LAND-97); `item_attempt.missing_outcome` owns all three.

## `said_twice`, the record that the operator had to explain something again

Decided by the head.

- BODY-146: A block with no `[said_twice]` table is valid and no said-twice record: `aco check -` prints `body ok`, exit `0`, and every reader treats the item as before.
- BODY-147: `[said_twice]` with `cause`, `concerns`, `said_on`, optionally `recorded_by`, and `[said_twice.words]` with `text`, `source` and `hash` prints `body ok`, exit `0` (see E-BODY-27).
- BODY-148: A `said_twice` that is no table prints `body malformed: said_twice: said_twice must be a table`; any other key prints `said_twice.<key>: unknown key said_twice.<key>`, exit `2`.
- BODY-149: `cause` is required: `not_written`, `not_found` or `not_followed`; any other prints `body malformed: said_twice.cause: said_twice.cause must be not_written, not_found, or not_followed`, exit `2`.
- BODY-150: `concerns`, the pointer aco never resolves, is a required one-line string; a missing, blank or two-line one prints `body malformed: said_twice.concerns: ...`, exit `2`.
- BODY-151: `said_on` is a required TOML local date; a missing one, a string or a datetime prints `body malformed: said_twice.said_on: ...`, exit `2`. The grammar reads no clock: a future day is valid.
- BODY-152: `recorded_by` is optional, an opaque role name within BODY-141's limits; any other value prints `body malformed: said_twice.recorded_by: ...` with BODY-142's reason, exit `2`.
- BODY-153: A `words` that is missing or no table prints `body malformed: said_twice.words: said_twice.words must be a table`, exit `2` (see E-BODY-28).
- BODY-154: `text` is a required non-blank string of any characters, lines included; `source` a required one-line string; a defect or another key prints `body malformed: said_twice.words.<key>: ...`, exit `2`.
- BODY-155: A `hash` that is missing or no content hash prints `body malformed: said_twice.words.hash: said_twice.words.hash must be sha256: followed by 64 lowercase hex digits`, exit `2` (see E-BODY-28).
- BODY-156: `aco check -` checks only the form of `hash`: a well-formed hash that is not the hash of `text` prints `body ok`, exit `0`.
- BODY-157: Any write keeps `[said_twice]` and its words value for value, `text` unstripped, after `[attempt]` and ahead of every `[[expectation]]` and `[[slice]]` table, byte-stable through a second write.
- BODY-169: `said_twice.words.hash` is `sha256:` and the SHA-256 hex of `text` and `source` as compact, key-sorted UTF-8 JSON, as BODY-89 hashes a card; `aco check -` checks only its form (BODY-156).

## `caller`, whom the item serves

Decided by the head.

- BODY-164: A block with no `[caller]` table is valid and its caller's kind unknown: `aco check -` prints `body ok`, exit `0`, and says nothing of the missing table.
- BODY-165: `[caller]` whose one key `kind` is `operator`, `person`, `incident`, `ruling` or `agent` prints `body ok`, exit `0` (see E-BODY-30).
- BODY-166: A `caller` that is no table prints `body malformed: caller: caller must be a table`; a key but `kind` prints `caller.<key>: unknown key caller.<key>`, exit `2`.
- BODY-167: A missing `kind`, or any other value, prints `body malformed: caller.kind: caller.kind must be operator, person, incident, ruling, or agent`, exit `2` (see E-BODY-30).
- BODY-168: Any write keeps `[caller]` value for value after the block's keys and ahead of `[step]` and every other table, byte-stable through a second write.

The kind is the typing head's judgement, read against the body's Caller section; aco checks its form only.

| Kind | The body's Caller section |
|---|---|
| `operator` | He asked for this work: the section quotes his own words asking for it, with their source, or the option he picked on a card line, where that option is the work itself. |
| `person` | Another named person asked for this work. |
| `incident` | Something broke or happened. |
| `ruling` | The section cites a ruled text, or the gap to a blessed sentence, as its caller, and he did not ask for this work. |
| `agent` | The section cites no person, incident or ruled text as its caller, because the idea is the agent's own. |

A missing table means unknown, never `agent`.

Not `operator`: a card answer that only permits, bounds or shapes work an agent proposed; a line a head decided and showed him; a line that kept its default. In doubt the kind is not `operator`.

A review finding takes the kind of what it is a caller through: `ruling` or `incident`.

Two cards, one kind each. A card that chooses the work ("Which does aco build next? A: the search / B: the export"): he picks A, so the item that builds the search is `operator`. A card that only permits it ("May the agent build its proposal, the export? A: yes / B: no"): he picks A, and the item keeps the kind its Caller section gives it, `agent`, or `ruling` where it cites a ruled text.

## Never

- `aco check -` never reads a file path, a live item, a dependency, the forge, or the state ref; it reads stdin and the repository's own storage pin only.
- No reader ever derives a blocker or a parent from the body: `Blocked by:` prose beside the block is documentation, and the `Parent: #<n>` line is read back by `aco cut`'s own orphan adoption alone.
- A rewrite of one block field never changes a byte outside the fence, but it does re-render the whole block interior canonically: schema key order, TOML-safe quoting, the fence's own newline convention.
- No reader guesses through a defect: a malformed body is refused by name, never treated as an empty or partial block.
- No reader maps one line form onto the other: a yes/no line and an option line are each read at their own index, and `yes` never reads as `A`.
- BODY-160, BODY-162, BODY-171..BODY-176, LANDCMD-101, LAND-97, REL-76, REL-77, OUTCOME-16, OUTCOME-17 and OUTCOME-19 are tripwires for cooperative agents, not boundaries (overnightworks/marketplace#1191 line 1). They catch aco closing, landing or releasing a running attempt, and ending or storing an attempt as kept without a board answer on a line of the same item. Three things pass: a hand-typed `via = "board"`, a board answer on a card that did not show the attempt (the rule proves an answer on this item's card, not what the card showed), and a hand edit that moves the lines so that `shown.line` names another board-ruled line. A close on the forge's page, a merge outside `aco land` that the forge closes, and a hand write of the state ref are not stopped; the next read of such a state-ref item refuses it by BODY-160. The boundary is agents under their own OS user (platform#885), not built.
- A said-twice record holds one event: its cause, one pointer, its day, the role that recorded it and one quote with its source; no key describes the person quoted.
- aco checks the form of `[caller]`, never whether its kind is true: the kind is the typing head's judgement, read against the body's Caller section.

## Examples

`Setup: bare-remote` is a fresh work repository whose `origin` is a local bare
repository with `main` at one commit, a git identity, `origin/HEAD`, and
`ACO_AGENT` set; `<remote>`, `<tmp>` and `<home>` are the runner's own paths.
Sessions whose stdin carries a fenced block use a four-backtick console fence.

### E-BODY-01 — the golden body, complete and valid

Setup: bare-remote, `storage = "github"` in a tracked `.aco/board.toml`

````console
$ aco check - <<'BODY'
Prose a reader may write freely.

```aco
version = 1
now = "Cut on 19.09.2026 from #320."
next = "Build the two contract specs."
done_when = "Both spec files exist and the lint probe is named."
```
BODY
body ok
exit 0
````

### E-BODY-02 — an unfilled skeleton is incomplete, not malformed

Setup: bare-remote, `storage = "github"`

````console
$ aco check - <<'BODY'
```aco
version = 1
now = ""
next = ""
done_when = ""
```
BODY
2> body incomplete: Now, Next, Done when
exit 2
````

A block with only `done_when` left empty, as an untied cut writes it
(`docs/specs/cut.spec.md` CUT-37), names that one key:

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Cut from #90"
next = "Build this slice; claim it with aco start."
done_when = ""
```
BODY
2> body incomplete: Done when
exit 2
````

### E-BODY-03 — a body with no block, and a claim against that item

Setup: bare-remote, `storage = "github"`, issue `#42` carrying that same body

````console
$ aco check - <<'BODY'
## Ziel
Prose only, no typed block.
BODY
2> body malformed: aco: no aco block
exit 2
$ aco start 42 --scope README.md
2> ERROR: body malformed: aco: no aco block
exit 2
````

### E-BODY-04 — every defect at once, as an object

Setup: bare-remote, `storage = "github"`

````console
$ aco check - --json <<'BODY'
```aco
version = 2
now = "Something"
next = "Something"
done_when = "Something"
unknown_key = 1
```
BODY
{"ok": false, "reason": "malformed", "defects": ["body malformed: version: version must be exactly 1", "body malformed: unknown_key: unknown top-level key unknown_key"]}
exit 2
````

### E-BODY-05 — `[record]` is known only under the state-ref pin

Setup: bare-remote, `storage = "state-ref"` in a tracked `.aco/board.toml`

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Build it."
done_when = "It is built."

[record]
title = "Body block contract"
state = "open"
labels = []
blocked_by = []
created_at = "2026-09-19T08:00:00Z"
updated_at = "2026-09-19T08:00:00Z"
```
BODY
body ok
exit 0
````

### E-BODY-06 — a slice title stays on one line

Setup: bare-remote, `storage = "github"`

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Cut it."
done_when = "Every slice is cut."

[[slice]]
index = 1
title = "Line one\u000bLine two"
```
BODY
2> body malformed: slice[0].title: slice[0].title of row 1 holds U+000B; a slice title stays on one line
exit 2
````

### E-BODY-07 — a slice row's own `done_when`

Setup: bare-remote, `storage = "github"`

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Cut it."
done_when = "Every slice is cut."

[[slice]]
index = 1
title = "Slice A"
done_when = "The parser reads the new key."
```
BODY
body ok
exit 0
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Cut it."
done_when = "Every slice is cut."

[[slice]]
index = 1
title = "Slice A"
done_when = "  "
```
BODY
2> body malformed: slice[0].done_when: slice[0].done_when must be a non-empty string
exit 2
````

### E-BODY-08 — `slice = []` stays a top-level key beside `[[expectation]]`

Setup: bare-remote, `storage = "github"`, issue `#90` whose block carries one
ruled `[[expectation]]` and one `[[slice]]` row, `index = 1` titled `Slice A`
with a `done_when`; after `aco cut 90` its block reads:

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Cut it."
done_when = "Every slice is cut."

slice = []

[[expectation]]
text = "A line"
ruling = "yes"
ruled_on = 2026-10-02
```
BODY
body ok
exit 0
````

### E-BODY-09 — a defect shows display controls as escapes

Setup: bare-remote, `storage = "github"`

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Cut it."
done_when = "Every slice is cut."

"k\u001b]0;x\u0007" = 1
```
BODY
2> body malformed: k\x1b]0;x\x07: unknown top-level key k\x1b]0;x\x07
exit 2
````

### E-BODY-10 — a complete open option line

Setup: bare-remote, `storage = "github"`; its `card_hash` once ruled is `sha256:f7f1db4c507733e34c58d64de61fd482ad3d308db7ce3bf14bc503179c26519d`

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Ein Klick auf den Ursprungs-Link springt in der App: die Version klappt auf, der Take ist markiert, der Song bleibt offen."
asked_on = 2026-10-28
question = "Soll dein Song beim Sprung zum Ursprungs-Take offen bleiben?"
problem = "Klickst du den Link zum Ursprungs-Take, ist dein geöffneter Song weg."
picture = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 80"><style>.b{fill:#fff;stroke:#555}</style><rect class="b" x="1" y="1" width="198" height="78" rx="8"/></svg>"""
caption = "Der Browser springt selbst, dabei geht der Song verloren."
decision_kind = "product"
area = "Song-Seite"
topic = "Sprung zum Ursprungs-Take"
recommended = "A"
reason = "Behebt den Verlust; Strg- und Mittelklick bleiben normale Links."

[[expectation.option]]
name = "Song bleibt offen"
effect = "Die App springt selbst: v5 klappt auf, Take 7 ist markiert."
picture = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 80"><style>.b{fill:#fff;stroke:#2a7}</style><rect class="b" x="1" y="1" width="198" height="78" rx="8"/></svg>"""
caption = "Der Song bleibt offen."
notice = "Du bleibst in deinem Song; Zurück führt zur Ansicht davor."
cost = "Mehr Navigationscode, abgesichert durch Browserfälle."
undo = "reversible"
undo_how = "jederzeit änderbar."
contract = "Ein normaler Klick oder Enter auf den Ursprungs-Link öffnet die Version in der App; der Song bleibt geöffnet."

[[expectation.option]]
name = "Bleibt wie heute"
effect = "Der Browser springt; der Song schließt sich."
same_as_today = true
notice = "Nach dem Klick wählst du den Song neu."
cost = "Keine."
undo = "reversible"
undo_how = "es wird nichts gebaut."
contract = "Der Ursprungs-Link bleibt ein normaler Browser-Sprung."
```
BODY
body ok
exit 0
````

### E-BODY-11 — option-line shape defects

Setup: bare-remote, `storage = "github"`. `<card>` stands for the projection
keys and line keys of E-BODY-12's card without its `ruling`, which with
E-BODY-12's two options prints `body ok`.

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Der Song bleibt beim Sprung offen."
asked_on = 2026-10-28
default = "yes"
question = "Song offen lassen?"
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
caption = "Heute"
decision_kind = "kind"
area = "Song-Seite"
topic = "Sprung"
recommended = "C"
reason = "Behebt den Verlust."

[[expectation.option]]
letter = "A"
name = "Song bleibt offen"
effect = "Die App springt selbst."
picture = '<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>'
notice = "Du bleibst im Song."
cost = ""
undo = "maybe"
undo_how = "jederzeit."
contract = "Der Song bleibt offen."

[[expectation.option]]
name = "Wie heute"
effect = "Der Browser springt."
same_as_today = true
caption = "Wie heute"
notice = "Du wählst neu."
cost = "Keine."
undo = "final"
undo_how = "nichts gebaut."
```
BODY
2> body malformed: expectation[0].problem: expectation[0].problem is required
2> body malformed: expectation[0].decision_kind: expectation[0].decision_kind must be product, technical, data_risk, money, access, wording, or release
2> body malformed: expectation[0].recommended: expectation[0].recommended must be one of A, B
2> body malformed: expectation[0].option[0].cost: expectation[0].option[0].cost must be a non-empty string
2> body malformed: expectation[0].option[0].undo: expectation[0].option[0].undo must be reversible or final
2> body malformed: expectation[0].option[1].contract: expectation[0].option[1].contract is required
2> body malformed: expectation[0].option[1].caption: expectation[0].option[1].caption needs a picture beside it
2> body malformed: expectation[0].option[0].picture: expectation[0].option[0].picture must not contain <script>
2> body malformed: expectation[0].default: unknown key expectation[0].default
2> body malformed: expectation[0].option[0].letter: unknown key expectation[0].option[0].letter
exit 2
$ aco check - <<'BODY'
```aco
<card>
option = "A"
```
BODY
2> body malformed: expectation[0].option: expectation[0].option must be an array of tables
exit 2
$ aco check - <<'BODY'
```aco
<card>
option = [1, 2]
```
BODY
2> body malformed: expectation[0].option[0]: expectation[0].option[0] must be a table
2> body malformed: expectation[0].option[1]: expectation[0].option[1] must be a table
exit 2
$ aco check - <<'BODY'
```aco
<card>

[[expectation.option]]
name = "Song bleibt offen"
effect = "Die App springt selbst."
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
notice = "Du bleibst im Song."
cost = "Mehr Code."
undo = "reversible"
undo_how = "jederzeit."
contract = "Der Song bleibt offen."
```
BODY
2> body malformed: expectation[0].option: expectation[0] must carry 2 to 4 options
exit 2
$ aco check - <<'BODY'
```aco
<card>
# its two options, today's and option A's picture each about 6000 bytes,
# option B's `same_as_today = true` replaced by a third such picture
```
BODY
2> body malformed: expectation[0]: expectation[0] pictures must total at most 16384 bytes
exit 2
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Ship it?"
ruling = "no"
ruled_on = 2026-10-01
problem = "It waits."
```
BODY
2> body malformed: expectation[0].problem: expectation[0].problem belongs to an option line; this line has none
exit 2
````

### E-BODY-12 — the decided state of an option line

Setup: bare-remote, `storage = "github"`. The card, ruled `A` on 2026-10-28,
carries `card_hash = "sha256:6308916341e71850961411f654688124981f4854f6380da12f456a216ac97908"`
and `via = "board"`.

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Der Song bleibt beim Sprung offen."
asked_on = 2026-10-28
ruling = "A"
question = "Song offen lassen?"
problem = "Der Song schließt sich."
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
caption = "Heute"
decision_kind = "product"
area = "Song-Seite"
topic = "Sprung"
recommended = "A"
reason = "Behebt den Verlust."

[[expectation.option]]
name = "Song bleibt offen"
effect = "Die App springt selbst."
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
notice = "Du bleibst im Song."
cost = "Mehr Code."
undo = "reversible"
undo_how = "jederzeit."
contract = "Der Song bleibt offen."

[[expectation.option]]
name = "Wie heute"
effect = "Der Browser springt."
same_as_today = true
notice = "Du wählst neu."
cost = "Keine."
undo = "final"
undo_how = "nichts gebaut."
contract = "Der Link bleibt."
```
BODY
2> body malformed: expectation[0].ruled_on: expectation[0] carries ruling without ruled_on
exit 2
````

The same card with `ruling = "C"`, `ruled_on = 2026-10-28`, the hash
above and `via = "board"` prints `2> body malformed: expectation[0].ruling: expectation[0].ruling must be one of A, B, or other`, exit `2`.
Ruled `A` with `via = "phone"` it prints
`2> body malformed: expectation[0].via: expectation[0].via must be board, chat, or default`, exit `2`,
and without `via` it prints `2> body malformed: expectation[0].via: expectation[0] is ruled without via`, exit `2`.

### E-BODY-13 — a ruled card edited later

Setup: bare-remote, `storage = "github"`; E-BODY-12's card ruled `A` with
`ruled_on = 2026-10-28`, its hash and `via = "board"` prints `body ok`, exit `0`. Then its
`area` is edited:

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Der Song bleibt beim Sprung offen."
ruling = "A"
ruled_on = 2026-10-28
card_hash = "sha256:6308916341e71850961411f654688124981f4854f6380da12f456a216ac97908"
via = "board"
question = "Song offen lassen?"
problem = "Der Song schließt sich."
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
caption = "Heute"
decision_kind = "product"
area = "Song-Liste"
topic = "Sprung"
recommended = "A"
reason = "Behebt den Verlust."

[[expectation.option]]
name = "Song bleibt offen"
effect = "Die App springt selbst."
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
notice = "Du bleibst im Song."
cost = "Mehr Code."
undo = "reversible"
undo_how = "jederzeit."
contract = "Der Song bleibt offen."

[[expectation.option]]
name = "Wie heute"
effect = "Der Browser springt."
same_as_today = true
notice = "Du wählst neu."
cost = "Keine."
undo = "final"
undo_how = "nichts gebaut."
contract = "Der Link bleibt."
```
BODY
2> body malformed: expectation[0].card_hash: expectation[0] was edited after its ruling; a changed ruling is a new line
exit 2
````

### E-BODY-14 — an option line decided with the operator's own answer

Setup: bare-remote, `storage = "github"`; E-BODY-12's card ruled `other` on 2026-10-28
with its hash, `via = "chat"` and the operator's answer in `other`:

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Der Song bleibt beim Sprung offen."
ruling = "other"
ruled_on = 2026-10-28
card_hash = "sha256:6308916341e71850961411f654688124981f4854f6380da12f456a216ac97908"
via = "chat"
other = "Nur auf dem Desktop offen lassen; auf dem Handy wie heute."
question = "Song offen lassen?"
problem = "Der Song schließt sich."
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
caption = "Heute"
decision_kind = "product"
area = "Song-Seite"
topic = "Sprung"
recommended = "A"
reason = "Behebt den Verlust."

[[expectation.option]]
name = "Song bleibt offen"
effect = "Die App springt selbst."
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
notice = "Du bleibst im Song."
cost = "Mehr Code."
undo = "reversible"
undo_how = "jederzeit."
contract = "Der Song bleibt offen."

[[expectation.option]]
name = "Wie heute"
effect = "Der Browser springt."
same_as_today = true
notice = "Du wählst neu."
cost = "Keine."
undo = "final"
undo_how = "nichts gebaut."
contract = "Der Link bleibt."
```
BODY
body ok
exit 0
````

The same card without `other` prints `2> body malformed: expectation[0].other: expectation[0].other is required when ruling is other`, exit `2`.
With `other = "  "` it prints `2> body malformed: expectation[0].other: expectation[0].other must be a non-empty string`, exit `2`.
With `ruling = "A"` beside `other`, or `other` on an open line, it prints `2> body malformed: expectation[0].other: expectation[0].other belongs only to a line ruled other`, exit `2`.
With `area = "Song-Liste"` it prints BODY-87's sentence, exit `2`: the answer is not part of the hash.

### E-BODY-15 — an open option line with its head

Setup: bare-remote, `storage = "github"`; E-BODY-14's card, still open, sent back to its head on 2026-10-28 with a note:

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Der Song bleibt beim Sprung offen."
asked_on = 2026-10-28
returned_on = 2026-10-28
returned_note = "Was kostet B im Betrieb?"
question = "Song offen lassen?"
problem = "Der Song schließt sich."
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
caption = "Heute"
decision_kind = "product"
area = "Song-Seite"
topic = "Sprung"
recommended = "A"
reason = "Behebt den Verlust."

[[expectation.option]]
name = "Song bleibt offen"
effect = "Die App springt selbst."
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
notice = "Du bleibst im Song."
cost = "Mehr Code."
undo = "reversible"
undo_how = "jederzeit."
contract = "Der Song bleibt offen."

[[expectation.option]]
name = "Wie heute"
effect = "Der Browser springt."
same_as_today = true
notice = "Du wählst neu."
cost = "Keine."
undo = "final"
undo_how = "nichts gebaut."
contract = "Der Link bleibt."
```
BODY
body ok
exit 0
````

With `area = "Song-Liste"` as well it still prints `body ok`, exit `0`: the card of a line with its head may be revised.
`returned_note` alone prints `2> body malformed: expectation[0].returned_note: expectation[0].returned_note needs returned_on beside it`, exit `2`.
`returned_on = "2026-10-28"` prints `2> body malformed: expectation[0].returned_on: expectation[0].returned_on must be a TOML local date`, exit `2`.
Either key on E-BODY-12's ruled card prints `2> body malformed: expectation[0].<key>: expectation[0].<key> belongs only to an open line`, exit `2`.

### E-BODY-16 — the card rules of line 14

Setup: bare-remote, `storage = "github"`; E-BODY-15's card, with and without its `returned_on`, where `topic`, option A's `cost` and `problem` are changed:

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Der Song bleibt beim Sprung offen."
asked_on = 2026-10-28
question = "Song offen lassen?"
problem = "Der Song schließt sich beim Sprung zum Ursprungs-Take, weil der Browser die ganze Seite neu lädt und dabei alles vergisst, was du gerade geöffnet hattest."
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
caption = "Heute"
decision_kind = "product"
area = "Song-Seite "
topic = "Sprung wie in #13"
recommended = "A"
reason = "Behebt den Verlust."

[[expectation.option]]
name = "Offen"
effect = "Die App springt selbst."
picture = '<svg xmlns="http://www.w3.org/2000/svg"/>'
notice = "Du bleibst im Song."
cost = "Aufruf `aco rule` in cmd_rule.py"
undo = "reversible"
undo_how = "jederzeit."
contract = "Der Song bleibt offen."

[[expectation.option]]
name = "Wie heute"
effect = "Der Browser springt."
same_as_today = true
notice = "Du wählst neu."
cost = "Keine."
undo = "final"
undo_how = "nichts gebaut."
contract = "Der Link bleibt."
```
BODY
2> body malformed: expectation[0].problem: expectation[0].problem must be at most 20 words
2> body malformed: expectation[0].area: expectation[0].area must be one line without spaces around it
2> body malformed: expectation[0].topic: expectation[0].topic must not contain an issue number
2> body malformed: expectation[0].option[0].name: expectation[0].option[0].name must be 2 to 5 words
2> body malformed: expectation[0].option[0].cost: expectation[0].option[0].cost must not contain a file name
2> body malformed: expectation[0].option[0].cost: expectation[0].option[0].cost must not contain a backtick
2> body malformed: expectation[0].option[0].cost: expectation[0].option[0].cost must not contain a snake case name
exit 2
````

With the `ruling`, `ruled_on` and `via` of E-BODY-12 and its own `card_hash`, `sha256:2fb10d4689bb90d307db918bfdfa9653732a50400136c5bfca201ffa9618c608`, it prints `body ok`, exit `0`: a ruled line is exempt.

### E-BODY-17 — the day an option line was asked

Setup: bare-remote, `storage = "github"`; E-BODY-10's card

E-BODY-10's card without its `asked_on` line prints `2> body malformed: expectation[0].asked_on: expectation[0].asked_on is required`, exit `2`; the same with `asked_on = "2026-10-28"` or `asked_on = 2026-10-28T10:00:00` prints `2> body malformed: expectation[0].asked_on: expectation[0].asked_on must be a TOML local date`, exit `2`.
With the `ruling`, `ruled_on` and `via` of E-BODY-12, the `card_hash` E-BODY-10 states and no `asked_on` it prints `body ok`, exit `0`: the key is outside the hash.
With that ruled line's `asked_on = 2026-10-28` kept and `ruled_on = 2026-10-27` it prints `2> body malformed: expectation[0].ruled_on: expectation[0].ruled_on 2026-10-27 is before asked_on 2026-10-28`, exit `2`; with `ruled_on = 2026-10-28` it prints `body ok`, exit `0`.

### E-BODY-18 — an open yes/no line

Setup: bare-remote, `storage = "github"`.

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Ship it?"
default = "yes"
```
BODY
2> body malformed: expectation[0]: expectation[0] is an open yes/no line; write an option card
2> body malformed: expectation[0].default: unknown key expectation[0].default
exit 2
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Ship it?"
ruling = "later"
ruled_on = 2026-10-01
question = "Ship it now?"
```
BODY
body ok
exit 0
````

### E-BODY-19 — a withdrawn line

Setup: bare-remote, `storage = "github"`.

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Asked."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Ship it?"
withdrawn_on = 2026-10-29
```
BODY
body ok
exit 0
$ aco check - <<'BODY'
```aco
version = 1
now = "Asked."
next = "Decide it."
done_when = "It is decided."

[[expectation]]
text = "Ship it?"
withdrawn_on = 2026-10-29T10:00:00
ruling = "yes"
asked_on = 2026-10-28
```
BODY
2> body malformed: expectation[0].withdrawn_on: expectation[0].withdrawn_on must be a TOML local date
2> body malformed: expectation[0].ruling: expectation[0].ruling does not belong on a withdrawn line
2> body malformed: expectation[0].asked_on: expectation[0].asked_on does not belong on a withdrawn line
exit 2
````

### E-BODY-20 — a card below the block never reaches the board

Setup: bare-remote, `storage = "github"`.

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."
```

[[expectation]]
text = "Ship it?"

   [[expectation.option]]  # lost
BODY
2> body malformed: aco: [[expectation]] on line 8 is outside the aco block
2> body malformed: aco: [[expectation.option]] on line 11 is outside the aco block
exit 2
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Decide it."
done_when = "It is decided."
```

~~~toml
[[expectation]]
~~~
BODY
body ok
exit 0
````

### E-BODY-21 — a step table without its purpose

Setup: bare-remote, `storage = "github"`.

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Rotate the key."
done_when = "It is rotated."

[step]
purpose = " "
paste = "make rotate"
expected = "A new key shows."
```
BODY
2> body malformed: step.purpose: step.purpose must be a non-empty string
exit 2
````

### E-BODY-22 — a step table with a paste and actions

Setup: bare-remote, `storage = "github"`.

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Rotate the key."
done_when = "It is rotated."

[step]
purpose = "The old key leaked."
paste = "make rotate"
expected = "A new key shows."
actions = "Open the link."
```
BODY
2> body malformed: step.actions: unknown key step.actions
exit 2
````

### E-BODY-23 — an attempt that ended, and one with an unknown outcome

Setup: bare-remote, `storage = "github"`.

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Ended."
next = "Nothing."
done_when = "The record is kept."

[attempt]
tried = "A weekly digest by mail."
before = "none"
outcome = "dropped"
ended_on = 2026-11-20
why = "Nobody opened it."
evidence = ["The open count over four weeks was zero."]
reopens_when = "A reader asks for it."
```
BODY
body ok
exit 0
$ aco check - <<'BODY'
```aco
version = 1
now = "Ended."
next = "Nothing."
done_when = "The record is kept."

[attempt]
tried = "A weekly digest by mail."
before = "none"
outcome = "finished"
ended_on = 2026-11-20
why = "Nobody opened it."
evidence = ["The open count over four weeks was zero."]
reopens_when = "A reader asks for it."
```
BODY
2> body malformed: attempt.outcome: attempt.outcome must be kept, taken_back, dropped, or replaced
exit 2
````

### E-BODY-24 — a card that presents a recording

Setup: bare-remote, `storage = "github"`; E-BODY-10's body, where `<digest>` stands for `sha256:` and 64 lowercase hex digits

````console
$ aco check - <<'BODY'
<E-BODY-10's body, with these two lines after its `reason`>
recording = "<digest>"
rollback = "The jump goes back to the browser's own."
BODY
body ok
exit 0
$ aco check - <<'BODY'
<E-BODY-10's body, with this line after its `reason`>
recording = "<digest>"
BODY
2> body malformed: expectation[0].rollback: expectation[0].rollback is required beside recording
exit 2
$ aco check - <<'BODY'
<E-BODY-10's body, with these two lines after its `reason`>
recording = "abc"
rollback = "The jump goes back to the browser's own."
BODY
2> body malformed: expectation[0].recording: expectation[0].recording must be sha256: followed by 64 lowercase hex digits
exit 2
````

Its `card_hash` once ruled differs from E-BODY-10's; the same card with its two keys swapped has the same hash.

### E-BODY-25 — the role that asked an option line

Setup: bare-remote, `storage = "github"`; E-BODY-10's body

````console
$ aco check - <<'BODY'
<E-BODY-10's body, with this line after its `asked_on`>
asked_by = "chief"
BODY
body ok
exit 0
$ aco check - <<'BODY'
<E-BODY-10's body, with this line after its `asked_on`>
asked_by = "two\nlines"
BODY
2> body malformed: expectation[0].asked_by: expectation[0].asked_by must be one unpadded non-empty line of at most 512 characters
exit 2
````

With the `ruling`, `ruled_on`, `card_hash` and `via` of E-BODY-17 the first body still prints `body ok`: its `card_hash` is the one E-BODY-10 states.

### E-BODY-26 — the role that asked a step

Setup: bare-remote, `storage = "github"`

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Rotate the key."
done_when = "It is rotated."

[step]
purpose = "The old key leaked."
paste = "make rotate"
expected = "A new key shows."
asked_by = "chief"
```
BODY
body ok
exit 0
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Rotate the key."
done_when = "It is rotated."

[step]
purpose = "The old key leaked."
paste = "make rotate"
expected = "A new key shows."
asked_by = " "
```
BODY
2> body malformed: step.asked_by: step.asked_by must be one unpadded non-empty line of at most 512 characters
exit 2
````

### E-BODY-27 — a said-twice record, and one with a fourth cause

Setup: bare-remote, `storage = "github"`; `<digest>` stands for `sha256:` and 64 lowercase hex digits

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Recorded."
next = "Nothing."
done_when = "The record is kept."

[said_twice]
cause = "not_found"
concerns = "example/repo#12, line 1"
said_on = 2026-11-20
recorded_by = "chief"

[said_twice.words]
text = "I said this last week already."
source = "chat with the head"
hash = "<digest>"
```
BODY
body ok
exit 0
$ aco check - <<'BODY'
<the body above, with this line as `cause`>
cause = "not_asked"
BODY
2> body malformed: said_twice.cause: said_twice.cause must be not_written, not_found, or not_followed
exit 2
````

### E-BODY-28 — his words without a content hash, and without their table

Setup: bare-remote, `storage = "github"`; E-BODY-27's first body

````console
$ aco check - <<'BODY'
<E-BODY-27's first body, with this line as `hash`>
hash = "abc"
BODY
2> body malformed: said_twice.words.hash: said_twice.words.hash must be sha256: followed by 64 lowercase hex digits
exit 2
$ aco check - <<'BODY'
<E-BODY-27's first body, without its `[said_twice.words]` table>
BODY
2> body malformed: said_twice.words: said_twice.words must be a table
exit 2
````

### E-BODY-29 — a closed state-ref item whose attempt still runs, and one that ended

Setup: bare-remote, `storage = "state-ref"` in a tracked `.aco/board.toml`

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Closed."
next = "Nothing."
done_when = "The record is kept."

[attempt]
tried = "A weekly digest by mail."
before = "none"

[record]
title = "Weekly digest"
state = "closed"
labels = []
blocked_by = []
created_at = "2026-11-01T08:00:00Z"
updated_at = "2026-11-20T08:00:00Z"
closed_at = "2026-11-20T08:00:00Z"
```
BODY
2> body malformed: attempt: a closed item is an attempt without its outcome: record it with aco outcome once it ended; while it runs, its work goes on a child or another item
exit 2
````

The same body with `outcome = "dropped"`, `ended_on = 2026-11-20`, `why`, `evidence` and `reopens_when` added to its `[attempt]` prints `body ok`, exit `0`.

### E-BODY-30 — a caller's kind, and a sixth kind

Setup: bare-remote, `storage = "github"`

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Asked for."
next = "Build it."
done_when = "It is built."

[caller]
kind = "operator"
```
BODY
body ok
exit 0
$ aco check - <<'BODY'
<the body above, with this line as `kind`>
kind = "boss"
BODY
2> body malformed: caller.kind: caller.kind must be operator, person, incident, ruling, or agent
exit 2
````

### E-BODY-31 — a kept attempt and the line that showed it

Setup: bare-remote, `storage = "github"`; E-BODY-12's card, ruled `A` on 2026-10-28 with its hash and `via = "board"`, as line 1, beside E-BODY-23's ended `[attempt]` with `outcome = "kept"` and `shown = { line = 1 }` prints `body ok`, exit `0`. With `via = "chat"` it prints

````console
2> body malformed: attempt.shown.line: attempt.shown.line 1 names no line of this item ruled on the board
exit 2
````

Without `shown` it prints `body malformed: attempt.shown: attempt.shown is required beside outcome kept`, and with `outcome = "dropped"` and `shown` it prints `body malformed: attempt.shown: attempt.shown belongs only to outcome kept`, exit `2` each.

### E-BODY-33 — a card that names its attachments

Setup: bare-remote, `storage = "github"`; E-BODY-10's body, where `<digest>` stands for `sha256:` and 64 lowercase hex digits

````console
$ aco check - <<'BODY'
<E-BODY-10's body, with this line after its `reason`>
attachments = ["<digest>"]
BODY
body ok
exit 0
$ aco check - <<'BODY'
<E-BODY-10's body, with this line after its `reason`>
attachments = []
BODY
2> body malformed: expectation[0].attachments: expectation[0].attachments must be a non-empty array of content hashes
exit 2
$ aco check - <<'BODY'
<E-BODY-10's body, with this line after its `reason`>
attachments = ["abc"]
BODY
2> body malformed: expectation[0].attachments: expectation[0].attachments entries must be sha256: followed by 64 lowercase hex digits
exit 2
$ aco check - <<'BODY'
<E-BODY-10's body, with this line after its `reason`>
attachments = ["<digest>", "<digest>"]
BODY
2> body malformed: expectation[0].attachments: expectation[0].attachments must not name a content hash twice
exit 2
````

### E-BODY-34 — an operator wait without its step table

Setup: bare-remote, `storage = "github"`

````console
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Rotate the key."
done_when = "It is rotated."
wait = { operator = "Rotate the deploy key.", since = 2026-11-01 }
```
BODY
2> body malformed: step: step is required when wait names operator
exit 2
$ aco check - <<'BODY'
```aco
version = 1
now = "Open."
next = "Rotate the key."
done_when = "It is rotated."
wait = { operator = "Rotate the deploy key.", since = 2026-11-01 }

[step]
purpose = "The old key leaked."
paste = "make rotate"
expected = "A new key shows."
```
BODY
body ok
exit 0
````
