import { fireEvent, render, screen, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { STATE_LABEL } from '../app/model/boardSummary';
import { DecisionStore } from '../app/state/decision.svelte';
import { cardKey, LINE_CHANGED_MESSAGE, UNDO_SECONDS, lineKey } from '../app/model/decision';
import { inertBoard, item, line, optionLine, repo, storedAnswer } from '../test-support/board';
import type { fetchRecording } from '../client';
import type { DecisionResult, OptionLine } from '../types';
import Stage from './Stage.svelte';

beforeEach(() => {
	vi.useFakeTimers();
});

afterEach(() => {
	vi.useRealTimers();
});

function storeAnswering(result: DecisionResult, reload: () => Promise<void> = async () => {}) {
	return new DecisionStore(
		'token',
		inertBoard(reload),
		vi.fn(async () => result)
	);
}

test('with nothing selected, the stage says no question is selected', () => {
	render(Stage, {
		repos: [],
		selectedKey: null,
		decisions: storeAnswering(storedAnswer(item()))
	});

	expect(screen.getByText('Keine Frage ausgewählt.')).toBeInTheDocument();
});

test('ABRD-44: a selected one-point card shows its card and offers the Decide picks, no outcome', () => {
	const card = optionLine({ index: 2, question: 'Keep the song open?' });
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];

	render(Stage, {
		repos,
		selectedKey: cardKey('repo', 42),
		decisions: storeAnswering(storedAnswer(item()))
	});

	expect(screen.getByRole('heading', { name: 'Keep the song open?' })).toBeInTheDocument();
	expect(screen.getByText('Problem')).toBeInTheDocument();
	expect(screen.queryByRole('group', { name: 'Entscheidung' })).not.toBeInTheDocument();
	expect(screen.queryByText('Notiz')).not.toBeInTheDocument();
	expect(screen.queryByRole('button', { name: 'Accept all recommendations' })).toBeNull();
	const picks = within(screen.getByRole('group', { name: 'Decide' })).getAllByRole('button');
	expect(picks.map((pick) => pick.textContent?.trim())).toEqual(['A', 'B']);
	const buttons = screen.getAllByRole('button');
	const disclosures = buttons.filter((button) => button.hasAttribute('aria-expanded'));
	expect(disclosures.length).toBeGreaterThan(0);
	for (const button of disclosures) {
		expect(button).toHaveAttribute('aria-expanded', 'false');
	}
	expect(buttons.length - disclosures.length - picks.length).toBe(1);
	expect(screen.getByRole('button', { name: 'Enlarge picture' })).toBeInTheDocument();
});

test('ABRD-44: a ruled option line offers no Decide group', () => {
	const card = optionLine({ index: 2, ruling: 'A', ruled_on: '2026-10-01' });
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];

	render(Stage, {
		repos,
		selectedKey: lineKey('repo', 42, card),
		decisions: storeAnswering(storedAnswer(item()))
	});

	expect(screen.queryByRole('group', { name: 'Decide' })).not.toBeInTheDocument();
});

test('ABRD-130: the decided card of a noted answer shows the note, never a failure', async () => {
	const open = optionLine({ index: 2, fingerprint: 'fp-option' });
	const ruled = optionLine({ index: 2, ruling: 'A', ruled_on: '2026-10-01', via: 'board' });
	const written = item({ number: 42, lines: [ruled] });
	const answer = storedAnswer(written, 'ruled', 'Written over a change.');
	const decisions = storeAnswering(answer);
	const first = render(Stage, {
		repos: [repo({ items: [item({ number: 42, lines: [open] })] })],
		selectedKey: cardKey('repo', 42),
		decisions
	});
	screen.getByRole('button', { name: /^Decide A:/ }).click();
	await tick();
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);
	first.unmount();

	render(Stage, {
		repos: [repo({ items: [written] })],
		selectedKey: lineKey('repo', 42, ruled),
		decisions
	});

	expect(screen.getByText('Written over a change.')).toBeInTheDocument();
	expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});

test('ABRD-44: picking an option disables the picks, then posts the card with exactly that letter', async () => {
	const card = optionLine({ index: 2, fingerprint: 'fp-option' });
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];
	const send = vi.fn(async () => storedAnswer(item()) as DecisionResult);
	const decisions = new DecisionStore('token', inertBoard(), send as never);

	render(Stage, { repos, selectedKey: cardKey('repo', 42), decisions });
	screen.getByRole('button', { name: /^Decide B:/ }).click();
	await tick();

	for (const pick of within(screen.getByRole('group', { name: 'Decide' })).getAllByRole('button')) {
		expect(pick).toBeDisabled();
	}
	expect(send).not.toHaveBeenCalled();
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);
	expect(send).toHaveBeenCalledWith('token', {
		repo: 'repo',
		item: 42,
		lines: [{ line: 2, fingerprint: 'fp-option', option: 'B' }]
	});
});

