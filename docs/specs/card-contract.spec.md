# The card contract

`aco.card_contract` is aco's one public library surface besides `__version__`: what a second reader needs to check a card asked at the centre, to name it and to read the `ask` arguments from JSON and write its answer. The card is the open option line `docs/specs/body-block.spec.md` owns (BODY-84..BODY-99), whose keys, rules, defects and hash stay that spec's; stdio `ask` is `docs/specs/mcp.spec.md`'s, which lists its schema from the one below, all but `attachments` (MCP-131, MCP-171). The contract reads no clock, file, network or environment and never writes.

## Behavior table

| state \ trigger | `card_schema` or `ask_arguments_schema` | `card_defects` | `card_hash` | `AskArguments` read or `AskAnswer` written as JSON | import |
|---|---|---|---|---|---|
| a valid card | CARD-02, CARD-26 | CARD-03 | CARD-07 | CARD-12, CARD-13 | — |
| a card value the grammar refuses | — | CARD-03, CARD-04 | CARD-08 | CARD-12 | — |
| a card string with a NUL character | — | CARD-23 | CARD-08 | CARD-12 | — |
| a card that is no object, or with an unknown or state key | — | CARD-05, CARD-06 | CARD-08 | CARD-12 | — |
| arguments that fit or do not | CARD-18, CARD-19, CARD-20 | — | — | CARD-09, CARD-10, CARD-11, CARD-12, CARD-13, CARD-21, CARD-22, CARD-23, CARD-25 | — |
| an answer | — | — | — | CARD-14 | — |
| the module is imported | — | — | — | — | CARD-01, CARD-16, CARD-17, CARD-24 |

## The card

Decided by the head.

- CARD-01: `aco.card_contract` is aco's public contract of a card asked at the centre: `card_schema()`, `ask_arguments_schema()`, `card_defects`, `card_hash`, `AskArguments`, `AskAnswer` and `CardContractError`.
- CARD-24: `aco.card_contract` also offers `card_nul_defects`, `repository_defects`, `item_defects`, `MINIMUM_ITEM`, `MAXIMUM_ITEM`, `OWNER_MAXIMUM_LENGTH` and `NAME_MAXIMUM_LENGTH`.
- CARD-02: `card_schema()` holds `text`, the option-line card keys and 2 to 4 `options`, each required as an open option line requires it, with `additionalProperties` false at both levels.
- CARD-26: `card_schema()` states `attachments` as an optional array of at least one string; the form of an entry and a repeat are `card_defects`' to refuse (BODY-185, BODY-186).
- CARD-03: A card of only card keys has the defects of the same open option line in an item body, in that order, named under `card` instead of `expectation[<i>]` (see E-CARD-03).
- CARD-04: `card.option[<n>]` names the n-th entry of `options`, as stdio `ask` names it.
- CARD-05: A card that is no JSON object has the one defect `card must be an object`.
- CARD-06: A card key outside the card keys, `ruling`, `asked_on` and `card_hash` included, is `unknown key card.<key>`, sorted, before the grammar's defects (see E-CARD-02).
- CARD-07: A card's `card_hash` is BODY-89's hash of the line it would be; `asked_on` and `asked_by` never enter it (see E-CARD-01).
- CARD-08: `card_hash` of a card with a defect raises `CardContractError` carrying every defect; no hash is returned.

## The ask arguments and answer

Decided by the head.

- CARD-09: `ask` arguments are exactly `repository`, `item`, `asked_by`, `asked_on` and `card`; another key is `unknown key <key>`, sorted, and a missing one `<key> is required`.
- CARD-10: A wrong value prints `repository must be a string`, `item must be a positive integer` (a boolean, 0 or a negative number too) or `asked_on must be a date written YYYY-MM-DD` (see E-CARD-02).

- CARD-22: An `item` above 2147483647 (GitHub's GraphQL `Int`) prints `item must be at most 2147483647`.
- CARD-25: A `repository` that is no `owner/name` of at most 39 and 100 characters prints `repository must be owner/name within GitHub's limits (owner 39, name 100 characters)`.
- CARD-23: A NUL character in `repository` or a card string prints `<key> must not contain a NUL character`, `<key>` named as in the card's defects; `asked_by` and fixed-word fields keep their own sentence.
- CARD-11: An `asked_by` that is no role as BODY-141 rules prints `asked_by must be one unpadded non-empty line of at most 512 characters` (see E-CARD-02).
- CARD-18: `ask_arguments_schema()` is an object schema with exactly the required properties `repository`, `item`, `asked_by`, `asked_on` and `card`, and no additional property.
- CARD-19: The `card` property of `ask_arguments_schema()` is `card_schema()`.
- CARD-20: The schema states what it can of CARD-10/11: `repository` a string, `item` an integer from 1 to 2147483647, `asked_by` an unpadded line of 1 to 512 characters, `asked_on` an anchored `YYYY-MM-DD`.
- CARD-21: `AskArguments.from_json` judges what the schema cannot state: a date that exists, what characters a line holds, an item written `1.0`, and a line break after a date or an `asked_by`.
- CARD-12: A refused read raises `CardContractError` naming every defect: unknown keys, then `repository`, `item`, `asked_by`, `asked_on` and `card` in that order; nothing is returned.
- CARD-13: Arguments that read carry a deep copy of `card` as sent, every key kept, read-only at its top level.
- CARD-14: The answer is `card_hash` and `written`, true when the card was new; written as JSON it is exactly those two keys.
- CARD-15 (retired).

## The import

Decided by the head.

- CARD-16: Importing `aco.card_contract` adds only standard-library modules, aco's card grammar and the pure modules it imports: never a forge, store, process, command or third-party module.
- CARD-17: aco's `[project]` table declares no runtime dependency, so a wheel installed without the `serve` extra imports `aco.card_contract` with only `overnightworks-aco` installed.

## Never

- The contract never reads a clock, a file, the network or the environment, and never writes.
- It never stamps `asked_on` or `asked_by`; the caller sends both.
- A refused read never returns a partial record.

## Examples

### E-CARD-01 — a card and its hash

Setup: E-BODY-10's open card as `ask` takes it: `text`, its line keys and `options`, no state key

```text
card_defects(card) -> ()
card_hash(card) -> sha256:f7f1db4c507733e34c58d64de61fd482ad3d308db7ce3bf14bc503179c26519d
```

The same line carries that hash in an item body with any `asked_on` and `asked_by`.

### E-CARD-02 — arguments that do not fit

Setup: E-BODY-10's card with `ruling = "A"` added, sent as `{"repository": "owner", "item": true, "asked_by": " head", "asked_on": "2026-12-01", "card": <card>}`

```text
AskArguments.from_json(...)
CardContractError: repository must be owner/name within GitHub's limits (owner 39, name 100 characters); item must be a positive integer; asked_by must be one unpadded non-empty line of at most 512 characters; unknown key card.ruling
```

### E-CARD-03 — a card the grammar refuses

Setup: E-BODY-10's card with `text` sent as a list and option A's `name` cut to `Offen`

```text
card_defects(card) -> ("card.text must be a non-empty string", "card.option[0].name must be 2 to 5 words")
```

The same line asked into an item body prints both with `expectation[0]` in place of `card`.
