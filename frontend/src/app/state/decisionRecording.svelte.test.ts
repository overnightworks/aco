import { expect, test, vi } from 'vitest';
import type { fetchRecording } from '../../client';
import { inertBoard, optionLine } from '../../test-support/board';
import { DecisionStore } from './decision.svelte';

const DIGEST = 'sha256:abc';

function storeFetching(fetched: typeof fetchRecording) {
	return new DecisionStore('token', inertBoard(), undefined, undefined, undefined, fetched);
}

test('ABRD-204: a recording is loading until its fetch answers, then ready with its URL', async () => {
	const fetched = vi.fn(async () => 'blob:played');
	const store = storeFetching(fetched);

	store.loadRecording(DIGEST);
	const before = store.recording(DIGEST);
	await vi.waitFor(() => expect(store.recording(DIGEST).kind).toBe('ready'));

	expect(before).toEqual({ kind: 'loading' });
	expect(store.recording(DIGEST)).toEqual({ kind: 'ready', url: 'blob:played' });
});

test.each([
	['the board refuses it', async () => null],
	[
		'the fetch fails',
		async () => {
			throw new TypeError('network');
		}
	]
])('ABRD-205: a recording is missing when %s', async (_name, fetched) => {
	const store = storeFetching(fetched as typeof fetchRecording);

	store.loadRecording(DIGEST);
	await vi.waitFor(() => expect(store.recording(DIGEST).kind).toBe('missing'));
});

test('ABRD-204: a recording is fetched once however often its card asks', () => {
	const fetched = vi.fn(async () => 'blob:played');
	const store = storeFetching(fetched);

	store.loadRecording(DIGEST);
	store.loadRecording(DIGEST);

	expect(fetched).toHaveBeenCalledTimes(1);
});

test('ABRD-205: a point withholds its answers until its recording is ready, and a point without one never', async () => {
	const store = storeFetching(vi.fn(async () => 'blob:played'));
	const recorded = optionLine({ recording: DIGEST, rollback: 'Back.' });
	const plain = optionLine();

	const whileLoading = store.withholds(recorded);
	store.loadRecording(DIGEST);
	await vi.waitFor(() => expect(store.recording(DIGEST).kind).toBe('ready'));

	expect([whileLoading, store.withholds(recorded), store.withholds(plain)]).toEqual([
		true,
		false,
		false
	]);
});