test('ABRD-45: a changed option card hides the picks until Neu laden reloads it', async () => {
	const card = optionLine({ index: 2 });
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];
	const reload = vi.fn(async () => {});
	const decisions = storeAnswering({ status: 'failed', message: LINE_CHANGED_MESSAGE }, reload);

	render(Stage, { repos, selectedKey: cardKey('repo', 42), decisions });
	screen.getByRole('button', { name: /^Decide A:/ }).click();
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);

	expect(screen.getByRole('alert')).toHaveTextContent(LINE_CHANGED_MESSAGE);
	expect(screen.queryByRole('group', { name: 'Decide' })).not.toBeInTheDocument();
	screen.getByRole('button', { name: 'Neu laden' }).click();
	expect(reload).toHaveBeenCalledTimes(1);
});

test('ABRD-37: an already-ruled line of either form shows the decided card, never live choices', () => {
	const yesNo = line({
		index: 1,
		question: 'Guests allowed?',
		ruling: 'yes',
		ruled_on: '2026-10-01'
	});
	const option = optionLine({ index: 2, ruling: 'A', ruled_on: '2026-10-01', via: 'chat' });
	const repos = [repo({ items: [item({ number: 42, lines: [yesNo, option] })] })];
	const decisions = storeAnswering(storedAnswer(item()));

	const view = render(Stage, {
		repos,
		selectedKey: lineKey('repo', 42, yesNo),
		decisions
	});

	expect(screen.getByRole('heading', { name: 'Guests allowed?' })).toBeInTheDocument();
	expect(screen.getByText('Ja')).toBeInTheDocument();
	expect(screen.getByText('not recorded · 01.10.2026')).toBeInTheDocument();
	expect(screen.queryByRole('group', { name: 'Entscheidung' })).not.toBeInTheDocument();
	expect(screen.queryByText('Notiz')).not.toBeInTheDocument();

	view.rerender({ repos, selectedKey: lineKey('repo', 42, option), decisions });

	expect(screen.getByText('How', { selector: 'dt' })).toBeInTheDocument();
	expect(screen.getByText('From chat · 01.10.2026')).toBeInTheDocument();
	expect(screen.queryByText('Problem')).not.toBeInTheDocument();
	expect(screen.queryByRole('group', { name: 'Decide' })).not.toBeInTheDocument();
});

test('an already-ruled refusal hides the choices and offers a reload', async () => {
	const card = optionLine({ index: 2 });
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];
	const reload = vi.fn(async () => {});
	const decisions = storeAnswering({ status: 'already_ruled', message: null }, reload);

	render(Stage, { repos, selectedKey: cardKey('repo', 42), decisions });
	screen.getByRole('button', { name: /^Decide A:/ }).click();
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);

	expect(screen.getByRole('alert')).toHaveTextContent('Schon entschieden');
	expect(screen.queryByRole('group', { name: 'Decide' })).not.toBeInTheDocument();

	screen.getByRole('button', { name: 'Neu laden' }).click();
	expect(reload).toHaveBeenCalledTimes(1);
});

test('a hostile picture is embedded only as an image, never as markup', () => {
	const hostile =
		'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)">' +
		'<script>alert(2)</script><foreignObject><iframe/></foreignObject></svg>';
	const card = optionLine({ index: 2, picture: hostile, caption: 'Today the song is lost.' });
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];

	const { container } = render(Stage, {
		repos,
		selectedKey: cardKey('repo', 42),
		decisions: storeAnswering(storedAnswer(item()))
	});

	const image = screen.getByAltText('Today the song is lost.');
	expect(image.tagName).toBe('IMG');
	const source = image.getAttribute('src') ?? '';
	expect(source.startsWith('data:image/svg+xml;base64,')).toBe(true);
	const encoded = source.slice(source.indexOf(',') + 1);
	expect(Buffer.from(encoded, 'base64').toString('utf-8')).toBe(hostile);
	expect(container.querySelectorAll('script, foreignObject, iframe')).toHaveLength(0);
	expect(container.querySelectorAll('svg:not([aria-hidden="true"])')).toHaveLength(0);
});

