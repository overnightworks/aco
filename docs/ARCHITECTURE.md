# Architecture

For an agent or maintainer who needs aco's mental model before changing it.
Behaviour, printed literals and exit codes are in `docs/specs/`; this page holds
only what no spec owns.

## Context and Scope

aco coordinates agents working in one repository. Claims live in git, work
items live on the forge or, under `storage = "state-ref"`, in git too, and the
commands join the two. It runs no lease or coordination server. An agent
host can start `aco mcp` for one session (`docs/specs/mcp.spec.md`).

```mermaid
flowchart LR
    Operator(["operator"]) --> Head["head agent<br/>(session)"]
    Head --> Helper["helper agents<br/>(lane workflow, skills)"]
    Head --> ACO["aco"]
    Helper --> ACO
    Operator -.->|"decides on the board or in chat"| ACO
    ACO -->|"fetch, CAS push"| Remote[("canonical remote<br/>refs/aco/state")]
    ACO -->|"gh"| Forge[("forge: GitHub<br/>issues, pull requests")]
    ACO -->|"quality merge, where only the gate's checks are red"| Door["quality<br/>(its merge door)"]
```

Git and the forge own commits, branches, pull requests and issue text; the
README holds installation and the lane in user terms.

## Building Block View

```mermaid
flowchart LR
    CLI["aco commands<br/>cmd_*.py, cli.py"] --> Session["session, store"]
    Session --> Protocol["protocol.apply<br/>(pure transitions)"]
    Session --> Store["state ref<br/>refs/aco/state"]
    CLI --> Body["item body block<br/>body.py"]
    CLI --> Port["forge port<br/>forge.py"]
    Port --> GitHub["GitHub adapter<br/>github.py"]
    GitHub -->|"plain reads: ETag, 304"| Responses[("response store<br/>cache directory")]
    Port --> StateBoard["state-ref item store<br/>state_board.py"]
    Mcp -->|"ask and read_rulings: the nearest rulings, first hundred hits"| Search["ruling search port<br/>forge.py, github_search.py"]
    Board["board (aco serve)<br/>board/, frontend/"]
    Mcp["aco mcp --direct, one process per message<br/>cmd_mcp.py, mcp_server.py, mcp_tools.py, installed_code.py"]
    Relay["aco mcp (relay)<br/>cmd_mcp.py, mcp_relay.py"] -->|"each message to a fresh process"| Mcp
    Mcp --> Repos
    Mcp --> Inbox
    Mcp -->|"read_startable: the board's startable work in each checkout"| Startable["startable projection<br/>inbox.py"]
    Mcp -->|"read_attempts: what was tried, per board"| Attempts["attempts projection<br/>attempts.py"]
    Attempts --> Inbox
    Plans["aco fleet-plans<br/>cmd_fleet_plans.py"]
    Plans --> Repos
    Plans --> Inbox
    Recording["aco recording add<br/>cmd_recording.py, recordings.py"] --> Recordings[("recording store<br/>state directory")]
    Mcp -->|"ask: checks the recording a card names"| Recordings
    Board -->|"serves the recording a card names, by digest"| Recordings
    Peer["aco peer, aco wait<br/>cmd_peer.py, cmd_wait.py, peer_session.py, peer_mailbox.py"] --> Mailboxes[("peer mailboxes<br/>state directory")]
    Stats["aco stats<br/>cmd_stats.py, lane_measure.py"] --> Store
    Mcp -->|"ask, record_answer, step, answer_step: one write per call; record_said_twice: one record per call"| Dec
    Board --> Repos["repositories<br/>(the checkouts under one root)"]
    Board -->|"same library code, in process"| Session
    Board --> Protocol
    Board --> Port
    Board --> Inbox["inbox<br/>(members' items only)"]
    Inbox --> Dec
    Dec --> Lock["file_lock<br/>(per-file flock)"]
    Session --> Lock
    Board --> Dec["decide, rulings,<br/>expectations,<br/>expectation_grammar"]
```

