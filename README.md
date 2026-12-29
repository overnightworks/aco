# aco

`aco` gives coding agents and the people steering them one claim state per
repository: a compare-and-swap git ref, `refs/aco/state`, on the repository's
canonical remote. It is provider-neutral: Codex, Claude, Grok and people use the
same contract. Read this file to install `aco` and run one lane; each command's
exact behaviour is in its spec under `docs/specs/`.

## What aco is for, and is not

GitHub through `gh` is the one forge adapter. Why aco exists and what it is
not: [`docs/VISION.md`](docs/VISION.md).

## Install

```bash
uv tool install 'overnightworks-aco[serve] @ git+https://github.com/overnightworks/aco.git'
# or: pipx install 'overnightworks-aco[serve] @ git+https://github.com/overnightworks/aco.git'
uv tool upgrade overnightworks-aco
uv tool uninstall overnightworks-aco
```

The supported Python range is in `pyproject.toml`. aco needs git 2.45 or newer, the first
release with `git --no-lazy-fetch`.

## One lane

```mermaid
flowchart LR
    item["work item<br/>aco next"] -->|aco start| claim["claim in<br/>refs/aco/state<br/>+ worktree"]
    claim --> build["build, push,<br/>open pull request"]
    build -->|aco land| merge["merge, release claim,<br/>report freed items"]
    merge -->|aco next| item
```

Identity comes from the first of `ACO_AGENT`, `GROK_SESSION_ID`,
`CLAUDE_CODE_SESSION_ID` that is set; `start` refuses when none is set or that
one is unusable (START-03).
A repository adopts aco by landing one commit that adds an
empty `.aco/board.toml` and nothing else, then runs `aco bootstrap` once to
create the state ref (`docs/specs/bootstrap.spec.md`, `docs/specs/storage-pin.spec.md`).
After that: `aco next` names the one next action (pull, cut, check or close
an item), `aco start <n>` creates its worktree and branch and claims its
scope, `aco brief <n>` prints what a builder starts from, and
`aco land <pull request> --head <sha>`, from a clean default-branch checkout,
merges a green pull request pinned to the head the reviewers saw, once the lane's
record names its risk class and an approving review of that head, and releases the claim (`docs/specs/start.spec.md`,
`docs/specs/brief.spec.md`, `docs/specs/land.spec.md`).
`aco recording add FILE` stores a WebM or MP4 recording of a real surface on this machine
under its digest and prints it (`docs/specs/recording.spec.md`).

A head with nothing to do runs `aco wait` in the background; it ends when `aco next`
names something to do, a recurring audit is due, a card is ruled or a message is waiting for the
session (`docs/specs/wait.spec.md`). `aco peer send ADDRESS` leaves a short message for another head on
this machine, `aco peer read` prints and removes the ones sent to this session, and `aco wait --peer`
waits on that mailbox alone, from the root too (`docs/specs/peer.spec.md`).

## Other modes

- **Issueless lanes.** `aco start --branch fix/<slug> --scope PATH` (or
  `docs/<slug>`) builds the worktree and branch and claims without an issue; the
  pull request carries `No-Item: docs|fix|deps` (a dependabot pull request
  without the line counts as `deps`) and `aco release --merged <pull request>`
  ends the claim once the forge shows the merge (`docs/specs/start.spec.md`,
  `docs/specs/landing-grammar.spec.md`).
- **Foreign pull requests.** `aco start --pr <pull request> --no-item <kind>`
  turns a bot's pull request into such a lane (`docs/specs/adopt.spec.md`);
  `aco start <item> --pr <pull request>` claims an item on the head branch of a
  pull request whose body already declares `Work-Item: #<item>`
  (`docs/specs/start.spec.md`).
- **No forge.** Pinning `storage = "state-ref"` keeps items as files; use
  `aco item new/show/edit/close` and land with a `Work-Item:` trailer on the
  trunk commit; `aco release --merged <sha>` checks the local trunk, not a forge
  (`docs/specs/storage-pin.spec.md`, `docs/specs/item.spec.md`, `docs/specs/release.spec.md`).

## Configuration

A tracked `.aco/board.toml` on the trunk may set these top-level keys; any
other key is refused by name (`docs/specs/storage-pin.spec.md`).

| Key | Meaning (default) |
|---|---|
| `storage` | `"github"` (default) or `"state-ref"` |
| `canonical_remote` | git remote holding the state ref and naming the trunk (`origin`) |
| `idea_label` | label marking an idea, never proposed by `next` (`idea`) |
| `merge_method` | `"merge"` or `"squash"` for `aco land`; absent, a squash where the forge allows one, else a merge commit; where a merge queue applies, the queue's own method (`docs/specs/land.spec.md`) |
| `lane_shared` | the paths a lane's changes never count as outside its claim or as meeting another; a trailing `/` covers a directory |
| `dependency_paths` | paths a `No-Item: deps` pull request may change; a trailing `/` covers a directory |
| `production_paths` | paths whose changes count toward a lane record's production size; a trailing `/` covers a directory; paths also listed in `dependency_paths` do not count |
| `surface_paths` | paths whose touched files `aco brief --json` lists as `touched_surfaces`; a trailing `/` covers a directory |
| `test_paths` | test files, which are no surface although a `surface_paths` entry covers them; a trailing `/` covers a directory, a name pattern such as `*.test.ts` every file whose name ends so |
| `audit` | recurring audits as `[[audit]]` tables (`name`, `label`, `landings`, `days`, `run`); `aco next` prints one as due once its landings or days passed since the commit named by the newest `audited through <sha>` line of an issue with the label (`docs/specs/next.spec.md`); none by default |