test('hostile question, problem and reason render as text, never as markup', () => {
	const hostileQuestion = '"><img src=x onerror=alert(1)>';
	const hostileProblem = '<script>alert(2)</script>';
	const hostileReason = '<svg onload=alert(3)>';
	const card = optionLine({
		index: 2,
		question: hostileQuestion,
		problem: hostileProblem,
		reason: hostileReason
	});
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];

	const { container } = render(Stage, {
		repos,
		selectedKey: cardKey('repo', 42),
		decisions: storeAnswering(storedAnswer(item()))
	});

	expect(screen.getByRole('heading', { name: hostileQuestion })).toBeInTheDocument();
	expect(screen.getByText(hostileProblem)).toBeInTheDocument();
	expect(screen.getByText(hostileReason)).toBeInTheDocument();
	expect(container.querySelectorAll('script, img[src="x"]')).toHaveLength(0);
	expect(container.querySelectorAll('svg:not([aria-hidden="true"])')).toHaveLength(0);
	expect(container.querySelector('[onerror], [onload]')).toBeNull();
});

test('a plain failure keeps the choices usable for a retry', async () => {
	const card = optionLine({ index: 2 });
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];
	const decisions = storeAnswering({ status: 'failed', message: 'aco rule failed: boom' });

	render(Stage, { repos, selectedKey: cardKey('repo', 42), decisions });
	screen.getByRole('button', { name: /^Decide A:/ }).click();
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);

	expect(screen.getByRole('alert')).toHaveTextContent('aco rule failed: boom');
	expect(screen.getByRole('group', { name: 'Decide' })).toBeInTheDocument();
	expect(
		within(screen.getByRole('group', { name: 'Decide' })).getAllByRole('button')[0]
	).toBeEnabled();
});

function groupPoints() {
	return [2, 3, 5].map((index) =>
		optionLine({
			index,
			fingerprint: `fp-${index}`,
			question: `Question ${index}?`,
			area: 'Song-Seite',
			recommended: index === 3 ? 'B' : 'A'
		})
	);
}

function renderGroup(decisions: DecisionStore, points = groupPoints()) {
	const repos = [repo({ items: [item({ number: 7, lines: points })] })];
	return render(Stage, {
		repos,
		selectedKey: cardKey('repo', 7),
		decisions
	});
}

test('ABRD-83: a card of points is titled by its name and offers Accept all, Unclear and an Other… at every point, no pick row of its own', () => {
	renderGroup(storeAnswering(storedAnswer(item())));

	expect(screen.getByRole('heading', { name: 'Song-Seite · 3 points' })).toBeInTheDocument();
	expect(screen.queryByRole('group', { name: 'Decide' })).not.toBeInTheDocument();
	expect(screen.getByRole('button', { name: 'Accept all recommendations' })).toHaveTextContent(
		'Accept all'
	);
	expect(screen.queryByText(/chosen/)).not.toBeInTheDocument();
	expect(screen.getAllByRole('button', { name: /^Point \d: Other…$/ })).toHaveLength(3);
	expect(screen.getByRole('button', { name: 'Unclear' })).toBeInTheDocument();
});

test('ABRD-85: activating a point opens it, and another point closes the first', async () => {
	renderGroup(storeAnswering(storedAnswer(item())));
	const first = screen.getByRole('button', { name: /Question 2\?/ });
	const second = screen.getByRole('button', { name: /Question 3\?/ });

	await fireEvent.click(first);
	expect(first).toHaveAttribute('aria-expanded', 'true');
	expect(screen.getAllByText('Problem', { selector: 'dt' })).toHaveLength(1);
	await fireEvent.click(second);

	expect(first).toHaveAttribute('aria-expanded', 'false');
	expect(second).toHaveAttribute('aria-expanded', 'true');
});

