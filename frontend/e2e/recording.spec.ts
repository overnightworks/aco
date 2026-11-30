import { readFileSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { expect, test } from './consoleGuard';
import { pick, picks } from './decideRow';
import {
	arrange,
	item,
	optionEntry,
	removeRecording,
	storeRecording,
	storedLine,
	type CardOption,
	type OptionEntry
} from './itemFixture';
import { readBoardRuntime } from './runtime';
import { RECORDING_LABEL } from '../src/app/model/optionCard';
import { UNDO_SECONDS } from '../src/app/model/decision';

// One shared board server backs every test in this file (see global-setup.ts).
test.describe.configure({ mode: 'serial' });

const PAST_UNDO_WINDOW_MS = UNDO_SECONDS * 1000 + 500;
const ROLLBACK = 'Der Sprung geht zurück auf den Browser-Sprung von heute.';
const NEVER_STORED = `sha256:${'0'.repeat(64)}`;
const RECORDING = new Uint8Array(readFileSync(new URL('./recording.webm', import.meta.url)));
const VIEWPORTS = [
	{ name: 'desktop', width: 1280, height: 900 },
	{ name: 'phone', width: 390, height: 844 }
];

const OPTIONS: CardOption[] = (['A', 'B'] as const).map((letter) => ({
	name: `Weg ${letter}`,
	effect: `Wirkung von Weg ${letter}.`,
	same_as_today: true,
	notice: 'Du merkst es.',
	cost: 'Aufwand.',
	undo: 'reversible',
	undo_how: 'jederzeit',
	contract: `Vertrag ${letter}.`
}));

function recordedCard(recording: string, overrides: Partial<OptionEntry> = {}) {
	return optionEntry('Satz 1', {
		question: 'Zeigt die Aufnahme es?',
		option: OPTIONS,
		recording,
		rollback: ROLLBACK,
		...overrides
	});
}

async function open(page: Page, width: number, height: number): Promise<void> {
	const { appUrl, token } = readBoardRuntime();
	await page.setViewportSize({ width, height });
	await page.clock.install();
	await page.goto(`${appUrl}#t=${token}`);
	if (width === 390) {
		await page.locator('.tracks').getByTitle('Zeigt die Aufnahme es?').click();
	}
}

for (const viewport of VIEWPORTS) {
	test.describe(viewport.name, () => {
		test('ABRD-203: a recorded card shows a muted player above its options and the rollback under Problem', async ({
			page
		}, testInfo) => {
			const digest = await storeRecording(RECORDING);
			await arrange([item(31, 'Aufnahme', recordedCard(digest))]);

			await open(page, viewport.width, viewport.height);

			const player = page.locator('video');
			await expect(player).toBeVisible();
			expect(
				await player.evaluate((video: HTMLVideoElement) => [video.muted, video.autoplay])
			).toEqual([true, false]);
			await expect(player).toHaveJSProperty('paused', true);
			const terms = await page.getByRole('term').allTextContents();
			expect(terms.slice(0, 3)).toEqual(['Problem', RECORDING_LABEL.rollback, 'Today']);
			expect(terms).toContain(RECORDING_LABEL.row);
			const [playerBox, optionsBox] = await Promise.all([
				player.boundingBox(),
				page.getByRole('list', { name: 'Options' }).boundingBox()
			]);
			expect(playerBox?.y).toBeLessThan(optionsBox?.y ?? 0);
			await expect(page.getByText(ROLLBACK)).toBeVisible();
			await page.screenshot({ path: testInfo.outputPath(`recorded-${viewport.name}.png`) });
		});

		test('ABRD-204: the player plays from a blob URL the policy allows, with no console violation', async ({
			page
		}) => {
			const digest = await storeRecording(RECORDING);
			await arrange([item(32, 'Aufnahme', recordedCard(digest))]);
			await open(page, viewport.width, viewport.height);

			const player = page.locator('video');
			await expect(player).toHaveAttribute('src', /^blob:/);
			await expect
				.poll(() => player.evaluate((video: HTMLVideoElement) => video.readyState))
				.toBeGreaterThan(0);
			await player.evaluate((video: HTMLVideoElement) => video.play());
			await expect
				.poll(() => player.evaluate((video: HTMLVideoElement) => video.currentTime))
				.toBeGreaterThan(0);
		});

		test('ABRD-205: a recording missing at load replaces the player with one sentence and leaves Unclear', async ({
			page
		}) => {
			await arrange([item(33, 'Aufnahme', recordedCard(NEVER_STORED))]);

			await open(page, viewport.width, viewport.height);

			await expect(page.getByRole('alert')).toHaveText(RECORDING_LABEL.unavailable);
			await expect(page.locator('video')).toHaveCount(0);
			await expect(picks(page)).toHaveCount(0);
			await expect(page.getByRole('button', { name: 'Other…' })).toHaveCount(0);
			await expect(page.getByRole('button', { name: 'Unclear' })).toBeEnabled();
		});

		test('ABRD-202: a recording removed after the page loaded refuses the answer and writes nothing', async ({
			page
		}) => {
			const digest = await storeRecording(RECORDING);
			await arrange([item(34, 'Aufnahme', recordedCard(digest))]);
			await open(page, viewport.width, viewport.height);
			await expect(page.locator('video')).toBeVisible();
			await removeRecording(digest);

			await pick(page, 'A').click();
			await page.clock.runFor(PAST_UNDO_WINDOW_MS);

			await expect(page.getByRole('alert')).toContainText(
				'The recording of this card is missing or changed; it takes no answer.'
			);
			expect((await storedLine(34, 1)).ruling).toBeNull();
		});
	});
}

test('ABRD-202: a recorded card whose recording stays stored is answered and written', async ({
	page
}) => {
	const digest = await storeRecording(RECORDING);
	await arrange([item(35, 'Aufnahme', recordedCard(digest))]);
	await open(page, 1280, 900);
	await expect(page.locator('video')).toBeVisible();

	await pick(page, 'B').click();
	await page.clock.runFor(PAST_UNDO_WINDOW_MS);

	await expect.poll(() => storedLine(35, 1)).toMatchObject({ ruling: 'B', via: 'board' });
});
