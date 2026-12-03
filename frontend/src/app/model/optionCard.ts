/**
 * Pure projections over an option line (`docs/specs/serve.spec.md` ABRD-36/37):
 * the one vocabulary owner for every string on the option card, so
 * `OptionCard.svelte` and the list and Decided views carry no wording of
 * their own. The row labels are the ruled English words of the decision
 * card; the rest of the page keeps its German.
 */

import type { CardOption, DecisionKind, ExpectationLine, OptionLine, Undo } from '../../types';

export const ROW_LABEL = {
	problem: 'Problem',
	today: 'Today',
	options: 'Options',
	recommendation: 'Recommendation',
	decide: 'Decide',
	decided: 'Decided',
	note: 'Note',
	how: 'How',
	result: 'Result',
	notice: 'You notice',
	cost: 'Cost',
	undo: 'Undo',
	contract: 'Contract'
} as const;

/** The words of a card picture and its enlargement dialog. */
export const PICTURE_LABEL = {
	enlarge: 'Enlarge picture',
	dialog: 'Picture at full width',
	close: 'Close'
} as const;

export const KIND_LABEL: Record<DecisionKind, string> = {
	product: 'Product',
	technical: 'Technical',
	data_risk: 'Data & risk',
	money: 'Money',
	access: 'Access',
	wording: 'Wording',
	release: 'Release'
};

export const UNDO_LABEL: Record<Undo, string> = {
	reversible: 'reversible',
	final: 'final'
};

/** The meta tokens: kind, `withHead`, `saving`, the undo token, then `asked`
 * with the day (ABRD-106). */
export const META_LABEL = {
	withHead: 'with head',
	saving: 'saving',
	asked: 'Asked'
} as const;

/** `2026-10-25` as `25.10.2026`, the picture's date. */
export function displayDate(isoDate: string): string {
	const [year, month, day] = isoDate.split('-');
	return `${day}.${month}.${year}`;
}

/** `2026-10-25` as `25.10.`, the day a list row shows. */
export function displayDay(isoDate: string): string {
	return displayDate(isoDate).slice(0, 6);
}

/** The last meta token: `Asked 25.10.2026`. */
export function askedText(isoDate: string): string {
	return `${META_LABEL.asked} ${displayDate(isoDate)}`;
}

/** A yes/no line carries no `form` at all (ABRD-34). */
export function isOptionLine(line: ExpectationLine): line is OptionLine {
	return 'form' in line;
}

const JOIN_SEPARATOR = ' / ';

/** What the frame's meta line shows; a card without a kind or an undo token
 * leaves it out. */
export interface FrameMeta {
	where: string;
	kind?: string;
	/** The line was sent back to its head (ABRD-61). */
	withHead?: true;
	/** The card's answer is being saved (ABRD-100). */
	saving?: true;
	undo?: Undo;
	/** The ISO day the card was asked, when its line carries one (ABRD-106). */
	asked?: string;
}

export interface CardMeta extends FrameMeta {
	kind: string;
	undo: Undo;
}

/** Whether any option of the point cannot be taken back. */
export function hasFinalOption(point: OptionLine): boolean {
	return point.options.some((option) => option.undo === 'final');
}

/** A card is with its head while any of its points is (ABRD-61). */
export function hasHead(points: readonly OptionLine[]): boolean {
	return points.some((point) => point.returned_on !== null);
}

/** The newest `asked_on` of the points, `null` when none carries one (a ruled
 * line older than `asked_on`, BODY-103). */
export function newestAskedOn(points: readonly OptionLine[]): string | null {
	const days = points.flatMap((point) => (point.asked_on === null ? [] : [point.asked_on]));
	return [...days].sort((left, right) => left.localeCompare(right)).at(-1) ?? null;
}

/** The areas of a card's points, each once, in point order, joined by a slash
 * (the middle dot already separates a card's name from its count). */
export function joinedAreas(points: readonly OptionLine[]): string {
	return [...new Set(points.map((point) => point.area))].join(JOIN_SEPARATOR);
}

/** The meta line above a card: where its decisions live, what kinds they are,
 * whether any point is with its head, and whether any answer cannot be taken back. */
export function pointsMeta(repo: string, points: readonly OptionLine[]): CardMeta {
	const kinds = [...new Set(points.map((point) => KIND_LABEL[point.decision_kind]))];
	const asked = newestAskedOn(points);
	return {
		where: `${repo} › ${joinedAreas(points)}`,
		kind: kinds.join(JOIN_SEPARATOR),
		...(hasHead(points) && { withHead: true as const }),
		undo: points.some(hasFinalOption) ? 'final' : 'reversible',
		...(asked !== null && { asked })
	};
}

/** The meta line above one option line. */
export function cardMeta(repo: string, line: OptionLine): CardMeta {
	return pointsMeta(repo, [line]);
}

/** The option a ruled line chose; `undefined` while the line is open. */
export function chosenOption(line: OptionLine): CardOption | undefined {
	return line.options.find((option) => option.letter === line.ruling);
}

/** `A · name` -- an option named by its letter, as the RESULT picture's
 * fallback alt text reads it. */