Code built ahead of its caller is listed in a tracked
`.aco/ahead-of-caller.toml` as `[[code]]` entries (`path`, `item`, `reason`);
`aco next` prints a line for each entry whose item is closed, missing, a pull
request or unreadable (`docs/specs/ahead-of-caller.spec.md`), and `aco start`
prints each entry the claimed scope meets (`docs/specs/start.spec.md`).

## Board

`aco board --json` projects the open work board read-only for agents and
scripts. `aco serve [--port N]` (default: `board_port` beside `root` in the
config file, else a free port) serves the open
expectation lines of every checkout directly under the `root` in `~/.config/aco/config.toml`
(`root = "<absolute path>"`; `$XDG_CONFIG_HOME` when absolute) that tracks
`.aco/board.toml`, one per forge repository and rescanned on every read, as decision cards on 127.0.0.1
(an item's open option lines are one card, decided by a letter per line, Accept all,
Other… or Unclear, stored all or none), and lists the decided ones; the
access token travels only in the printed URL's `#` fragment and survives
restarts in a user-only file (deleting it rotates the token)
(`docs/specs/serve.spec.md`). After the URL, every line on standard output is one JSON
log record, one per answered request plus the start and stop lines. The browser app
lives in `frontend/`; its build output is committed under `src/aco/board/static/`.
With `board_port` set, `aco board --url [<item> [--line K]]` prints the board's address, an
item's step link or a card's link, which opens the board at that card or step; the
`ask` and `step` tools of `aco mcp` return the same link. The link names the repository of the checkout the command runs in (or `--repo`), so run it in the item's repository.

## MCP

`aco mcp` is a stdio MCP server an agent host starts for one session; its tool
`read_inbox` returns the option lines and the steps (items whose block's `wait`
names the operator, with that wait's step) that wait on the operator, in full for the
session's own repository (the checkout its working directory is in; all of them in full
from anywhere else) and as a count for each other of the repositories
`aco serve` finds, rescanned on every call, with an optional `repository`
argument listing another one in full, and its tool
`ask` puts one decision card on an open item there, writing it once even when
asked again, and its tool `record_answer` records the answer the operator gave
in the chat on a card's option line, and its tool `answer_step` records the
operator's chat answer to a step through the board's writer, and its tool
`step` marks a step only the operator can take: it sets the item's
`wait.operator` to the step, leaves its `next` as it is, and sets the label
`needs-operator` as its GitHub view, or opens such an item, and its tool
`record_said_twice` records that he had to explain something again: it opens one
closed item labelled `said-twice` whose block holds the cause, the record concerned and
his words, answering the item that stands when the same call repeats
(`docs/specs/mcp.spec.md`).
A session started with `ACO_ROLE` in its environment has `ask`, `step` and `record_said_twice` store that role
as `asked_by` (`recorded_by` for the record), and `read_inbox` lists it (`docs/specs/mcp.spec.md`).
The read-only tool `read_startable` returns, for each of those repositories,
every startable item in rank order with its caller's kind, every container `aco next` would cut and
the due recurring audits, or why its board could not be read.
The read-only tool `read_attempts` returns, for each of those repositories, every open
attempt a member wrote and the 30 newest closed ones with what was tried, how and when it
ended, why, its evidence and what would reopen it, or why its board could not be read; it
writes nothing.
The read-only tool `read_rulings` takes a question and quotes up to eight of the
lines the operator ruled that come nearest to its words, across the same
repositories and closed items too, each with its source; a session calls it before
`ask`.
A reinstall of aco reaches a running session at its next call; only a change to the relay
or to a tool's schema needs `/mcp` → Reconnect.
For one session, `claude --strict-mcp-config
--mcp-config '{"mcpServers":{"aco":{"command":"aco","args":["mcp"]}}}'` or
`codex exec -c 'mcp_servers.aco.command="aco"' -c 'mcp_servers.aco.args=["mcp"]'`
registers it.

## Machine output

Most commands accept `--json` and print one object on stdout, refusals
included. Read the exit code first, then `ok` and `reason`; branch on `reason`,
never on prose (`docs/specs/output.spec.md`).

## Commands and their specs

`aco --help` lists the commands and `aco <command> --help` their flags. Each
command's behaviour, printed literals, exit codes and `--json` shapes are in
`docs/specs/<command>.spec.md`. The
rules several commands share (output envelope, body block, claim record,
landing grammar, storage pin, state ref transport) are in
[`docs/specs/`](docs/specs/) too.

## Documentation

[`docs/VISION.md`](docs/VISION.md) says why aco exists and what it is not,
`docs/specs/` holds the behaviour contracts, and
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) how aco works.