test('ABRD-86: a pick answers its point alone: it waits, the other points stay open, and one post names only its line', async () => {
	const send = vi.fn(async () => storedAnswer(item()) as DecisionResult);
	const decisions = new DecisionStore('token', inertBoard(), send as never);
	renderGroup(decisions);

	screen.getByRole('button', { name: 'Point 1: B – As today' }).click();
	await tick();

	expect(screen.getByRole('button', { name: 'Point 1: B – As today' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	expect(screen.getByRole('button', { name: 'Point 1: A – Keep the song open' })).toBeDisabled();
	expect(screen.getByRole('button', { name: 'Point 2: A – Keep the song open' })).toBeEnabled();
	expect(screen.getByRole('button', { name: 'Point 2: Other…' })).toBeEnabled();
	expect(decisions.pendingEntries.map((entry) => entry.message)).toEqual([
		'1B · Song-Seite · 3 points'
	]);
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);
	expect(send).toHaveBeenCalledTimes(1);
	expect(send).toHaveBeenCalledWith('token', {
		repo: 'repo',
		item: 7,
		lines: [{ line: 2, fingerprint: 'fp-2', option: 'B' }]
	});
});

test('ABRD-87: picks on two points are two windows and two posts', async () => {
	const send = vi.fn(async () => storedAnswer(item()) as DecisionResult);
	const decisions = new DecisionStore('token', inertBoard(), send as never);
	renderGroup(decisions);

	for (const name of ['Point 1: B – As today', 'Point 3: B – As today']) {
		screen.getByRole('button', { name }).click();
		await tick();
	}

	expect(decisions.pendingEntries.map((entry) => entry.message)).toEqual([
		'1B · Song-Seite · 3 points',
		'3B · Song-Seite · 3 points'
	]);
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);
	expect(send).toHaveBeenCalledTimes(2);
});

test('ABRD-89: Accept all picks each recommended letter and posts the card after the window', async () => {
	const send = vi.fn(async () => storedAnswer(item()) as DecisionResult);
	const decisions = new DecisionStore('token', inertBoard(), send as never);
	renderGroup(decisions);

	screen.getByRole('button', { name: 'Accept all recommendations' }).click();
	await tick();

	expect(decisions.pendingEntries.map((entry) => entry.message)).toEqual([
		'1A 2B 3A · Song-Seite · 3 points'
	]);
	expect(screen.getByRole('button', { name: 'Accept all recommendations' })).toBeDisabled();
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);
	expect(send).toHaveBeenCalledWith('token', {
		repo: 'repo',
		item: 7,
		lines: [
			{ line: 2, fingerprint: 'fp-2', option: 'A' },
			{ line: 3, fingerprint: 'fp-3', option: 'B' },
			{ line: 5, fingerprint: 'fp-5', option: 'A' }
		]
	});
});

test('ABRD-45: a changed card hides its picks and Accept all until Neu laden', async () => {
	const decisions = storeAnswering({ status: 'failed', message: LINE_CHANGED_MESSAGE });
	renderGroup(decisions);

	screen.getByRole('button', { name: 'Accept all recommendations' }).click();
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);

	expect(screen.getByRole('alert')).toHaveTextContent(LINE_CHANGED_MESSAGE);
	expect(screen.queryByRole('group', { name: 'Point 1' })).not.toBeInTheDocument();
	expect(screen.queryByRole('button', { name: 'Accept all recommendations' })).toBeNull();
	expect(screen.getByRole('button', { name: 'Neu laden' })).toBeInTheDocument();
});

test('ABRD-154: Other… at a point answers that point alone with its own text', async () => {
	const send = vi.fn(async () => storedAnswer(item()) as DecisionResult);
	renderGroup(new DecisionStore('token', inertBoard(), send as never));

	screen.getByRole('button', { name: 'Point 2: Other…' }).click();
	await tick();
	const field = screen.getByRole('textbox', { name: 'Point 2: Your answer' });
	field.focus();
	await fireEvent.input(field, { target: { value: 'Only on desktop' } });
	screen.getByRole('button', { name: 'Send' }).click();
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);

	expect(send).toHaveBeenCalledWith('token', {
		repo: 'repo',
		item: 7,
		lines: [{ line: 3, fingerprint: 'fp-3' }],
		other: 'Only on desktop'
	});
});

test('ABRD-66: the open Other panel of a point and its draft survive the card turning into a one-point card', async () => {
	const decisions = storeAnswering(storedAnswer(item()));
	const points = groupPoints();
	const { rerender } = renderGroup(decisions, points);
	screen.getByRole('button', { name: 'Point 3: Other…' }).click();
	await tick();
	await fireEvent.input(screen.getByRole('textbox', { name: 'Point 3: Your answer' }), {
		target: { value: 'Only on desktop' }
	});

	await rerender({
		repos: [repo({ items: [item({ number: 7, lines: [points[2] as OptionLine] })] })],
		selectedKey: cardKey('repo', 7),
		decisions
	});

	expect(screen.getByRole('textbox', { name: 'Your answer' })).toHaveValue('Only on desktop');
});

test('ABRD-92: Unclear covers the points not waiting', async () => {
	const send = vi.fn(async () => storedAnswer(item(), 'returned') as DecisionResult);
	const decisions = new DecisionStore('token', inertBoard(), send as never);
	renderGroup(decisions);
	screen.getByRole('button', { name: 'Point 1: B – As today' }).click();
	await tick();

	screen.getByRole('button', { name: 'Unclear' }).click();
	await tick();
	screen.getByRole('button', { name: 'Send' }).click();
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);

	expect(send).toHaveBeenCalledWith('token', {
		repo: 'repo',
		item: 7,
		lines: [
			{ line: 3, fingerprint: 'fp-3' },
			{ line: 5, fingerprint: 'fp-5' }
		],
		unclear: true,
		note: null
	});
});

