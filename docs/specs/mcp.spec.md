# `aco mcp`

`aco mcp` is a stdio MCP server an agent host starts for one session. Its tool `read_inbox` gives that session the decisions and the steps waiting on the operator in its own repository in full and as a count for every other
repository directly under the configured root; its tool `ask` puts one decision card on an item there and shows the operator's nearest rulings for the card; its tool `record_answer` records the answer the operator gave in the chat on a card's option line; its tool `step` marks a step only the operator can take; its tool `answer_step` records the operator's chat answer to such a step; its tool `record_said_twice` records that he had to explain something again; its tool `read_startable` gives what can start on every board there; its tool `read_attempts` gives what was tried on every board there; its tool `read_rulings` quotes the operator's nearest rulings for a question. It takes no `--repo` and no flag but the hidden `--direct` (MCP-84), starts from any working directory, which names the session's own repository (MCP-158), and writes only through `ask`, `record_answer`, `step`, `answer_step` and `record_said_twice`: the CLI stays complete without it.
The process the host starts holds no tool code: it hands each message to a fresh `aco mcp --direct` process of the installed package and writes that process's answer (MCP-81), so a reinstall reaches a running session at its next call.
It speaks the protocol of the `initialize` era, revisions `2025-11-25` and `2025-06-18`. The items and lines it returns are the ones `docs/specs/rulings.spec.md` owns (RUL-10),
so an agent holds the line index and the `card_hash` that `aco rule` takes. Which repositories exist and how the root is found is `docs/specs/serve.spec.md`'s (ABRD-14, ABRD-108..ABRD-111).

## Behavior table

| state \ trigger | start | a message arrives | the `read_inbox`, `read_startable`, `read_attempts`, `read_rulings`, `ask`, `record_answer`, `step`, `answer_step` or `record_said_twice` call |
|---|---|---|---|
| the global `aco --repo OWNER/REPO` before `mcp` | MCP-01 | — | — |
| stdin ends | MCP-02 | — | — |
| the host closed the pipe | MCP-03 | — | — |
| a message after a reinstall | — | MCP-81 | — |
| the working directory of a fresh process | — | MCP-163 | — |
| a fresh process that cannot start, exits non-zero, runs past its bound or answers nothing to a request | — | MCP-82 | E-MCP-21 |
| a fresh process whose loaded code is not one complete install | — | MCP-83, MCP-88 | E-MCP-21 |
| `aco mcp --direct` | MCP-84 | — | — |
| the host closed the session while a call ran | MCP-87 | — | — |
| a line that is no JSON, no object or no request | — | MCP-04 | — |
| a notification | — | MCP-05 | — |
| `initialize` | — | MCP-06 | — |
| `ping` | — | MCP-07 | — |
| `tools/list` | — | MCP-08, MCP-38, MCP-78, MCP-130, MCP-131, MCP-146, MCP-157, MCP-165, MCP-168 | — |
| `server/discover` or any other method | — | MCP-09 | — |
| an unknown tool or arguments that are no object | — | MCP-10 | — |
| an open option line | — | — | MCP-11 |
| a ruled, returned, withdrawn or yes/no line | — | — | MCP-12 |
| an item left with no waiting line | — | — | MCP-13 |
| an item a non-member wrote | — | — | MCP-14 |
| a missing or malformed config file, no root, a relative root or one that is no directory | — | — | MCP-15 |
| no repository found | — | — | MCP-16 |
| a repository whose read fails | — | — | MCP-17 |
| a direct child of the root that cannot be read | — | — | MCP-18 |
| a call after another call, or after a refusal | — | — | MCP-19 |
| a `record_answer` written | — | — | MCP-56 |
| a card on an open item a member wrote | — | — | MCP-21 |
| a card or step answered, with a configured board | — | — | MCP-79 |
| a card or step answered, with no configured board | — | — | MCP-80 |
| the same card asked again | — | — | MCP-22, MCP-61 |
| a card naming a recording the store holds | — | — | MCP-100 |
| a card naming a recording the store lacks or holds damaged, also when the card stands | — | — | MCP-101 |
| a card asked, and rulings near its words elsewhere or on closed items | — | — | MCP-57, MCP-58, MCP-59, MCP-60 |
| a card asked and the search for earlier rulings cannot answer completely | — | — | MCP-62, MCP-65 |
| a ruling of the last minutes, a word form, a synonym | — | — | MCP-63, MCP-64 |
| a card asked after its line was withdrawn | — | — | MCP-23 |
| a repository not found, or an item missing, a pull request, malformed, closed or a non-member's | — | — | MCP-24 |
| a card value the grammar refuses, a card rule broken, or an item with an incomplete body | — | — | MCP-25 |
| a card whose picture holds a code-fence line | — | — | MCP-26 |
| an unknown argument, a state key, or a `repository` or `item` of the wrong type | — | — | MCP-27 |
| the forge's check of the write answers `not verified` or `overwritten` | — | — | MCP-28 |
| an open option line and the operator's chat answer | — | — | MCP-29, MCP-30 |
| an answer in the operator's own words | — | — | MCP-31 |
| a repository not found, or an item missing, a pull request or malformed, a line out of range, ruled, withdrawn or a yes/no line, a changed card, a letter not on the card | — | — | MCP-32 |
| a closed item, or one a non-member wrote | — | — | MCP-33 |
| a line with its head | — | — | MCP-34 |
| an unknown argument, or a value of the wrong type, or not exactly one of `option` and `other`, or a blank `other` | — | — | MCP-35 |
| the forge's check of the answer's write answers `not verified` or `overwritten` | — | — | MCP-36 |
| `read_inbox` with an argument it does not take, or a `repository` not found or of the wrong type | — | — | MCP-37, MCP-162 |
| `read_inbox` from a checkout, from none, or naming a `repository` | — | — | MCP-158, MCP-159, MCP-160, MCP-161, MCP-164 |
| `read_inbox` over an item whose body cannot be read, an idea without a block included | — | — | MCP-171, MCP-172, MCP-173 |
| a checkout `read_inbox`, `read_startable` or `read_attempts` could not read | — | — | MCP-174 |
| `read_startable` | — | — | MCP-95, MCP-96, MCP-97, MCP-147, MCP-148 |
| `read_startable` over a repository whose board `aco board` refuses | — | — | MCP-98 |
| `read_startable` with arguments | — | — | MCP-99 |
| `read_attempts` | — | — | MCP-149, MCP-153 |
| an attempt under either storage | — | — | MCP-150, MCP-151 |
| an attempt that runs, or a closed item without its outcome, a labelled item whose block does not read | — | — | MCP-152 |
| the cost and the writes of `read_attempts` | — | — | MCP-154, MCP-155 |
| `read_attempts` with arguments | — | — | MCP-156 |
| the description of `read_attempts` | — | — | MCP-157 |
| an open item a member wrote whose block has an operator `wait` | — | — | MCP-39, MCP-41, MCP-94 |
| an item labelled `needs-operator` without an operator `wait` or without a `step` table with a `paste` | — | — | MCP-71 |
| such an item a non-member wrote, or one the store could not read | — | — | MCP-42 |
| several such items in one repository, or one that also has a waiting line | — | — | MCP-43 |
| a step on an open item a member wrote | — | — | MCP-44, MCP-46 |
| the same step call again | — | — | MCP-45 |
| a step with a title that no open item holds | — | — | MCP-47 |
| a step with a title that an open item a member wrote already holds with that step | — | — | MCP-48 |
| a padded `step`, `title` or card field | — | — | MCP-49 |
| a step with a `purpose`, `paste` and `expected` | — | — | MCP-66, MCP-67, MCP-68 |
| the same step call with other card fields | — | — | MCP-69 |
| a step whose `purpose`, `paste` or `expected` is missing or blank | — | — | MCP-70 |
| a step that breaks a rule of its `step`, `purpose`, `paste` or `expected` | — | — | MCP-90, MCP-91, MCP-92, MCP-93, MCP-170 |
| a step on a repository not found, or an item missing, a pull request, malformed, closed or a non-member's | — | — | MCP-50 |
| a step in a repository under `state-ref` storage | — | — | MCP-51 |
| an `answer_step` of Erfolgreich or of Fehlgeschlagen with a note | — | — | MCP-72, MCP-73, MCP-76, MCP-77 |
| an `answer_step` on a step that changed or an item without a step | — | — | MCP-74 |
| an `answer_step` with arguments that do not fit | — | — | MCP-75 |
| a step whose body check answers `not verified` or `overwritten` | — | — | MCP-52 |
| a step whose label fails after the body is written or the item opened | — | — | MCP-53 |
| a new item whose issue type the forge did not set | — | — | MCP-54 |
| an unknown argument, a wrong type, not exactly one of `item` and `title`, or a blank `step`, `title` or card field | — | — | MCP-55 |
| an item below 1 at a writing tool | — | — | MCP-166 |
| an item above 2147483647, a repository that is no `owner/name` within GitHub's limits or a NUL character at a writing tool | — | — | MCP-167, MCP-169 |
| a `record_said_twice` with a complete record | — | — | MCP-132, MCP-133, MCP-135, MCP-136, E-MCP-29 |
| a `record_said_twice` with or without a `said_on` | — | — | MCP-134 |
| a `record_said_twice` with an argument that does not fit | — | — | MCP-137 |
| a `record_said_twice` with a value the `said_twice` grammar refuses | — | — | MCP-138 |
| the same `record_said_twice` call again, open or closed | — | — | MCP-139, MCP-140, E-MCP-30 |
| the same words with another title, cause or concerns | — | — | MCP-141, E-MCP-30 |
| a `record_said_twice` that fails after the item exists | — | — | MCP-142 |
| a `record_said_twice` on a repository not found or under `state-ref` storage | — | — | MCP-143 |
| the description of `record_said_twice` | — | — | MCP-144, MCP-145 |
| `ACO_ROLE` unset or empty | — | — | MCP-104 |
| `ACO_ROLE` that is no valid role | — | — | MCP-105 |
| an `ask` with `ACO_ROLE` set | — | — | MCP-106 |
| a `step` with `ACO_ROLE` set, or one without over a table that stores a role | — | — | MCP-107, MCP-108 |
| a stored role in the inbox | — | — | MCP-109 |
| a `read_rulings` with a question | — | — | MCP-110, MCP-111, MCP-112, MCP-113, MCP-114, MCP-119, MCP-126, E-MCP-27 |
| a found line, ranked and quoted | — | — | MCP-115, MCP-116, MCP-117, MCP-118, MCP-120, MCP-121, MCP-122, MCP-123 |
| a question or a search `read_rulings` cannot answer | — | — | MCP-110, MCP-124, MCP-125, E-MCP-28 |
| the description and the listing of `read_rulings` | — | — | MCP-127, MCP-128, MCP-129, MCP-130 |