export function verdictLabel(option: CardOption): string {
	return `${option.letter} · ${option.name}`;
}

/** The Decided row of a ruled line. */
export function decidedText(option: CardOption): string {
	return `${option.letter} — ${option.name}`;
}

/** A pick's accessible name; the pick itself shows only the letter. */
export function pickLabel(option: CardOption): string {
	return `${ROW_LABEL.decide} ${option.letter}: ${option.name}`;
}

/** The words of the confirm before a pick that cannot be taken back. */
export const CONFIRM_LABEL = {
	cancel: 'Cancel'
} as const;

/** Only a pick that cannot be taken back asks first. */
export function asksToConfirm(option: CardOption): boolean {
	return option.undo === 'final';
}

export function confirmTitle(option: CardOption): string {
	return `${confirmVerb(option)}?`;
}

export function confirmVerb(option: CardOption): string {
	return `${ROW_LABEL.decide} ${option.letter}`;
}

/** The one consequence line: the Undo sentence, standing alone. */
export function consequenceText(option: CardOption): string {
	return option.undo_how.charAt(0).toUpperCase() + option.undo_how.slice(1);
}

export type EscapeKind = 'other' | 'unclear';

/** The escape row's open panel: its kind, and the card's points as shown when
 * it opened -- the card `Send` posts. */
export interface EscapePanel {
	kind: EscapeKind;
	shown: readonly OptionLine[];
}

export const ESCAPE_LABEL = {
	send: 'Send',
	other: { button: 'Other…', field: 'Your answer', placeholder: 'What should apply instead?' },
	unclear: {
		button: 'Unclear',
		field: 'What is unclear? (optional)',
		placeholder: 'Optional: what is unclear?'
	}
} as const;

/** Unclear sends the card back with or without a note; Other needs its answer. */
export function sendsBlank(kind: EscapeKind): boolean {
	return kind === 'unclear';
}

/** The escapes a row offers: Other when it answers one point, Unclear unless
 * the points are with their head (ABRD-61). */
export function escapeKinds(points: readonly OptionLine[], other: boolean): EscapeKind[] {
	return [
		...(other ? (['other'] as const) : []),
		...(hasHead(points) ? [] : (['unclear'] as const))
	];
}

/** The strip text of an Other answer waiting out the undo window. */
export function pendingOtherText(topic: string): string {
	return `Other · ${topic}`;
}

/** The words only a card of points has: its rows, its count and Accept all. */
export const GROUP_LABEL = {
	points: 'Points',
	count: 'points',
	acceptAll: 'Accept all',
	acceptAllName: 'Accept all recommendations',
	acceptAllTitle: 'Accept all recommendations?'
} as const;

/** The start of a point's line in a confirm: `Point 2: `. */
export function pointPrefix(number: number): string {
	return `Point ${number}: `;
}

/** A point's pick is named by the point, its letter and the option. */
export function pointPickLabel(number: number, option: CardOption): string {
	return `Point ${number}: ${option.letter} – ${option.name}`;
}

/** The name of the group of picks of point `number`. */
export function pointGroupLabel(number: number): string {
	return `Point ${number}`;
}

export const SAME_AS_TODAY_MARK = '= TODAY';
export const CONTRACT_SUMMARY = 'Show';
export const UNDO_SEPARATOR = ' — ';

/** The letter of the one option that is open on a card, or none. */
export type OpenOption = CardOption['letter'] | null;

/** Activating an option or a point opens it and closes any other; activating
 * the open one closes it. */
export function nextOpen<Id extends string | number>(open: Id | null, id: Id): Id | null {
	return open === id ? null : id;
}

/** An option's RESULT alt text: its caption, else the picture's own
 * fallback `A · name: effect`. */
export function resultAltText(option: CardOption): string {
	return option.caption ?? `${verdictLabel(option)}: ${option.effect}`;
}

/** The Undo row's tail after the bold word. */
export function undoTail(option: CardOption): string {
	return `${UNDO_SEPARATOR}${option.undo_how}`;
}

/** Where the binding sentences stand: repository, item and line. */
export function sourceLine(repo: string, item: number, line: ExpectationLine): string {
	return `${repo} · Item ${item} · Line ${line.index}`;
}

/** The sentences that bind an option: its contract, then the line's text
 * unless it only repeats the contract. */
export function contractTexts(line: OptionLine, option: CardOption): string[] {
	return line.text === option.contract ? [option.contract] : [option.contract, line.text];
}

/** Whether the Decide row floats over content: its sticky container runs on
 * more than a pixel beyond the bottom of the pane that scrolls it. */
export function isStuck(containerBottom: number, viewBottom: number): boolean {
	return containerBottom > viewBottom + 1;
}

/** The words of a card's recording: its row labels and what shows while it is not playable. */
export const RECORDING_LABEL = {
	row: 'Recording',
	rollback: 'Rollback',
	player: 'Recording of this card',
	loading: 'Loading the recording…',
	unavailable:
		'The recording is missing or changed, so this card takes no answer until it is stored again.'
} as const;