test('ABRD-61: a card of points with one point with its head offers no Unclear and keeps Accept all', () => {
	const points = groupPoints();
	points[1] = optionLine({ ...points[1], returned_on: '2026-10-27' });
	renderGroup(storeAnswering(storedAnswer(item())), points);

	expect(screen.queryByRole('button', { name: 'Unclear' })).toBeNull();
	expect(screen.getAllByRole('button', { name: /^Point \d: Other…$/ })).toHaveLength(3);
	expect(screen.getByRole('button', { name: 'Accept all recommendations' })).toBeInTheDocument();
});

test("ABRD-99, ABRD-100: a held pick lights its letter from the click and Saving shows from the window's end", async () => {
	const card = optionLine({ index: 2 });
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];
	let answer: (result: DecisionResult) => void = () => {};
	const send = vi.fn(() => new Promise<DecisionResult>((resolve) => (answer = resolve)));
	const decisions = new DecisionStore('token', inertBoard(), send as never);
	render(Stage, { repos, selectedKey: cardKey('repo', 42), decisions });

	screen.getByRole('button', { name: /^Decide B:/ }).click();
	await tick();

	expect(screen.getByRole('button', { name: /^Decide B:/ })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	expect(screen.getByRole('button', { name: /^Decide A:/ })).toHaveAttribute(
		'aria-pressed',
		'false'
	);
	expect(screen.queryByText(STATE_LABEL.saving)).toBeNull();
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);
	expect(screen.getByText(STATE_LABEL.saving)).toBeInTheDocument();
	expect(screen.getByRole('button', { name: /^Decide B:/ })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	answer(storedAnswer(item()));
});

test('ABRD-97: a failed answer brings back Other… and Unclear in place of Saving', async () => {
	const card = optionLine({ index: 2 });
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];
	const decisions = storeAnswering({ status: 'failed', message: 'aco unavailable' });
	render(Stage, { repos, selectedKey: cardKey('repo', 42), decisions });

	screen.getByRole('button', { name: /^Decide B:/ }).click();
	await vi.advanceTimersByTimeAsync(UNDO_SECONDS * 1000);

	expect(screen.queryByText(STATE_LABEL.saving)).toBeNull();
	expect(screen.getByRole('button', { name: 'Other…' })).toBeEnabled();
	expect(screen.getByRole('button', { name: 'Unclear' })).toBeEnabled();
});

function recordedStage(fetched: typeof fetchRecording) {
	const card = optionLine({
		index: 2,
		recording: 'sha256:abc',
		rollback: 'Back to the browser jump.'
	});
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];
	const decisions = new DecisionStore(
		'token',
		inertBoard(),
		undefined,
		undefined,
		undefined,
		fetched
	);
	render(Stage, { repos, selectedKey: cardKey('repo', 42), decisions });
}

test('ABRD-205: a recorded card shows no picks while its recording loads, then the player and the picks', async () => {
	vi.useRealTimers();
	recordedStage(async () => 'blob:played');

	expect(screen.queryByRole('group', { name: 'Decide' })).not.toBeInTheDocument();
	await vi.waitFor(() => expect(screen.getByRole('group', { name: 'Decide' })).toBeInTheDocument());
	expect(document.querySelector('video')?.getAttribute('src')).toBe('blob:played');
	expect(screen.getByText('Back to the browser jump.')).toBeInTheDocument();
});

test('ABRD-205: a recorded card whose recording is missing shows one sentence, no picks and no Other…, and keeps Unclear', async () => {
	vi.useRealTimers();
	recordedStage(async () => null);

	await vi.waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument());
	expect(screen.queryByRole('group', { name: 'Decide' })).not.toBeInTheDocument();
	expect(screen.queryByRole('button', { name: 'Other…' })).toBeNull();
	expect(screen.getByRole('button', { name: 'Unclear' })).toBeEnabled();
});

test('ABRD-204: a card without a recording fetches nothing', () => {
	const fetched = vi.fn(async () => 'blob:played');
	const card = optionLine({ index: 2 });
	const repos = [repo({ items: [item({ number: 42, lines: [card] })] })];
	const decisions = new DecisionStore(
		'token',
		inertBoard(),
		undefined,
		undefined,
		undefined,
		fetched
	);

	render(Stage, { repos, selectedKey: cardKey('repo', 42), decisions });

	expect(fetched).not.toHaveBeenCalled();
});