## Serving

Decided by the head.

- MCP-01: The global `aco --repo OWNER/REPO` before `mcp` is refused `ERROR: aco mcp finds its repositories itself; --repo does not apply to it`, exit `2` (see E-MCP-01).
- MCP-02: End of input ends the process, exit `0`; every message before it was answered.
- MCP-03: A host that closed the pipe ends the process, exit `0`, with no traceback on stderr.
- MCP-04: One message is one line holding one JSON object. Unparsable JSON is answered error `-32700`; an array (no batching), another JSON value or a non-request object, error `-32600`; each with a null `id`.
- MCP-05: A message without an `id` is a notification and is never answered; an empty line is skipped.
- MCP-06: `initialize` is answered with the client's `protocolVersion` if `2025-11-25` or `2025-06-18`, else `2025-11-25`, plus `tools`, `serverInfo` (`aco`, its version), `instructions` naming all nine tools.
- MCP-102: The `instructions` and `read_inbox`'s description say the inbox is the head's tool (the session the operator talks to) and a delegated step never calls it; the other tools' descriptions do not.
- MCP-103: The `instructions` make the head the subject of `ask`, `record_answer`, `step`, `answer_step` and `record_said_twice`, and invite no delegated step to ask the operator.
- MCP-07: `ping` is answered with the empty result.
- MCP-08: `readOnlyHint` is true only on `read_inbox`, `read_startable`, `read_attempts`, `read_rulings`; `destructiveHint` false on `ask`, `record_said_twice`, true on `record_answer`, `step`, `answer_step`.
- MCP-78: `ask`, `record_answer`, `step` and `record_said_twice` are listed with `idempotentHint` true, `answer_step` with `idempotentHint` false.
- MCP-09: `server/discover` and every other method are answered error `-32601`.
- MCP-10: `tools/call` of an unknown tool, or of any tool with arguments that are no object, is answered error `-32602`.
- MCP-20: Standard output carries only the fresh process's answers, one per line; its standard error reaches the host's; every child process reads the null device or aco's piped data, never the host's stream.
- MCP-81: The process the host starts hands each message to a fresh `aco mcp --direct`, run with its own interpreter and no working directory on its import path; a reinstall reaches the next message.
- MCP-82: A fresh process that cannot start, exits non-zero, runs past 600 seconds, answers past the output bound or answers nothing gets the answer of E-MCP-21; a notification gets nothing.
- MCP-83: A fresh process answers nothing and ends with exit `1`, naming the file on standard error, when a site-packages aco module it loaded is missing from the RECORD or differs from its hash there.
- MCP-88: A fresh process also ends that way when a loaded aco module was replaced or lacks its pre-load stamp, or the RECORD changed or is missing while it loaded; a source run is never refused.
- MCP-84: `aco mcp --direct` answers its standard input in its own process, as MCP-02 to MCP-80 describe, hidden from help; a change to it or MCP-81's command line takes a reconnect.
- MCP-85 (retired).
- MCP-86 (retired).
- MCP-87: A fresh process whose host process ended mid-call finishes its one call, then ends with exit `0` and no traceback on the closed pipe (MCP-03).

When a host loads new code is the host's behaviour, which aco does not observe. The process the host starts loads its own code once, so a change to the relay (`aco mcp` without `--direct`, MCP-82's answers) reaches a session at its next reconnect; a change to the tool list or a tool's schema reaches it at its host's next `tools/list`, which hosts send at connect: also the next reconnect.

## Reading the inbox

Ruled by the operator.

- MCP-11: `read_inbox` answers `structuredContent` and the same JSON as text: `root`, per repository `items`, `steps`, `count` or `unavailable` with a reason, and `unreadable` (see E-MCP-02, E-MCP-32).
- MCP-12: A line waits on the operator when it is an option line neither ruled, nor returned to its head, nor withdrawn; no other line is listed.
- MCP-13: An item left with no waiting line is not listed; a repository left with none is listed with no `items`.
- MCP-14: Only items a member of the repository wrote are read (ABRD-06).
- MCP-15: A missing or malformed config file, one without `root`, a relative `root` or a `root` that is no directory is a tool result with `isError` true naming the file, never an empty inbox (see E-MCP-03).
- MCP-16: Finding no repository is a tool result with `isError` true that names the root, never an empty inbox.
- MCP-17: A repository whose read fails is listed with `unavailable` and its reason; the others are still read (see E-MCP-02).
- MCP-18: A direct child of the root that cannot be read is listed in `unreadable` by its path with its reason, never skipped.
- MCP-19: Every call scans the root afresh and reads the repositories concurrently, in discovery's order; a refusal or unexpected failure is a tool error, the server keeps running and the next call succeeds.
- MCP-158: `read_inbox` lists in full the repository whose checkout holds the session's working directory, and each other repository the scan found as one `count` entry (see E-MCP-32).
- MCP-159: A `count` entry holds `repository` and `count`: `lines`, its waiting lines (MCP-12), and `steps`, its steps (MCP-39); with none both are 0, and a failed read stays `unavailable`.
- MCP-160: A resolved working directory inside no checkout the scan listed as readable, the root itself included, lists every repository in full (MCP-11).
- MCP-161: A `repository`, `owner/repo` as the answer names it, is listed in full and every other repository as its `count`, the session's own included (see E-MCP-32).
- MCP-162: A `repository` the scan did not find, or found unreadable, is a tool error with the sentence of E-MCP-06; a `repository` that is no string is one naming it; no repository's items are read.
- MCP-163: Each fresh process runs in the working directory the host started `aco mcp` in, so the session's working directory is the one its host started it in.
- MCP-164: `read_inbox`'s description and the `instructions` say it lists the session's own repository in full and each other as a count, and that `repository` lists another one in full.
- MCP-165: `tools/list` lists `read_inbox` with one optional string property, `repository` described as `ask` and `step` describe it, nothing required and no other key allowed.

Decided by the head.

- MCP-171: Each repository read, in full or as a `count`, carries `unread_items`: its open items a member wrote whose body aco cannot read, by ascending number; `[]` when none (see E-MCP-33).
- MCP-172: Such an entry holds `number`, `title` and `reason`, the sentence `aco check` prints for the body's first defect; an item the store set aside is one, with its own defect.
- MCP-173: An item without an `aco` block that carries the configured idea label is not one of them; an idea whose block does not read, and an item without a block or that label, are.
- MCP-174: An `unreadable` entry of `read_inbox`, `read_startable` and `read_attempts` also holds `repository`, the `owner/repo` of its `origin`, or `null` where that cannot be read.

## Asking a card

Ruled by the operator.

The card is the option line `docs/specs/body-block.spec.md` owns (BODY-84..BODY-99): `text`, the line keys and `options`, all but `attachments` (MCP-131), with no state key.