- The **state ref** is one git ref on the configured canonical remote
  (`canonical_remote` in `.aco/board.toml`; `docs/specs/storage-pin.spec.md` owns
  its default). Its tree is the current state: `claims/`,
  `ids/`, `schema.toml` (the format version), `runs/<claim-id>.json`
  (lane runs, keyed by claim id so a release removes them) and, for a
  repository without a forge, items.
- A transition is a pure function from the observed state and a typed intent
  to a new state (`protocol.apply`). The store commits it on the observed tip.
  A rejected push is not a failure by itself. The wire contract, the retry and
  failure semantics and the one forced write are in
  `docs/specs/ref-store-cas.spec.md`.
- The GitHub issue types `Container`, `Task`, `Bug` and `Feature` map to the
  four kinds; an unrecognized type maps to no kind, never guessed from a
  label. An item's contract is one fenced TOML block, specified in
  `docs/specs/body-block.spec.md`.
- The **forge port** (`forge.py`) is the seam most commands use to reach a
  forge; its errors are typed, so no caller matches error text, and an adapter
  that cannot do an operation raises `ForgeUnsupportedError`. GitHub is the only forge adapter; the state-ref item
  store implements the same port. The seam is not exclusive: `cmd_land` depends
  on `GitHubForge` for the whole landing, `cmd_item`, `cmd_item_edit` and
  `cmd_item_common` on `StateRefBoard` and `claim_release` on both, so another
  forge needs its own contract for them before it can attach (the module
  docstring of `forge.py`).
- The **ruling search** (`forge.RulingSearch`) is a port of its own, because it
  spans owners where the reader is bound to one repository. Both `ask` and
  `read_rulings` of `aco mcp` read the first hundred hits of one grouped query
  and rank the ruled lines in them with the pure `earlier_rulings.py`.
- The **board probe** (`forge.BoardProbe`) is a third port of its own: whether an
  issue, or a repository's newest one, changed since an opaque token. Its GitHub
  adapter (`github_probe.py`) reads the status line itself, because `gh` exits
  non-zero on the 304 that means unchanged. `aco wait` without an item asks it.
- The **response store** (`github_responses.py`) sits under every plain `gh api` read of the GitHub
  adapter and keeps no result of its own: it only lets a 304 answer with the body kept before.

## Runtime View

The core flow of one lane; behaviour is in `docs/specs/start.spec.md`,
`docs/specs/claim.spec.md`, `docs/specs/land.spec.md` and `docs/specs/release.spec.md`.

```mermaid
sequenceDiagram
    participant H as head or helper
    participant A as aco
    participant R as state ref (remote)
    participant F as forge
    H->>A: aco start n
    A->>F: read item and its contract
    A->>R: claim transition, push on the observed tip
    A-->>H: worktree and branch
    H->>F: push branch, open pull request
    H->>A: aco land pr --head sha
    A->>F: check pinned head, merge (or enqueue and wait where the merge queue is required)
    Note over A,F: where only the quality gate checks are red, quality merge merges and aco reads the pull request after it
    A->>R: release transition
    A-->>H: freed items
```

## Deployment View

aco is a CLI installed per machine (the README owns installation); every
machine reaches the same state ref on the canonical remote, which is the
only shared state besides the forge.
The recording store `aco recording add` fills and the peer mailboxes `aco peer` fills live in the machine's state directory; the response store lives in its cache directory. The board is a local process the
operator starts with `aco serve`, by hand or by a unit; it keeps no
coordination state of its own, only its access token file, the call record and the machine's response store; the
root it scans comes from aco's config file (`docs/specs/serve.spec.md`). `aco mcp` is the same
kind of process: an agent host starts it over stdio for one session and it ends
when the host closes stdin; it keeps no state but the call record and the machine's response store and scans the same root
(`docs/specs/mcp.spec.md`). The process the host starts holds no tool code: each message runs
in a fresh `aco mcp --direct` from the installed package, so a reinstall reaches running
sessions without a reconnect, which an interactive host would never repeat after the
server exited. Nothing else is deployed.

