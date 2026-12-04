# `aco recording`

This is the recording of a real surface that a card may show (the operator's presentation), not the record of GitHub calls (`docs/specs/github-calls.spec.md`). `aco recording add FILE [--json]` copies a WebM or MP4 file into a store of this machine under the SHA-256 digest of its bytes and prints that digest. `<state>` is aco's state directory, `$XDG_STATE_HOME/aco` when that is absolute, else `~/.local/state/aco`; the store is `<state>/recordings/` and is the same under both storages, because it belongs to the machine and not to a board. `docs/specs/output.spec.md` owns the `--json` envelope; this file owns the `reason` vocabulary of the command. A card names a stored recording by its digest in its `recording` key (`docs/specs/body-block.spec.md`), the MCP `ask` checks that the store holds that file (`docs/specs/mcp.spec.md`), and the board plays it and takes no answer without it (`docs/specs/serve.spec.md`); this file owns that read.

## Behavior table

Decided by the head.

| state \ trigger | `aco recording add FILE` | `--json` |
|---|---|---|
| a WebM or MP4 file not yet stored | RECORDING-01, RECORDING-02 | RECORDING-04 |
| the same bytes stored again | RECORDING-05 | RECORDING-04 |
| a stored file whose bytes no longer match its name | RECORDING-06 | RECORDING-04 |
| a path that does not exist, a directory, an unreadable file | RECORDING-03 | RECORDING-07 |
| an empty file, another type, a file over the cap | RECORDING-03 | RECORDING-07 |
| a store that cannot be written | RECORDING-03 | RECORDING-07 |
| a stored file a card names, read by `ask` or the board | RECORDING-08 | — |
| that file missing, unreadable or with bytes that no longer match its name, or text that is no digest | RECORDING-09 | — |

- RECORDING-01: A file opening with a WebM (EBML) header or an MP4 `ftyp` box is stored as `<state>/recordings/<64 hex>`, its digest; it prints `sha256:<64 hex>`, exit `0` (see E-RECORDING-01).
- RECORDING-02: The stored file is named by the digest computed over the bytes read, never by the file's own name or any text given; its directory is `0700` and the file `0600`, written whole before it appears.
- RECORDING-03: A missing path, a directory, an unreadable, empty or other-type file, a file over 64 MiB or an unwritable store refuses with one sentence, exit `2`, writing nothing (see E-RECORDING-02).
- RECORDING-04: `--json` on a stored file prints the envelope with `reason: "added"` and `"digest": "sha256:<64 hex>"` (see E-RECORDING-01).
- RECORDING-05: The same bytes added again store nothing new and print the same digest; the file under that name is left as it is.
- RECORDING-06: A stored file whose bytes no longer match its name is replaced by the added bytes whole, so the store holds the right bytes under that name again (see E-RECORDING-03).
- RECORDING-07: `--json` on a refusal prints `reason` `missing`, `not_a_file`, `unreadable`, `empty`, `unsupported_type`, `too_large` or `store_unwritable`, then `message`, exit `2` (see E-RECORDING-02).
- RECORDING-08: The read of a stored recording by its digest returns its bytes when `<state>/recordings/<64 hex>` exists and those bytes hash to that digest again; `ask` and the board both use it.
- RECORDING-09: A file that is missing, unreadable or whose bytes no longer hash to its name, and any text that is no digest, is absent; the read changes nothing (see E-RECORDING-04).

## Never

- The store never holds a file whose bytes were not checked as a WebM or MP4 before they were written; the check is input validation for the board's player and keeps nothing else out.
- A refused file never leaves a stored file or a part of one behind.
- `aco recording add` never reads a card or the board and never changes either; the read for `ask` and the board never writes the store.
- The cap is one short recording for one card: a larger file is refused, never cut.

## Examples

### E-RECORDING-01 -- a recording is stored and named by its digest

Setup: `demo.webm` is a WebM file, `<state>` has no store yet

```console
$ aco recording add demo.webm
sha256:<64 hex>
exit 0
$ aco recording add demo.webm --json
{"ok": true, "reason": "added", "digest": "sha256:<64 hex>"}
exit 0
```

`<state>/recordings/<64 hex>` holds the bytes of `demo.webm`, once.

### E-RECORDING-02 -- a file the store does not take

Setup: `empty.webm` has no bytes, `notes.txt` is a text file

```console
$ aco recording add empty.webm
2> ERROR: empty.webm is empty
exit 2
$ aco recording add notes.txt --json
2> ERROR: notes.txt is neither a WebM nor an MP4 file
{"ok": false, "reason": "unsupported_type", "message": "notes.txt is neither a WebM nor an MP4 file"}
exit 2
```

Nothing is written to the store after either refusal.

### E-RECORDING-03 -- a damaged stored file is restored

Setup: `demo.webm` was added, then the stored file's bytes were changed

```console
$ aco recording add demo.webm
sha256:<64 hex>
exit 0
```

The stored file holds the bytes of `demo.webm` again.

### E-RECORDING-04 -- a damaged stored file is absent

Setup: `demo.webm` was added, then the stored file's bytes were changed; a card names its digest, and the MCP `ask` puts it on an item

```text
< {"jsonrpc":"2.0","id":27,"result":{"content":[{"type":"text","text":"recording sha256:<64 hex> is not in the recording store; add the file with aco recording add"}],"isError":true}}
```

`aco recording add demo.webm` restores the stored file (RECORDING-06); the same `ask` then writes the card.