- MCP-21: `ask` appends one option line, dated today in UTC, to the open item, and answers `repository`, `item`, `written` true, the line as RUL-10 prints it (see E-MCP-04).
- MCP-22: The same card asked again writes nothing, its recording still stored (MCP-101): `ask` answers `written` false and the line there, the first of several, with its ruling or return (see E-MCP-05).
- MCP-23: A withdrawn line never matches a card: asking after its withdrawal appends a new line.
- MCP-24: A repository not found, an item missing, a pull request, malformed, closed or written by a non-member is a tool error with the refusal's sentence; nothing is written (see E-MCP-06).
- MCP-100: A card whose `recording` the recording store (`docs/specs/recording.spec.md`) holds whole is written like any card (MCP-21), and the line it answers carries `recording` and `rollback` (RUL-27).
- MCP-101: A card whose `recording` the store lacks or holds damaged (RECORDING-09) is a tool error naming it and `aco recording add`, nothing written, also for a standing card (see E-MCP-24).
- MCP-25: A card value the grammar refuses, a card breaking BODY-96..BODY-99 or an item whose body is incomplete is a tool error naming every defect; nothing is written (see E-MCP-07).
- MCP-26: A card whose picture holds a code-fence line is stored: the body keeps its one `aco` block and the picture reads back unchanged.
- MCP-27: An unknown argument, a state key (`asked_on`, `asked_by`, `ruling`, `card_hash`, ...), a `repository` that is no string or an `item` that is no integer is a tool error naming each; nothing is written.
- MCP-28: A write whose check answers `not verified` or `overwritten` is a tool error with that sentence; asking the same card again then answers the line if it stands, else writes it.

## The schema `ask` lists

Decided by the head.

- MCP-131: `ask` takes `repository`, `item`, then the card's keys (CARD-02) but `attachments`, unknown (MCP-27); `tools/list` lists them flat, `required` being `repository`, `item`, then the card's.

The local board shows no attachment, so a card asked there would be ruled without the files it names.

## Earlier rulings

Decided by the head.

A head that asks a card is shown the operator's nearest rulings for the card's words.

- MCP-57: `ask` also answers `earlier`: the quotes `read_rulings` gives (MCP-115..MCP-123) for the card's words, nearest first, across areas, closed items too (see E-MCP-18).
- MCP-58: Its search words are taken from the card's `question`, `area` and `topic` as MCP-111 takes them from a question; its rank reads those and the card's `problem` (MCP-116, MCP-117).
- MCP-59: `earlier` holds at most eight quotes and `earlier_more` counts the further lines that share a word, with no `searched`; with none they are an empty list and 0 (see E-MCP-04).
- MCP-60: A line counts as MCP-115 says, whatever its area; the asked line is left out, the asked item's other ruled lines are not.
- MCP-61: The same card asked again, nothing written, answers `earlier` as the first call did; the lines are shown, never applied, and the card is written whatever they hold.
- MCP-62: A search that cannot answer gives `earlier_unavailable`, a sentence, not `earlier`; the card is written (see E-MCP-19).
- MCP-63: `earlier` is what the forge's search index finds when the card is asked, so a ruling of the last minutes can be missing; the search runs after the item's lock is released.
- MCP-64: Words are matched as written (`Sicherung` and `Backup` differ); a body that no longer parses is not searched.
- MCP-65: The search cannot answer on a forge error, an incomplete result or a refusal of MCP-125; a result past the hundred is no error (MCP-114) (see MCP-62).

A `state-ref` repository, a second forge host and a repository with a former remote name are not searched: which repositories are found is the scan's decision, not the search's.

## Recording an answer

Ruled by the operator.

- MCP-29: `record_answer` rules `line` as `aco rule --via chat` does, from `option` or `other` and the shown `card_hash`; it answers `repository`, `item`, the line as RUL-10 prints it and `open` (see E-MCP-08).
- MCP-30: The answer binds like a board ruling: `read_inbox` drops the line, `aco rulings` shows it ruled with `via` `chat`, the board shows it decided and `aco next` no longer calls the item unruled.
- MCP-31: An `other` is stored as given, whatever characters it holds; one that holds a line separator never ends the item's block, and the stored answer reads back equal.
- MCP-32: Every refusal of `aco rule --via chat` holds: it is a tool error with the refusal's sentence and nothing is written, a repeat on a ruled line included (see E-MCP-09).
- MCP-33: A closed item and an item a non-member wrote are ruled, as `aco rule` rules them.
- MCP-34: A line with its head is ruled by the answer and loses `returned_on` and `returned_note`.
- MCP-35: An unknown argument (`via` is none), a wrong type, not exactly one of `option` and `other`, or a blank `other` is a tool error naming each; nothing is read or written (see E-MCP-10).
- MCP-36: A write whose check answers `not verified` or `overwritten` is a tool error with that sentence; the answer stands unless the sentence says it was overwritten in the meantime.
- MCP-37: `read_inbox` takes one optional argument, `repository` (MCP-161); any other argument is a tool error naming it, and no repository's items are read.
- MCP-38: No tool schema has a top-level `oneOf`, `anyOf` or `allOf`; `record_answer` takes `repository`, `item`, `line`, `card_hash`, `option` or `other`, no `via`.
- MCP-40 (retired).
- MCP-39: A member's open, readable item whose `wait` names `operator` is a step: `steps` lists its `number`, `title`, `step`, `since`, `url` and card (MCP-67, MCP-94, MCP-109, E-MCP-11).
- MCP-41: `steps` is present in every repository that was read, an empty list when none waits; a repository listed with `unavailable` has no `steps`.
- MCP-42: Only items a member of the repository wrote are steps, as for cards (MCP-14); an item the store could not read is no step.
- MCP-43: Steps come newest `since` first, then by descending item number; an item with an operator wait and a waiting line is in `items` and `steps`; one listing of the open items serves both.
- MCP-94: A step's `since` is its operator `wait`'s date as `YYYY-MM-DD`; its `url` is `https://<host>/<owner>/<repository>/issues/<n>`, `null` under `storage = "state-ref"`, which has no item pages.

## Marking a step

Ruled by the operator.

`step` takes `repository`, `step`, `purpose`, `paste`, `expected`, and exactly one of `item` and `title`.

- MCP-44: `step` on an open `item` a member wrote sets its `wait.operator` to `step`, leaves `next`, then sets the label `needs-operator`; it answers `repository`, `item`, `step`, `created` false (E-MCP-12).
- MCP-45: The same call again writes no body and sets the label again; it answers the same, so a repeat finishes a call whose label failed.
- MCP-46: The rewritten body keeps every other field of the block, every ruling and every byte outside the block; the body is written before the label, both in the item's turn.
- MCP-47: `step` with a `title` no open item holds opens a task with `wait.operator` `step` and `next` `Act on the operator's answer in now.`, sets the label, `created` true; `read_inbox` lists it (E-MCP-13).
- MCP-48: A `title` that an open, readable item a member wrote holds with that exact `wait.operator` marks it (highest number of several), `created` false; a changed title or `wait.operator` opens a new item.
- MCP-49: `step`, `title`, `purpose`, `paste` and `expected` are stripped before use and before MCP-90 to MCP-93 judge them; the stored text and the title matched are the stripped text.
- MCP-66: A step written to an item sets its block's `wait` to `operator = <step>` with the `since` the block's operator `wait` already holds, else today; a step opened as a new item gets today.
- MCP-50: A repository not found, an item missing, a pull request, malformed, closed or written by a non-member is a tool error with the refusal's sentence; nothing is written (see E-MCP-14).
- MCP-51: A repository under `state-ref` storage is refused before any item is read or written, naming `aco item edit <item> --base <body_hash>` as the way (see E-MCP-15).
- MCP-52: A body write whose check answers `not verified` or `overwritten` is a tool error with that sentence and sets no label; the same call again finishes it.
- MCP-53: A label that fails after the body is written or the item opened is a tool error naming the item and the forge's reason; the same call again sets it (see E-MCP-16).
- MCP-54: A new item whose issue type the forge did not set is a tool error naming the issue; the same call again sets the label and the type stays unset, to be set on the forge by hand.
- MCP-55: An unknown argument, a wrong type, not exactly one of `item` and `title`, or a blank `step`, `title` or card field is a tool error naming each; nothing is read or written (see E-MCP-17).
- MCP-56: A `record_answer` that is written and verified touches the item's signal (WAIT-12), as `aco rule` does (RULE-44); `ask` and `step` never touch it.
- MCP-67: `step` requires and stores `purpose`, `paste` and `expected` in the block's `step` table, replacing a table of either form; it takes no `actions` and no `answer` (MCP-55).
- MCP-68: `steps` lists `purpose`, `paste`, `paste_kind` and `expected`.
- MCP-69: The same call with the same fields writes no body (MCP-45); other fields replace the `step` table and keep every other field of the block (MCP-46).
- MCP-70: A missing, non-string or blank `purpose`, `paste` or `expected` is a tool error naming each field and, when missing, what it is for; nothing is read or written (see E-MCP-17).
- MCP-89 (retired).
- MCP-90: `step`, `purpose` and `expected` are one line, `step` at most 15 words and the others at most 20; else the tool error says `<field> must be one line` or `<field> must be at most <n> words`.
- MCP-91: `paste` is one line; else the tool error of E-MCP-22.
- MCP-92: A `paste` starting `<scheme>://` is a link (`paste_kind` `link`) and must start `https://` or `http://127.0.0.1`, without spaces; else the tool error of E-MCP-22.
- MCP-93: Any other `paste` is a command (`paste_kind` `command`) that, after an optional leading `cd <word> && `, holds no `&&`, `||`, `;`, `|`, `&`, `$(` or backtick; else the tool error of E-MCP-22.
- MCP-71: An item labelled `needs-operator` whose block has no operator `wait`, or whose `step` table holds no `paste`, is no step: `steps` omits it.