## Crosscutting Concepts

### Trust

The trust model is cooperating clients: the state ref and `aco rule --via` are
aids for cooperative agents (`docs/specs/rule.spec.md` declares `--via` a tripwire;
`docs/specs/landing-grammar.spec.md` does the same for the landing check of a `deps` pull request's changed
paths, LAND-71; `docs/specs/lane-record.spec.md` for the landing checks of a lane record, LANREC-99 and LANREC-100, under aco#1064 line 1; `docs/specs/body-block.spec.md` for the outcome checks that refuse closing, landing or releasing a running attempt, or ending one as kept without his board answer on the item), and they cover a landing through quality's merge door, which `aco land` runs after them (`docs/specs/land.spec.md`, LANDCMD-79); whether the declarations the door honours match the operator's rulings is the independent review's to judge. The boundary against a lying agent is agents under their own OS user (platform#885), not built. The `record_answer` tool of `aco mcp` takes the
agent's word that the operator spoke and checks nothing of it. Against anyone
else the forge's permissions enforce who may write, and its edit history
records afterward what was written; neither stops an agent acting under the
operator's own identity. Claimants need push rights to the canonical remote.
The check that no text written to GitHub or to the state-ref item store holds the
board's address with its token is a tripwire whose cases are OUT-22 in
`docs/specs/output.spec.md`.
The board adds its own boundary (`docs/specs/serve.spec.md`): a card reaches it only
from an item a member of the repository wrote (GitHub's `OWNER`, `MEMBER` or
`COLLABORATOR` author association; an unknown association counts as a
stranger's; a state-ref item counts as a member's, since only a writer of the
state ref can create one), because in a public repository a stranger can open an
issue carrying a card. `inbox.py` owns that per-repository read; `aco rulings`
and `aco next` stay unfiltered, and so is `read_startable` of `aco mcp`, which
projects the board `aco board --json` builds in each repository's checkout.
`aco next`'s order reads no `[caller]`, and a level label only as the forge or
the state ref lets a writer set it, so a stranger's issue never ranks first by
its own text (NEXT-80, NEXT-81).
`read_attempts` reads only members' items, as `inbox.py` does, and passes the response
store. `aco mcp` and `aco fleet-plans` share the discovery and the concurrent read and keep no
state of their own; their GitHub reads pass the response store. The write tools of `aco mcp` and the
board's step answer each write one line or wait in the item's turn, and `record_said_twice` writes one new
item per call, the session's word that he explained again
(`docs/specs/mcp.spec.md`, `docs/specs/serve.spec.md`); `record_answer` refuses neither a
closed item nor a non-member's, because the card's hash binds the answer to what
the agent read. The ruling search of `ask` and `read_rulings` shows earlier
rulings and applies none, and `read_rulings` writes nothing and answers single
ruled lines, never a profile of the operator; a line from a private repository
can reach a head working in a public one, as the inbox already allows. Every process of the
operator's OS user can read, write and delete any peer mailbox; its modes keep other users out. The
address a message is sent from and read at is derived from the session, which is a tripwire for
cooperative agents (`docs/specs/peer.spec.md`); a message is data, never consent, a ruling, a
grant or a scope change, and no secret scanner looks at it.

The response store holds the text of private issues, as readable as the user's home directory is
(`0700`, files `0600`, no token). It is one store per machine while every agent runs under the
operator's one OS user, and one per user once agents run under their own (platform#885). A copy
outlives a deletion on the forge, or a lost access to it, for at most the prune age of 7 days, and a
backup of the cache directory holds it.

`aco stats` compares two groups of lanes by the records on the state ref's
release commits; it writes nothing and asks no forge
(`docs/specs/stats.spec.md`).

### The GitHub call record

Every `gh` call an aco process starts leaves one JSON line in `github-calls.jsonl` under the
state directory: the command, the repository, the quota the call spends (core, GraphQL or search),
how it ended, and its shape: the method and the URL with every value reduced to a placeholder.
`github_calls.py` owns it, and `github.py` records at the two places that start
`gh`. `github_failure.py` owns the quota of a call and derives from it the limit a refusal names.
The record is always on and needs no setting, because the sessions worth measuring run for hours:
one append is cheap against a `gh` process, and a past window can be read after the fact. Two
files of at most 32 MiB each bound it. A failed write costs the command one warning and nothing
else (`docs/specs/github-calls.spec.md`).

### The GitHub response store

GitHub's REST API answers a conditional GET with 304 when nothing changed, and a 304 costs no
primary rate limit, while one `gh` login's 5000 calls an hour are shared by every session on the
machine. `github_responses.py` keeps the answer of each plain `gh api <path>` read, with its ETag,
under the cache directory (`XDG_CACHE_HOME`), and `github.py`'s one `gh` chokepoint asks again with
`If-None-Match`; the kept answer stands in for a 304's missing body. Only a 200 is kept, and only a
call of exactly one path, perhaps `-i` and a `--jq` filter; every `gh api` call carries `-i`, so a
refusal keeps its head, whose `X-RateLimit-Reset` is the reset the rate-limit sentence names, and a
caller that did not ask for the head gets the body alone on success. Writes, GraphQL, search and
any call with a header of its own pass through unkept. The store never answers without asking, so
deleting it changes no result, and it has no setting. A 304 carries no `Link` header, so a listing
page that holds a full `per_page` and names no next page is read once more without a condition
(`github_paging.py`); the parser that counts its rows lives there for that reason. `github_head.py`
owns the parse of an answer's head, which paging, the store and the failure reading share. `whole_file.py`
is the one owner of a write readers see whole, shared with the recording store and the lineage
stamp (`docs/specs/github-responses.spec.md`).

Relation reads stay outside the store. The blockers and sub-issues of the items a listing counts
them for come from `github_relations.py` over GraphQL, one aliased read per repository per 100
items. They go through the same `gh` chokepoint, so the call record counts them as GraphQL, and a
GraphQL rate limit refuses the read with the usual rate-limit sentence (`docs/specs/board.spec.md`,
BOARD-77).

### The recording store

`aco recording add FILE` copies a WebM or MP4 file into `recordings/` under the state directory,
named by the SHA-256 digest of its bytes (`content_hash`), and prints the digest. `recordings.py`
owns the store: it checks the leading bytes and a size cap, writes to a temporary name and renames
into place, and replaces a stored file whose bytes no longer match its name. The store belongs to
the machine and is the same under both storages. A card names a stored recording in its
`recording` key, and two callers read it: the MCP `ask` hashes the file again and refuses a card
whose recording is missing or damaged, before it writes, and the board serves the verified bytes
through its token-guarded `GET /api/recording/<digest>`, the page playing them from a `blob:`
URL, and refuses an answer on a card whose file is missing or changed
(`docs/specs/recording.spec.md`, `docs/specs/serve.spec.md`).

### The peer mailbox

`aco peer send ADDRESS` writes one JSON record per message into `peer/<digest>/` under the state
directory, `<digest>` the SHA-256 of the lowercased address, and `aco peer read` prints the records
in id order and then removes them. `peer_mailbox.py` owns the store: the address shape, the id, the
record, the limits and the whole-file write (`whole_file.py`). `peer_session.py` owns the address
of a session, the one rule both commands and the wait share: a set `ACO_AGENT`, else the main
checkout's `owner/name` for a Claude or Grok session, else none. `aco wait` takes the mailbox as
a mail check beside the board, so `board_wait.py` knows nothing of where messages are kept; bare
`aco wait` also ends on a message and never refuses because of mail, and `aco wait --peer` waits
on the mailbox alone, with no forge and no board (`docs/specs/peer.spec.md`,
`docs/specs/wait.spec.md`). Nothing else reads the mailboxes, and no mailbox is shared between machines.

### The per-item turn

Most writes of an item's body run under one per-item lock
(`decide.item_lock`): an exclusive `flock` (`file_lock`) on one file per item
under aco's state directory, named by a digest of the forge repository id and
the item number. `decide.turn` is that lock plus the fresh read, then one write;
the item and claim commands, `aco mcp` tools and the board write under the lock
through `decide.write_item_body`, the one writer, except a whole-body `aco item edit`
under `state-ref`, which calls the board directly. `aco start --pr` and the land
queue write through the forge writer, unlocked. A writer that finds
the lock held prints one line to stderr and waits, so writers here never
overwrite each other's bodies. A whole-body `aco item edit` also compares
the hash it names (`--base`) with a fresh read under the lock, so a stale copy is
refused, never merged.

GitHub's REST API has no conditional body write, so a hand edit or another
machine between read and write is not prevented, and a write past aco
(`gh issue edit`, a browser tab) is not seen. Before each GitHub issue write the
adapter reads the item's body, newest edit revision and last transfer once and
writes nothing when the body changed since aco read it, or differs from its newest
revision with no transfer after it: GitHub rewrites references in bodies that
mention a transferred issue without recording a revision. After the write it reads
the newest two revisions and raises a typed answer when its write was overwritten,
kept over a change saved between those reads, or cannot be verified; an edit saved
after that read overwrites unseen. Under
`state-ref` the store's compare-and-swap refuses a write from a stale snapshot.

### The ruling signal

`decide.rule` and `decide.withdraw`, the one write of a ruled, returned or
withdrawn line, touch one signal file per item after the verified write, named
by the same digest as the item's lock (`decide.item_signal_path`). `aco wait`
watches that file's modification time instead of reading the item on every tick; the signal
carries no content, names no asker and never fails a write
(`docs/specs/wait.spec.md`).

An idle head's `aco wait` without an item watches its own board
(`board_wait.py`); no service stands behind it, because one head waits per
repository and a service would save no request. The signal files wake it within
seconds of a ruling, and a cheap check decides when to read the rest: the state
ref's tip and, under GitHub storage, one conditional request (`BoardProbe`) for
the newest updated issue and for each open blocker elsewhere. A hit on the newest
updated issue lists the open issues and pull requests first and reads the board only
when they differ from the last read's rows; a blocker elsewhere asks for a read only
when its own answer shows it closed. A board read also
ends it on a due recurring audit, judged by `board_read.recurring_audit_reading`; the
anchor is listed again only when the newest trunk landing or the day changed.

### Logging

`aco serve` is the one deployed process and the one logline host: it configures
the fleet's logger once, as `aco-board`, and only `aco.board` imports it. logline is
the `serve` extra, so aco's core declares no runtime dependency. After
the URL its stdout is one JSON record per answered request plus its start and
stop lines (`docs/specs/serve.spec.md`). `aco mcp` keeps stdout for JSON-RPC, and no
other command logs.

### Terminal output

One module, `terminal`, writes the program's standard output and standard error,
and it sits below every module that prints, so each of them may use it. It also owns the
`--json` stream choice (a note goes to stderr, so stdout stays one document) and
the flush before an attached child process writes to the same terminal. `aco mcp`'s
stdout is JSON-RPC, a transport apart from it. Three alternatives are not chosen,
because output streams while commands wait and before an attached child runs:
a result type each command returns for `cli` to print, generators yielding lines that
`cli` prints (it threads `yield from` through `decide`, `board_wait` and the call
and response warnings), and a writer port passed to every command.

### Proof strategy

`docs/specs/` owns each command's behaviour, with criterion IDs that tests
cite. CI is the gate; its `quality` job runs the fleet quality gate,
whose ratchets over `quality/baseline.toml` let size and complexity shrink
but not grow. The core runs no command: the `core-imports-no-adapter` contract
keeps it from importing an adapter, and a test that reaches an adapter carries
`integration`, or `imports_adapter` when its subject is core, counted in the
baseline.

## Constraints and reasons

- Claims live in the state ref, one tree under `claims/`. The
  ref is the one serialization point, and a claim needs no issue, so a lane
  without one can hold it.
- A claim's touched paths are derived from its branch at each read and never
  stored (`claim_overlap`). So the record keeps who works where, and the branch
  shows what is really edited without a write or a forge read.
- On GitHub, kind and the parent and blocker relations live on the forge's
  native fields (issue type, sub-issue, blocked-by), so each fact has one
  owner and no reader derives one from the body. Under the state-ref item
  store, the block's `[record]` table is that owner
  (`docs/specs/storage-pin.spec.md`).
- The state ref advances by a plain fast-forward push: a push already accepts
  fast-forwards and rejects the rest, which is the serialization needed.
- A claim's holder changes only through `aco handover`, which records the takeover on
  the item and in the transition's commit trailers.
- A released claim is absent from the tree and readable at the parent commit.
  The commit message names the transition, so the parent commit is the whole
  history.
- The storage pin is read from configuration, never from forge capabilities
  (`docs/specs/storage-pin.spec.md`).
- Wide-scope thresholds are protocol constants, not configuration, so two
  fleets in one repository cannot disagree on what "too wide" means.
- `.aco/board.toml` gains a setting only when that setting has a caller,
  because an option without one is upkeep with no user.
- The board (`aco serve`, `src/aco/board/`, `frontend/`) is the operator's
  decision surface: his questions, from every repository under one root
  (`repositories.py`, `docs/specs/serve.spec.md` ABRD-14). It stays in use until
  the Board app (overnightworks/board) takes its part over and its removal
  lands (overnightworks/board#27, A6), and it gains no capability except one a
  flow outside aco calls (aco#1236). Its Progress view keeps no state
  (`progress.py`, ABRD-131).
- The state-ref item store is kept, unused today, for a repository without a
  forge (`docs/specs/storage-pin.spec.md`). Every change to `session`, `store` and
  the item commands still carries both storage paths, deliberately.
- `aco.card_contract` is aco's one library surface besides `__version__`: the Board app
  (overnightworks/board) imports it to check and name a card, and it imports
  only the standard library, aco's card grammar and the pure modules it
  imports, so a library host loads no forge, store or command code (`docs/specs/card-contract.spec.md`).

## Not chosen

- Per-item claim comments: no conditional comment write, and a lane without
  an issue has none to hold. Reopens if the comment API gains one.
- The assignee as the lock: no compare-and-swap, and it names an account, not
  the session. Reopens if a forge swap names the session atomically.
- Projects v2 fields: no demonstrated compare-and-swap, and they tie the claim's
  git push to a forge API. Reopens on a verified forge compare-and-swap.
- `--force-with-lease` for the state ref: it opens a history-loss path. Reopens
  if a lease can reject non-fast-forward updates.
- A second history ref: the parent commit already holds the history. Reopens if
  a reader needs history the parent chain lacks.
- Runtime capability selection of the storage owner: a forge plan change would
  move a fact's owner silently. Reopens with a migration that runs alongside.
- Renaming `.aco/board.toml`: a migration to buy a better name. Reopens when a
  migration is needed anyway.
- Deleting the state-ref item store: a repository without a forge would need a
  rebuild. Reopens when the operator drops it.

- A stored index, embedding or summary of his rulings: it would be a second
  source of truth that drifts from the items, and the forge's search plus a
  deterministic rank answers a question. Reopens when a measured miss rate of
  that search costs the operator a repeated question.

## Risks and Technical Debt

- Two storage paths are carried by `session`, `store` and
  the item commands (see Constraints and reasons).
- The forge seam is not exclusive (see Building Block View): a second forge is
  more than one adapter.
- GitHub access goes through the `gh` CLI, whose output and permissions aco
  does not control; errors are typed at the adapter, not prevented.
- Trust is cooperative; see Trust above.
- Files and functions above the size thresholds are listed in
  `quality/baseline.toml` and shrink only in owned slices.
