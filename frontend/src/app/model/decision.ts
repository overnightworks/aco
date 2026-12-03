/**
 * The decision wire contract, free of any state or transport: building the
 * request a card as shown sends (`docs/specs/serve.spec.md` ABRD-09/21), and
 * reading its `DecisionResult` into what the stage shows next. Holding no
 * state of its own, this is `DecisionStore`'s (`../state/decision.svelte.ts`)
 * only source for "what just happened".
 */

import type {
	BoardItem,
	CardOtherRequest,
	CardPicksRequest,
	CardUnclearRequest,
	DecisionRequest,
	DecisionResult,
	ExpectationLine,
	OptionLine,
	StepRead,
	StepRequest,
	StepResult
} from '../../types';
import type { Pick } from './card';

export const UNDO_SECONDS = 8;
/** The operator's window to change their mind before a decision writes; the
 * SPA is this value's one owner. */

export const NOTE_MAX_LENGTH = 280;
/** Mirrors `NOTE_MAX_LENGTH` in `src/aco/board/ports.py` (ABRD-05); the
 * server stays the authority, this only keeps the field from inviting a
 * refusal. */

export const ALREADY_RULED_MESSAGE =
	'Schon entschieden: diese Zeile wurde inzwischen woanders entschieden.';
/** `aco rule`'s own already-ruled sentence (RULE-04) is written for a command
 * line; this is the SPA's own operator-facing copy for the identical case. */

export const UNKNOWN_FAILURE_MESSAGE = 'unbekannter Fehler';
/** The sentence a refusal shows when the server sent none. */

export const LINE_CHANGED_MESSAGE = 'Diese Zeile hat sich geändert, bitte neu laden';
/** The exact refusal `board.py`'s `LINE_CHANGED` sends for ABRD-02: a public
 * contract sentence (`docs/specs/serve.spec.md`), not an adapter detail, so
 * recognising it here to tell "changed" from any other failure is reading
 * the contract, not duplicating an implementation value. */

export const RELOAD_LABEL = 'Neu laden';
/** The one button that answers a refusal needing a fresh card. */

export const BOARD_UNREACHABLE_MESSAGE = 'Das Board ist nicht erreichbar.';

/** A point of a card and a ruled line are named alike: by item and line index. */
export function pointKey(repo: string, item: number, index: number): string {
	return `${repo}:${item}:${index}`;
}

export function lineKey(repo: string, item: number, line: ExpectationLine): string {
	return pointKey(repo, item, line.index);
}

/** One post's key: its card and the line indexes it posts, so two posts of one
 * card that name different lines are two entries. */
export function entryKey(card: string, indexes: readonly number[]): string {
	return `${card}:${[...indexes].sort((first, second) => first - second).join(',')}`;
}

/** Every option card, one-point included, posts as one card: one key per item. */
export function cardKey(repo: string, item: number): string {
	return `${repo}:${item}:card`;
}

/** The card as shown: each of its points with the fingerprint it was read with. */
function shownLines(points: readonly OptionLine[]): CardOtherRequest['lines'] {
	return points.map((point) => ({ line: point.index, fingerprint: point.fingerprint }));
}

/** The picks of a complete card; each entry carries its point as it was shown when picked. */
export function cardPicksRequest(
	repo: string,
	item: number,
	picks: readonly Pick[]
): CardPicksRequest {
	return {
		repo,
		item,
		lines: picks.map(({ shown, option }) => ({
			line: shown.index,
			fingerprint: shown.fingerprint,
			option: option.letter
		}))
	};
}

/** The operator's own answer to the card as shown. */
export function cardOtherRequest(
	repo: string,
	item: number,
	points: readonly OptionLine[],
	answer: string
): CardOtherRequest {
	return { repo, item, lines: shownLines(points), other: answer.trim() };
}

/** The card as shown, sent back to its head; a blank note is no note. */
export function cardUnclearRequest(
	repo: string,
	item: number,
	points: readonly OptionLine[],
	note: string
): CardUnclearRequest {
	return { repo, item, lines: shownLines(points), unclear: true, note: noteOrNull(note) };
}

/** A blank note, trimmed, is no note (mirrors `aco.board.api._note`). */
export function noteOrNull(raw: string): string | null {
	const trimmed = raw.trim();
	return trimmed === '' ? null : trimmed;
}

export type DecisionOutcome =
	| { kind: 'answered' }
	| { kind: 'ruled'; item: BoardItem; note?: string }
	| { kind: 'returned'; item: BoardItem }
	| { kind: 'already-ruled'; message: string }
	| { kind: 'changed'; message: string }
	| { kind: 'failed'; message: string };

export function readDecisionResult(result: DecisionResult): DecisionOutcome {
	switch (result.status) {
		case 'ruled':
			return { kind: 'ruled', item: result.item, note: result.note };
		case 'returned':
			return { kind: 'returned', item: result.item };
		case 'already_ruled':
			return { kind: 'already-ruled', message: ALREADY_RULED_MESSAGE };
		case 'failed':
			return result.message === LINE_CHANGED_MESSAGE
				? { kind: 'changed', message: result.message }
				: { kind: 'failed', message: result.message ?? UNKNOWN_FAILURE_MESSAGE };
	}
}

/** A step's answer is held under its own key, beside the card keys. */
export function stepKey(repo: string, item: number): string {
	return `${repo}:${item}:step`;
}

/** Whether a pending post belongs to `POST /api/step`. */
export function isStepRequest(request: DecisionRequest | StepRequest): request is StepRequest {
	return 'fingerprint' in request;
}

/** The answer to a step as listed; a blank text is no text, which `yes` never carries. */
export function stepRequest(
	repo: string,
	step: StepRead,
	result: StepRequest['result'],
	text: string
): StepRequest {
	const base = { repo, item: step.number, fingerprint: step.fingerprint, result };
	return result === 'yes' ? base : { ...base, text: text.trim() };
}

/** A refused step answer always asks for a re-read: the step is no longer as shown. */
export function readStepResult(result: StepResult): DecisionOutcome {
	return result.status === 'answered'
		? { kind: 'answered' }
		: { kind: 'changed', message: result.message ?? UNKNOWN_FAILURE_MESSAGE };
}