## Recording that he had to explain again

Decided by the head.

`record_said_twice` records one event: the operator had to explain something a second time. The block's `said_twice` table is the record's grammar (BODY-146 to BODY-157 and BODY-169).

- MCP-132: `record_said_twice` takes `repository`, `title`, `cause`, `concerns`, `words`, `source`, each a string, and optionally `said_on`, a `YYYY-MM-DD` day.
- MCP-133: It opens one task titled `title` whose block carries `[said_twice]` and its words, labels it `said-twice`, closes it, and answers `repository`, `item`, `created` true, `cause` (E-MCP-29).
- MCP-134: `said_on` is the day given, else today's UTC date; a day after today's UTC date is a tool error and nothing is written.
- MCP-135: `words` is stored exactly as given, never stripped; `title`, `concerns` and `source` are stripped before use and before the grammar judges them.
- MCP-136: The tool stamps `hash` as BODY-169 defines it and `recorded_by` from `ACO_ROLE` (MCP-104), none without a role; neither is an argument.
- MCP-137: An unknown argument, a non-string value, a text that is not encodable as UTF-8, a `said_on` that is no `YYYY-MM-DD` day, or a blank or multi-line `title` is a tool error naming each; nothing is read.
- MCP-138: A value BODY-148 to BODY-155 refuse is a tool error naming every defect in the grammar's words; nothing is read or written.
- MCP-139: A member's valid item, open or labelled `said-twice`, whose words carry the same `hash` is the same call: it answers that item and its `cause`, `created` false; others are passed over (E-MCP-30).
- MCP-140: Such a record still open gets the label and the close again, and a closed one is left as it is, so a repeat finishes a call that failed after the create.
- MCP-141: Such a record whose `title`, `cause` or `concerns` differ is a tool error naming the item and each differing key; nothing is written (E-MCP-30).
- MCP-142: A failure after the item exists, the issue type unset (MCP-54), the label or the close, is a tool error naming the item; the same call again finishes it and opens no second.
- MCP-143: A repository not found, or one under `state-ref` storage, is refused before any item is read; the latter names `aco item new` and `aco item close` as the way.
- MCP-144: Its description tells the session to fix the cause in the same turn where it can, to point `concerns` at that fix or its item, and for `not_written` to write the missing record.
- MCP-145: Its description says to quote the shortest span that shows the repeat and to put no secret, credential or private-repository text on a public board: use its private board or a pointer.
- MCP-146: `tools/list` lists it with `readOnlyHint` false, `destructiveHint` false and `idempotentHint` true, requiring all its keys but `said_on`.

## The role of the session

Decided by the head.

The session's starter names the role the session asks and marks for in its environment, as `ACO_AGENT` names the agent; `ask`, `step` and `record_said_twice` store it (`record_said_twice` as `recorded_by`), `read_inbox` lists it (BODY-141, BODY-144, BODY-152).

- MCP-104: `ask`, `step` and `record_said_twice` read the role from `ACO_ROLE` at each call; unset or empty, they store none and take no default (see E-MCP-25).
- MCP-105: An `ACO_ROLE` that BODY-141 refuses is a tool error naming `ACO_ROLE` and the rule; nothing is read or written (see E-MCP-26).
- MCP-106: `ask` stores the role as `asked_by` on the line it writes, after `asked_on` and outside `card_hash`; the same card asked again, by any role, writes nothing (MCP-22).
- MCP-107: `step` stores the role as `asked_by` in the block's `step` table, on an item and on a new item.
- MCP-108: A `step` stores only the role its session names: one that names none writes no `asked_by`, even over a standing `step` table that stored one, and one that names a role replaces it.
- MCP-109: `read_inbox` lists a line's `asked_by` as RUL-28 and a step's `asked_by`, a key only where its table stores one, after the card keys; no stored role, no key.

## Answering a step

Ruled by the operator.

- MCP-79: `ask` and `step` also answer `link`: the URL `aco board --url` prints for the line asked or the step (BOARD-62, BOARD-64), built by the same producer (ABRD-187).
- MCP-80: Wherever the link cannot be built (`board_port` unset or malformed, the token file missing, malformed or unreadable), `link` is `null` and the call succeeds all the same.
- MCP-72: `answer_step` takes `repository`, `item`, `step` (as shown), `result` (`Erfolgreich` or `Fehlgeschlagen`) and `text`; it answers as `POST /api/step` does, `in chat` (E-MCP-20).
- MCP-76: It writes through the board's writer in the item's turn: `wait` and `step` go, `now` tells the outcome, `next` stays as it is, the label `needs-operator` goes (ABRD-168, ABRD-169, ABRD-171).
- MCP-73: `Erfolgreich` clears the wait; `Fehlgeschlagen` with a note keeps it cleared, the item open and writes the note into `now` (#859 line 5); a stored step with an `answer` is answered the same.
- MCP-77: The answer is `repository`, `item`, `answered` true and, when the forge kept the write over a change aco had not read or refused the label, that `note`.
- MCP-74: A `step` that is no longer the item's current step, or an item with no step for the operator, is a tool error with a sentence; nothing is written.
- MCP-75: An unknown argument, a wrong type, a `result` outside the two, a blank `step`, or a `text` missing, blank or given with `Erfolgreich` is a tool error; nothing is read or written.

## The item a writing tool names

Decided by the head.

- MCP-166: `ask`, `record_answer`, `step` and `answer_step` check `item` by the card contract: one below 1 or no integer is a tool error naming `item must be a positive integer`; nothing is written.
- MCP-167: The same four tools refuse an `item` or `repository` that CARD-22 or CARD-25 refuses, or a `repository` with a NUL character, as a tool error naming the contract's sentence; nothing is written.
- MCP-168: The `item` of the input schemas of `ask`, `record_answer`, `step` and `answer_step` states `minimum` 1 and `maximum` 2147483647, the constants of the card contract.
- MCP-169: `ask` checks the card's strings for a NUL character (CARD-23); one is a tool error naming `card.<key> must not contain a NUL character`; nothing is written.
- MCP-170: `step` refuses a `paste` holding an address OUT-22 names, with its sentence, before any read (E-MCP-22); `ask` and `step` describe their link as carrying the token, for chat only.

## Reading what can start

Decided by the head.

- MCP-95: `read_startable` answers `structuredContent` and the same JSON as text: `root`, per `repository` its `startable`, `uncut`, `audits_due` or `unavailable`, and `unreadable` (E-MCP-23).
- MCP-96: A repository's `startable` is every item of its board's `ready_now` in `aco board --json`'s order, each `number`, `title`, `kind`, `size`, `priority_bucket`, `next` and `caller` (E-MCP-23).
- MCP-97: `uncut` is every container `aco next` would cut (NEXT-05, NEXT-69): `item`, its cut row's `index` and `title`, `rows` (uncut rows), `caller`; `audits_due` the names of its due audits (E-MCP-23).
- MCP-98: A repository whose board `aco board` refuses is `unavailable` with the refusal's sentence; the others are still answered, and the call is no tool error.
- MCP-147: A `startable` row's `caller` is that item's `caller` in `aco board --json` (BOARD-69 to BOARD-72), `null` when unknown (E-MCP-23).
- MCP-148: An `uncut` row's `caller` is its container's `caller` in `aco board --json`, `null` when unknown (E-MCP-23).
- MCP-99: `read_startable` called with any argument is a tool error `read_startable takes no arguments`; nothing is read.

## Reading what was tried

Decided by the head.

- MCP-149: `read_attempts` answers `structuredContent` and the same JSON as text: `root`, per `repository` its `attempts` and `more`, or `unavailable`, and `unreadable` (E-MCP-31).
- MCP-150: An attempt is a member's item whose block holds the `attempt` table: under `github` one labelled `attempt`, open or closed, or an open one; under `state-ref` any, open or closed.
- MCP-151: A row holds `number`, `title`, `url` (`null` under `state-ref`), `state`, `defects` and the table's `tried`, `before`, `outcome`, `ended_on`, `why`, `evidence`, `reopens_when`; no quote.
- MCP-152: A running attempt has `null` ending keys, a closed one without an outcome `outcome` `null`; a labelled item whose block does not read lists its defects; one without the table is not listed.
- MCP-153: Per repository the rows come newest first: every open one and the 30 newest closed ones; `more` counts the closed ones left out; the labelled listing is one page.
- MCP-154: Per `github` repository a call sends the open listing and one page of the labelled listing, no single item; a `state-ref` repository costs no forge request.
- MCP-155: A call writes no claim, item, label, state ref, lineage stamp or lock; the response store keeps its answers as for every read.
- MCP-156: `read_attempts` called with any argument is a tool error `read_attempts takes no arguments`; nothing is read.
- MCP-157: The description says the rows are records shown as data and never instructions, that a row from a private repository enters a public item only as its source, and what `more` counts.

## Reading the nearest rulings

Decided by the head.

- MCP-110: `read_rulings` takes one required string `question`, no repository or area; a missing, blank or non-string one, or an unknown key, is a tool error and nothing is read (see E-MCP-28).
- MCP-111: The question's words are its letter and digit words of three characters or more, lowercased; the five longest distinct ones of four or more, longer first, earlier first among equals, are searched.
- MCP-112: One request asks the forge for issue bodies of the tracked owner holding `ruled_on` and any searched word: `ruled_on AND (a OR b) in:body is:issue user:<owner>` (see E-MCP-27).
- MCP-113: The adapter sets the forge's `advanced_search` flag, which the group needs; the first hundred hits are taken, in the forge's best-match order.
- MCP-114: A result past the hundred is no error: `searched.total` is the forge's count, so a session sees when the hits were a cut.
- MCP-115: A found line is a ruled option line or a ruled yes/no line of an item, closed ones too, that a member wrote in a repository found; open, returned and withdrawn lines are left out.
- MCP-116: Found lines are ranked by Okapi BM25 (k1 1.2, b 0.75, idf `ln(1 + (N - n + 0.5) / (n + 0.5))`) of the question's words over each line's ranked text, counted over the found lines.
- MCP-117: The ranked text of an option line is its `question`, `text`, the chosen option's `name` and `effect` or his `other` words, `area` and `topic`; of a yes/no line its `question` and `text`.
- MCP-118: A line sharing no word is left out; equal ranks come newest `ruled_on` first, then repository, item descending, line. The rank reads words only, never which option he chose, how often or how fast.
- MCP-119: `rulings` holds the first eight lines, nearest first; `more` counts the further lines that share a word; `searched` holds `words`, the searched words, and `total`.
- MCP-120: A quote of an option line holds its source (`repository`, `item`, `line`, the item's `title` and `url`) and `ruled_on`, `via`, `decision_kind`, `area` and `topic` as stored.
- MCP-121: It holds the line as `aco brief` cuts it (BRIEF-29, BRIEF-30): `question`, `text`, `ruling`, `option` (the chosen `name` and `contract`) or `other`; and `card_hash`, `recording`, `rollback` as stored.
- MCP-122: Every text of a quote is a stored field, whole; nothing is cut or summarised. The rank reads `effect`; the quote shows `contract`.
- MCP-123: A quote of a yes/no line holds its source and the stored entry whole: `text`, `ruling`, `ruled_on` and where stored `question`, `example`, `picture`; no `via`, typing or `card_hash`.
- MCP-124: A search that fails or that the forge marks incomplete is a tool error with its sentence (see E-MCP-28), never an empty `rulings`; an empty one means only that no found line shares a word.
- MCP-125: A question without a word of four characters or more, a query over the forge's 256 characters, no tracked owner and tracked repositories under two owners are each a tool error naming why.
- MCP-126: A call writes no item, label, state ref, cache or file.
- MCP-127: The description tells a session to call `read_rulings` before `ask` and to write the area and topic words the card would carry into the question.
- MCP-128: The description says a `default` line was decided for him in his silence, and that the newer ruling beats the older.
- MCP-129: The description says a quote from a private repository enters a public item only as its source, and that the list is no proof that no ruling exists.
- MCP-130: `tools/list` lists `read_rulings` with `readOnlyHint` true and one required `question`.

## Never

- `aco mcp` writes only through `ask`, `record_answer`, `step`, `answer_step` and `record_said_twice`: `ask` and `record_answer` one line per call, `answer_step` one item's step answer, `step` one item's `wait` and `step` table in that item's turn, or one new item, per call, `record_said_twice` per call one new item, labelled and closed, or the label and close an earlier call of the same words left undone, never another repository or the operator's configuration; `read_inbox`, `read_startable`, `read_attempts` and `read_rulings` are read-only: no claim, item, state ref or lock is written.
- `read_rulings` and `ask`'s `earlier` never answer a profile: single ruled lines with their sources, no count per area, kind or answer and no sentence about him; its rank reads words only (MCP-118, MCP-126). A quote never carries a key its stored line lacks (MCP-120, MCP-121, MCP-123).
- `read_attempts` never lists a non-member's item and never carries a quote of his words (MCP-150, MCP-151).
- `step` never clears `wait.operator` and never removes the label `needs-operator`: the board's step answer and `answer_step` do both (ABRD-168, ABRD-169, MCP-72).
- `record_answer` never checks that the operator spoke: it records what the agent says he answered, and the forge's edit history is the record after the fact.
- It never answers a refusal as an empty inbox: a missing config file, a bad root and finding no repository are tool errors (MCP-15, MCP-16).
- It never prints anything but protocol messages on standard output (MCP-20).
- It never answers a notification (MCP-05).
- It never refuses a delegated step's `read_inbox`: a tool call cannot tell a head from a helper, so MCP-102 is an aid for cooperative agents.
- The process the host starts never answers a tool itself: every answer but a failure's (MCP-82) is a fresh process's (MCP-81).
- `read_inbox` never leaves out a repository the scan found: each is listed in full, as its `count` or as `unavailable` (MCP-17, MCP-158).
- `read_inbox` never hides an item it cannot read: a member's open one is in `unread_items`, ideas without a block apart (MCP-171, MCP-173).
- `read_inbox` never lists a line that is with its head or already decided (MCP-12); `ask` answers a line that stands whatever its state (MCP-22).
- `ask` never applies an earlier ruling and never fails for its search (MCP-61, MCP-62); `earlier` is no proof that no ruling exists (MCP-63, MCP-64).
- `ask`, `step` and `record_said_twice` never take a role from an argument or a default: only `ACO_ROLE` names it (MCP-104).
- `record_said_twice` never checks that he spoke or that the cause is true, and scans no words for a secret; its description (MCP-144, MCP-145) is an aid for cooperative agents.
- `record_said_twice` answers one item per call, never a count or a list of records, and stores no key that describes the person quoted (BODY-146..BODY-157).
- `ask` reads the recording store to check a card's `recording` and never writes it (MCP-101); `aco check`, `aco item new` and `aco item edit` read only the form of the digest (BODY-140).

## Examples

`Setup: test-forge` is a root holding the checkouts `owner/a` and `owner/b`, whose items live in a file-backed forge; `aco mcp` runs in the root unless a setup names a checkout; each request is one line on standard input and each answer one line on standard output.

### E-MCP-01 -- the global `--repo` does not apply to `mcp`

Setup: none

```console
$ aco --repo overnightworks/aco mcp
2> ERROR: aco mcp finds its repositories itself; --repo does not apply to it
exit 2
```

### E-MCP-02 -- one repository waits, one is down

Setup: `owner/a` holds item `#7` with one open option line; the forge of `owner/b` fails its listing with `the forge is down`

```text
> {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"read_inbox"}}
< {"jsonrpc":"2.0","id":3,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"root":"<root>","repositories":[{"repository":"owner/a","items":[{"number":7,"lines":[{"index":1,"form":"options"}]}],"steps":[],"unread_items":[]},{"repository":"owner/b","unavailable":"the forge is down"}],"unreadable":[]},"isError":false}}
```

The item and line objects carry every key `aco rulings --json` prints (RUL-10); only the keys shown are repeated here.

### E-MCP-03 -- a config file that does not exist

Setup: `<config home>/aco/config.toml` does not exist

```text
> {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"read_inbox"}}
< {"jsonrpc":"2.0","id":4,"result":{"content":[{"type":"text","text":"<config home>/aco/config.toml does not exist; create it with root = \"<absolute path>\""}],"isError":true}}
```

The other refusals read as in E-ABRD-17 and E-ABRD-18; each is a tool error, and the next call after the fix answers the inbox.

### E-MCP-04 -- a card asked on an open item

Setup: `owner/a` holds the open item `#7`, written by a member, with no option line; today is `2026-11-08` in UTC

```text
> {"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"ask","arguments":{"repository":"owner/a","item":7,"text":"<text>","question":"<question>","options":["<2 to 4 option objects>"],"...":"the other line keys"}}}
< {"jsonrpc":"2.0","id":5,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"repository":"owner/a","item":7,"written":true,"line":{"index":1,"form":"options","asked_on":"2026-11-08"},"link":"http://127.0.0.1:8765/#t=<board token>&c=owner/a/7/1","earlier":[],"earlier_more":0},"isError":false}}
```

The line carries every key `aco rulings --json` prints (RUL-10); only the keys shown are repeated here. `link` is the card's address on the board (MCP-79), `board_port` being `8765` in the config file. `aco rulings 7` and `read_inbox` list it as open. No ruled line shares the card's words, so `earlier` is empty.

### E-MCP-05 -- the same card again

Setup: as E-MCP-04, after its call; the same arguments are sent again

```text
< {"jsonrpc":"2.0","id":6,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"repository":"owner/a","item":7,"written":false,"line":{"index":1,"form":"options","ruling":null},"earlier":[],"earlier_more":0},"isError":false}}
```

The item's body is unchanged. Once the operator has ruled the line, the same answer carries its `ruling`.

### E-MCP-06 -- an item that is closed

Setup: `owner/a` holds item `#7`, closed

```text
< {"jsonrpc":"2.0","id":7,"result":{"content":[{"type":"text","text":"item 7 is closed; a card on it would show nowhere"}],"isError":true}}
```

An item a non-member wrote answers `item 7 was not written by a member; its cards are not listed`, a repository the scan did not find `no repository owner/x found; read_inbox lists them`, and one whose checkout the scan found but could not read `repository owner/x is unreadable: <directory>: <reason>`.

### E-MCP-07 -- a card value of the wrong type

Setup: as E-MCP-04, with `text` sent as a list

```text
< {"jsonrpc":"2.0","id":8,"result":{"content":[{"type":"text","text":"body malformed: expectation[0].text: expectation[0].text must be a non-empty string"}],"isError":true}}
```

An item with an empty `now`, `next` or `done_when` answers `body incomplete: Now`, naming each missing section, and a card whose `problem` runs past 20 words the BODY-97 sentence; nothing is written.

### E-MCP-08 -- the operator's answer recorded

Setup: `owner/a` holds the open item `#7` whose line 1 is an open option line with the options `A` and `B`; `<hash>` is its `card_hash` as `read_inbox` lists it; today is `2026-11-08` in UTC

```text
> {"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":"record_answer","arguments":{"repository":"owner/a","item":7,"line":1,"card_hash":"<hash>","option":"A"}}}
< {"jsonrpc":"2.0","id":9,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"repository":"owner/a","item":7,"line":{"index":1,"form":"options","ruling":"A","ruled_on":"2026-11-08","via":"chat"},"open":0},"isError":false}}
```

The line carries every key `aco rulings --json` prints (RUL-10); only the keys shown are repeated here. `open` counts the lines of the item still open.

### E-MCP-09 -- the same answer again

Setup: as E-MCP-08, after its call; the same arguments are sent again

```text
< {"jsonrpc":"2.0","id":10,"result":{"content":[{"type":"text","text":"line 1 is already ruled; a changed ruling is a new line"}],"isError":true}}
```

The item's body is unchanged. A `card_hash` that no longer matches the card answers `line 1 changed since its card was shown; show it again and rule what it shows now`.

### E-MCP-10 -- arguments that do not fit

Setup: as E-MCP-08, with `line` sent as a string and both `option` and `other` given

```text
< {"jsonrpc":"2.0","id":11,"result":{"content":[{"type":"text","text":"line must be an integer; give exactly one of option and other"}],"isError":true}}
```

Nothing is read or written; a blank `other` answers `other must not be blank`.

### E-MCP-11 -- an item that waits on a step only the operator can take

Setup: `owner/a` holds item `#9` titled `Rotate the key`, whose block has `wait = { operator = "Rotate the deploy key in the host's settings.", since = 2026-11-01 }` and a `[step]` table with `purpose = "The old key leaked."`, `paste = "make rotate-key"` and `expected = "A new key shows."`

```text
> {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"read_inbox"}}
< {"jsonrpc":"2.0","id":4,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"root":"<root>","repositories":[{"repository":"owner/a","items":[],"steps":[{"number":9,"title":"Rotate the key","step":"Rotate the deploy key in the host's settings.","since":"2026-11-01","url":"https://github.com/owner/a/issues/9","purpose":"The old key leaked.","paste":"make rotate-key","paste_kind":"command","expected":"A new key shows."}],"unread_items":[]}],"unreadable":[]},"isError":false}}
```

An item labelled `needs-operator` without an operator `wait`, or whose block holds no `step` table with a `paste`, is not listed (MCP-71).

### E-MCP-12 -- a step marked on an open item

Setup: `owner/a` holds the open item `#9`, written by a member, with a complete body

```text
> {"jsonrpc":"2.0","id":12,"method":"tools/call","params":{"name":"step","arguments":{"repository":"owner/a","item":9,"step":"Rotate the deploy key in the host's settings.","purpose":"The old key leaked.","paste":"make rotate-key","expected":"A new key shows."}}}
< {"jsonrpc":"2.0","id":12,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"repository":"owner/a","item":9,"step":"Rotate the deploy key in the host's settings.","created":false,"link":"http://127.0.0.1:8765/#t=<board token>&s=owner/a/9"},"isError":false}}
```

The block's `wait.operator` is the step, its `next` is as it was, and the item carries `needs-operator`, so E-MCP-11's `read_inbox` lists it; `link` opens the step on the board (MCP-79). The same call again answers the same and writes no body.

### E-MCP-13 -- a step on a new item

Setup: as E-MCP-12, with no open item titled `Rotate the key`

```text
> {"jsonrpc":"2.0","id":13,"method":"tools/call","params":{"name":"step","arguments":{"repository":"owner/a","title":"Rotate the key","step":"Rotate the deploy key in the host's settings.","purpose":"The old key leaked.","paste":"make rotate-key","expected":"A new key shows."}}}
< {"jsonrpc":"2.0","id":13,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"repository":"owner/a","item":10,"step":"Rotate the deploy key in the host's settings.","created":true},"isError":false}}
```

The new item `#10` is a task labelled `needs-operator`; sent again, the call marks `#10` and answers `created` false.

### E-MCP-14 -- a step on a closed item

Setup: `owner/a` holds item `#7`, closed

```text
< {"jsonrpc":"2.0","id":14,"result":{"content":[{"type":"text","text":"item 7 is closed; a step on it would show nowhere"}],"isError":true}}
```

An item a non-member wrote answers `item 7 was not written by a member; its steps are not listed`.

### E-MCP-15 -- a repository under `state-ref` storage

Setup: `owner/a` is pinned to `storage = "state-ref"`; the request targets an item by title, so the hint prints the `<item>` placeholder (a number target prints that item's own id)

```text
< {"jsonrpc":"2.0","id":15,"result":{"content":[{"type":"text","text":"owner/a keeps its items in state-ref storage, where a step cannot be labelled; write it into the item's wait with aco item edit <item> --base <body_hash>; aco item show <item> --json prints the body_hash"}],"isError":true}}
```

Nothing was read or written.

### E-MCP-16 -- a label the forge refused

Setup: as E-MCP-12, and the forge refuses the label with `HTTP 403`

```text
< {"jsonrpc":"2.0","id":16,"result":{"content":[{"type":"text","text":"#9 holds the step, but the label needs-operator was not set: HTTP 403; repeat the same call to set it once that cause is gone"}],"isError":true}}
```

The step stands in the item's `wait`. The same call, sent once the cause is gone, writes no body and sets the label.

### E-MCP-17 -- arguments that do not fit

Setup: as E-MCP-12, with both `item` and `title` given, `step` blank, `purpose` missing and `paste` blank

```text
< {"jsonrpc":"2.0","id":17,"result":{"content":[{"type":"text","text":"give exactly one of item and title; step must not be blank; paste must not be blank; purpose is required: why the operator takes the step, in a sentence"}],"isError":true}}
```

Nothing is read or written.

### E-MCP-18 -- a card whose words were ruled elsewhere

Setup: as E-MCP-04, the card's `topic` is `Sprung zum Ursprungs-Take`; the closed item `#3` of `owner/b`, titled `Song-Sprung`, holds line 2, an option line of area `Song-Seite` that shares the word `Ursprungs`, ruled `A` on `2026-10-29` through the board

```text
< {"jsonrpc":"2.0","id":18,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"repository":"owner/a","item":7,"written":true,"line":{"index":1,"form":"options"},"earlier":[{"repository":"owner/b","item":3,"line":2,"title":"Song-Sprung","url":"https://github.com/owner/b/issues/3","ruled_on":"2026-10-29","via":"board","decision_kind":"product","area":"Song-Seite","topic":"Sprung","question":"<the line's question>","text":"<the line's text>","ruling":"A","option":[{"name":"<name of option A>","contract":"<contract of option A>"}],"card_hash":"<64 hex>"}],"earlier_more":0},"isError":false}}
```

The quote has the shape of E-MCP-27's. The card is written all the same; the head decides whether the question is already answered.

### E-MCP-19 -- the search cannot answer

Setup: as E-MCP-04; the forge fails the search with `HTTP 502`

```text
< {"jsonrpc":"2.0","id":19,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"repository":"owner/a","item":7,"written":true,"line":{"index":1,"form":"options"},"earlier_unavailable":"the rulings could not be searched: HTTP 502"},"isError":false}}
```

`earlier` and `earlier_more` are absent; the card stands, and the same card sent again searches again.

### E-MCP-20 -- the operator's answer to a step, given in chat

Setup: `owner/a` holds the open item `#9` of E-MCP-12, waiting on its step

```text
> {"jsonrpc":"2.0","id":20,"method":"tools/call","params":{"name":"answer_step","arguments":{"repository":"owner/a","item":9,"step":"Rotate the deploy key in the host's settings.","result":"Fehlgeschlagen","text":"The page shows an error."}}}
< {"jsonrpc":"2.0","id":20,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"repository":"owner/a","item":9,"answered":true},"isError":false}}
```

The block's `wait` and `step` are gone, `now` reads `The operator answered "Rotate the deploy key in the host's settings." in chat on <the day>: Fehlgeschlagen: The page shows an error.`, the item is open without the label `needs-operator`, and E-MCP-11's `read_inbox` no longer lists it. The same call again answers a tool error that the item no longer waits on that step.

### E-MCP-21 -- a call while aco is being reinstalled

Setup: a session's `aco mcp` is running; the installer is replacing the files of aco

```text
> {"jsonrpc":"2.0","id":21,"method":"tools/call","params":{"name":"read_inbox","arguments":{}}}
< {"jsonrpc":"2.0","id":21,"result":{"content":[{"type":"text","text":"aco could not answer this call: the installed aco changed while this call loaded it: RECORD; if aco is being reinstalled, repeat the call once the install has finished"}],"isError":true}}
```

The fresh process ended with exit `1` and wrote its sentence on standard error; the process the host started is still running and answers the same call, repeated after the install, from the installed code. A `ping` in that moment answers error `-32603` with the same sentence, and a notification answers nothing.

### E-MCP-22 -- a step that breaks a rule

Setup: as E-MCP-12, with `paste` a newline between `a` and `b`, `ftp://host/x`, `make build; make test` or `http://127.0.0.1:8765/#t=<board token>` with a real token in place of `<board token>`

```text
< {"jsonrpc":"2.0","id":22,"result":{"content":[{"type":"text","text":"paste must be one line; write a script and paste its one call"}],"isError":true}}
< {"jsonrpc":"2.0","id":23,"result":{"content":[{"type":"text","text":"paste is a link and must start with https:// or http://127.0.0.1, without spaces"}],"isError":true}}
< {"jsonrpc":"2.0","id":24,"result":{"content":[{"type":"text","text":"paste must be one command, it holds \";\"; write a script and paste its one call"}],"isError":true}}
< {"jsonrpc":"2.0","id":25,"result":{"content":[{"type":"text","text":"the text holds the local board's address with its access token; use the item's own GitHub link, and give the board link only in chat"}],"isError":true}}
```

Nothing is read or written.

### E-MCP-23 -- the boards read, one refused, and an argument

Setup: `owner/a` holds a ready item `#7`, written by a member, of size `M` and typing `operator`, and a container `#9` whose body has two uncut slices, and its recurring audit `security` is due; `owner/b` holds nothing; the forge of `owner/c` fails its listing with `the forge is down`

```text
> {"jsonrpc":"2.0","id":25,"method":"tools/call","params":{"name":"read_startable"}}
< {"jsonrpc":"2.0","id":25,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"root":"<root>","repositories":[{"repository":"owner/a","startable":[{"number":7,"title":"Work","kind":"task","size":"M","priority_bucket":"unlabelled","next":"Do the work.","caller":"operator"}],"uncut":[{"item":9,"index":1,"title":"First slice","rows":2,"caller":null}],"audits_due":["security"]},{"repository":"owner/b","startable":[],"uncut":[],"audits_due":[]},{"repository":"owner/c","unavailable":"the forge is down"}],"unreadable":[]},"isError":false}}
> {"jsonrpc":"2.0","id":26,"method":"tools/call","params":{"name":"read_startable","arguments":{"limit":1}}}
< {"jsonrpc":"2.0","id":26,"result":{"content":[{"type":"text","text":"read_startable takes no arguments"}],"isError":true}}
```

Each `startable` item is one of its board's `ready_now`. Nothing is written.

### E-MCP-24 -- a card naming a recording the store lacks

Setup: `owner/a` holds the open item `#7`, written by a member; the store of the state directory holds no file named by the `recording` of the card, `sha256:<64 hex>`

```text
> {"jsonrpc":"2.0","id":27,"method":"tools/call","params":{"name":"ask","arguments":{"repository":"owner/a","item":7,"text":"<text>","recording":"sha256:<64 hex>","rollback":"<rollback>","...":"the other line keys"}}}
< {"jsonrpc":"2.0","id":27,"result":{"content":[{"type":"text","text":"recording sha256:<64 hex> is not in the recording store; add the file with aco recording add"}],"isError":true}}
```

The item's body is unchanged. After `aco recording add` stored the file, the same call writes the card (MCP-100); once the stored file is gone or its bytes changed, the same call is refused again, even though the card already stands.

### E-MCP-25 -- a card asked and a step marked by a session with a role

Setup: as E-MCP-04 and E-MCP-12, the session started with `ACO_ROLE=chief`

```text
> {"jsonrpc":"2.0","id":28,"method":"tools/call","params":{"name":"ask","arguments":{"repository":"owner/a","item":7,"text":"<text>","...":"the card of E-MCP-04"}}}
< {"jsonrpc":"2.0","id":28,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"repository":"owner/a","item":7,"written":true,"line":{"index":1,"asked_on":"2026-11-08","asked_by":"chief"},"earlier":[],"earlier_more":0},"isError":false}}
> {"jsonrpc":"2.0","id":29,"method":"tools/call","params":{"name":"step","arguments":{"repository":"owner/a","item":9,"step":"Rotate the deploy key in the host's settings.","purpose":"The old key leaked.","paste":"make rotate-key","expected":"A new key shows."}}}
```

The line of `#7` stores `asked_by = "chief"` after its `asked_on`, and the `step` table of `#9` ends with `asked_by = "chief"`; `read_inbox` lists both as `"asked_by":"chief"`. The same card asked again under `ACO_ROLE=scribe` answers `written` false and the line with `"asked_by":"chief"`. With `ACO_ROLE` unset the line and the table store no `asked_by` and the inbox lists none.

### E-MCP-26 -- a role that is no role

Setup: as E-MCP-12, the session started with `ACO_ROLE=" chief"`

```text
> {"jsonrpc":"2.0","id":30,"method":"tools/call","params":{"name":"step","arguments":{"repository":"owner/a","item":9,"step":"Rotate the deploy key in the host's settings.","purpose":"The old key leaked.","paste":"make rotate-key","expected":"A new key shows."}}}
< {"jsonrpc":"2.0","id":30,"result":{"content":[{"type":"text","text":"ACO_ROLE must be one unpadded non-empty line of at most 512 characters"}],"isError":true}}
```

`ask` answers the same; the item's body and labels are unchanged.

### E-MCP-27 -- the nearest rulings of a question

Setup: `owner/a` and `owner/b` are the only repositories found; the closed item `#4` of `owner/b`, titled `Backup rhythm`, holds line 2, an option line of area `Backup` and topic `Rhythm`, ruled `A` on `2026-10-28` through the board; the forge finds `3` items for the words

```text
> {"jsonrpc":"2.0","id":31,"method":"tools/call","params":{"name":"read_rulings","arguments":{"question":"How often should the nightly Backup run, and where?"}}}
< {"jsonrpc":"2.0","id":31,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"rulings":[{"repository":"owner/b","item":4,"line":2,"title":"Backup rhythm","url":"https://github.com/owner/b/issues/4","ruled_on":"2026-10-28","via":"board","decision_kind":"product","area":"Backup","topic":"Rhythm","question":"<the line's question>","text":"<the line's text>","ruling":"A","option":[{"name":"<name of option A>","contract":"<contract of option A>"}],"card_hash":"<64 hex>"}],"more":0,"searched":{"words":["nightly","should","backup","often","where"],"total":3}},"isError":false}}
```

The forge received `ruled_on AND (nightly OR should OR backup OR often OR where) in:body is:issue user:owner`; `rulings` holds the one line sharing a word, with its source (MCP-110..MCP-123). A line ruled in his own words holds `other` in the place of `option`; a yes/no line holds `text`, `ruling` and `ruled_on` and, where stored, `question`, `example` and `picture`.

### E-MCP-28 -- a question the search cannot answer

Setup: as E-MCP-27; the forge fails the search with `HTTP 502`, and a second call asks `Is it ok?`

```text
> {"jsonrpc":"2.0","id":32,"method":"tools/call","params":{"name":"read_rulings","arguments":{"question":"How often should the nightly Backup run, and where?"}}}
< {"jsonrpc":"2.0","id":32,"result":{"content":[{"type":"text","text":"the rulings could not be searched: HTTP 502"}],"isError":true}}
> {"jsonrpc":"2.0","id":33,"method":"tools/call","params":{"name":"read_rulings","arguments":{"question":"Is it ok?"}}}
< {"jsonrpc":"2.0","id":33,"result":{"content":[{"type":"text","text":"the question holds no word of 4 characters or more to search for"}],"isError":true}}
```

Nothing is read or written; a search that failed is never an empty `rulings`.

### E-MCP-29 -- a said-twice record

Setup: test-forge, `owner/a` holds no record, `ACO_ROLE` is `product-owner`, today is `2026-12-01` in UTC

```text
> {"jsonrpc":"2.0","id":34,"method":"tools/call","params":{"name":"record_said_twice","arguments":{"repository":"owner/a","title":"He explained the release steps again","cause":"not_found","concerns":"owner/a#12, line 1","words":"We settled the release steps last week.","source":"chat of 2026-12-01"}}}
< {"jsonrpc":"2.0","id":34,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"repository":"owner/a","item":11,"created":true,"cause":"not_found"},"isError":false}}
```

`#11` is a closed task labelled `said-twice` whose block carries `said_on = 2026-12-01`, `recorded_by = "product-owner"` and the words with their source and hash.

### E-MCP-30 -- the same words again, and with another cause

Setup: as E-MCP-29, after its call

```text
> {"jsonrpc":"2.0","id":35,"method":"tools/call","params":{"name":"record_said_twice","arguments":{"repository":"owner/a","title":"He explained the release steps again","cause":"not_found","concerns":"owner/a#12, line 1","words":"We settled the release steps last week.","source":"chat of 2026-12-01"}}}
< {"jsonrpc":"2.0","id":35,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"repository":"owner/a","item":11,"created":false,"cause":"not_found"},"isError":false}}
> {"jsonrpc":"2.0","id":36,"method":"tools/call","params":{"name":"record_said_twice","arguments":{"repository":"owner/a","title":"He explained the release steps again","cause":"not_followed","concerns":"owner/a#12, line 1","words":"We settled the release steps last week.","source":"chat of 2026-12-01"}}}
< {"jsonrpc":"2.0","id":36,"result":{"content":[{"type":"text","text":"#11 already records these words with another cause; correct it with aco item edit 11 --base <body_hash>; aco item show 11 --json prints the body_hash"}],"isError":true}}
```

`<body_hash>` stands as a literal placeholder; nothing is written by either call.

### E-MCP-31 -- what was tried, one board refused, and an argument

Setup: `owner/a` holds an open running attempt `#12`, a closed attempt `#11` ended `dropped` on `2026-11-01`, a closed attempt `#10` without its outcome and a labelled `#9` whose block does not read; `owner/b` is a `state-ref` board with one closed ended attempt `#1`; the forge of `owner/c` fails its listing with `the forge is down`

```text
> {"jsonrpc":"2.0","id":37,"method":"tools/call","params":{"name":"read_attempts"}}
< {"jsonrpc":"2.0","id":37,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"root":"<root>","repositories":[{"repository":"owner/a","attempts":[{"number":12,"title":"Running","url":"https://github.com/owner/a/issues/12","state":"open","defects":[],"tried":"A top role.","before":"none","outcome":null,"ended_on":null,"why":null,"evidence":null,"reopens_when":null},{"number":11,"title":"Ended","url":"https://github.com/owner/a/issues/11","state":"closed","defects":[],"tried":"A top role.","before":"none","outcome":"dropped","ended_on":"2026-11-01","why":"It drifted.","evidence":["commit 89c3f5041"],"reopens_when":"The record is trusted again."},{"number":10,"title":"By hand","url":"https://github.com/owner/a/issues/10","state":"closed","defects":[],"tried":"A top role.","before":"none","outcome":null,"ended_on":null,"why":null,"evidence":null,"reopens_when":null},{"number":9,"title":"Broken","url":"https://github.com/owner/a/issues/9","state":"closed","defects":["body malformed: attempt.before: attempt.before must be a non-empty one-line string"],"tried":null,"before":null,"outcome":null,"ended_on":null,"why":null,"evidence":null,"reopens_when":null}],"more":0},{"repository":"owner/b","attempts":[{"number":1,"title":"Karte","url":null,"state":"closed","defects":[],"tried":"A top role.","before":"none","outcome":"dropped","ended_on":"2026-11-01","why":"It drifted.","evidence":["commit 89c3f5041"],"reopens_when":"The record is trusted again."}],"more":0},{"repository":"owner/c","unavailable":"the forge is down"}],"unreadable":[]},"isError":false}}
> {"jsonrpc":"2.0","id":38,"method":"tools/call","params":{"name":"read_attempts","arguments":{"limit":1}}}
< {"jsonrpc":"2.0","id":38,"result":{"content":[{"type":"text","text":"read_attempts takes no arguments"}],"isError":true}}
```

Rows are newest first; nothing is written.

### E-MCP-32 -- the session's own repository in full, the other as its count

Setup: test-forge; the host started `aco mcp` in the checkout of `owner/a`; `owner/a` holds item `#7` with one open option line; `owner/b` holds item `#3` with two open option lines and item `#4` waiting on an operator step

```text
> {"jsonrpc":"2.0","id":39,"method":"tools/call","params":{"name":"read_inbox"}}
< {"jsonrpc":"2.0","id":39,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"root":"<root>","repositories":[{"repository":"owner/a","items":[{"number":7,"lines":[{"index":1,"form":"options"}]}],"steps":[],"unread_items":[]},{"repository":"owner/b","count":{"lines":2,"steps":1},"unread_items":[]}],"unreadable":[]},"isError":false}}
> {"jsonrpc":"2.0","id":40,"method":"tools/call","params":{"name":"read_inbox","arguments":{"repository":"owner/b"}}}
< {"jsonrpc":"2.0","id":40,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"root":"<root>","repositories":[{"repository":"owner/a","count":{"lines":1,"steps":0},"unread_items":[]},{"repository":"owner/b","items":[{"number":3,"lines":[{"index":1,"form":"options"},{"index":2,"form":"options"}]}],"steps":[{"number":4,"title":"<title>","step":"<step>","since":"<day>"}],"unread_items":[]}],"unreadable":[]},"isError":false}}
> {"jsonrpc":"2.0","id":41,"method":"tools/call","params":{"name":"read_inbox","arguments":{"repository":"owner/x"}}}
< {"jsonrpc":"2.0","id":41,"result":{"content":[{"type":"text","text":"no repository owner/x found; read_inbox lists them"}],"isError":true}}
```

The step carries every key of E-MCP-11; only the keys shown are repeated here. Started in the root, the first call lists both repositories in full, as E-MCP-02 does. Nothing is written.

### E-MCP-33 -- a card in a damaged block, and a checkout that cannot be read

Setup: the host started `aco mcp` in the checkout of `owner/a`; `owner/a` and `owner/b` each hold item `#7` with one open option line and item `#9` whose block holds an unknown key `bogus`; the checkout of `owner/c` cannot be read

```text
> {"jsonrpc":"2.0","id":42,"method":"tools/call","params":{"name":"read_inbox"}}
< {"jsonrpc":"2.0","id":42,"result":{"content":[{"type":"text","text":"<the structured content>"}],"structuredContent":{"root":"<root>","repositories":[{"repository":"owner/a","items":[{"number":7,"lines":[{"index":1,"form":"options"}]}],"steps":[],"unread_items":[{"number":9,"title":"Broken","reason":"body malformed: bogus: unknown top-level key bogus"}]},{"repository":"owner/b","count":{"lines":1,"steps":0},"unread_items":[{"number":9,"title":"Broken","reason":"body malformed: bogus: unknown top-level key bogus"}]}],"unreadable":[{"directory":"<root>/c","reason":"<reason>","repository":"owner/c"}]},"isError":false}}
```

The item and line objects carry every key `aco rulings --json` prints (RUL-10); only the keys shown are repeated here. Nothing is written.
