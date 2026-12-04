import type { Page } from '@playwright/test';
import { expect, test } from './consoleGuard';
import { routeRepositories } from './decideRow';
import { arrange, item, openSteps, stepTable } from './itemFixture';
import { readBoardRuntime } from './runtime';

test.describe.configure({ mode: 'serial' });

const COMMAND = 'cd ~/repo && make release TARGET=production';
const LINK = 'http://127.0.0.1:8765/run';

for (const viewport of [
	{ width: 1280, height: 900 },
	{ width: 390, height: 844 }
]) {
	test.describe(`${viewport.width}px steps view`, () => {
		test.use({ viewport, permissions: ['clipboard-read', 'clipboard-write'] });

		async function fitsTheWidth(page: Page): Promise<boolean> {
			return page.evaluate(
				() => document.documentElement.scrollWidth <= document.documentElement.clientWidth
			);
		}

		test('ABRD-159, ABRD-160, ABRD-195: a command shows in a box and Copy copies exactly it', async ({
			page
		}, testInfo) => {
			await arrange([{ ...item(7, 'Release the build'), step: stepTable({ paste: COMMAND }) }]);
			await openSteps(page);

			const card = page.getByRole('article', { name: /Release the build/ });
			await expect(card.getByText('Decide.', { exact: true })).toBeVisible();
			await expect(card.getByText('Release the build.', { exact: true })).toBeVisible();
			await expect(card.locator('pre')).toHaveText(COMMAND);
			await expect(card.getByText('The page shows green.')).toBeVisible();
			await expect(card.getByText('Antwort: Ja / Nein')).toBeVisible();
			await expect(card.getByRole('link', { name: 'Öffnen' })).toHaveCount(0);

			await card.getByRole('button', { name: 'Copy' }).click();
			await expect(card.getByRole('button', { name: 'Copied' })).toBeVisible();
			expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(COMMAND);

			expect(await fitsTheWidth(page)).toBe(true);
			await page.screenshot({ path: testInfo.outputPath(`steps-command-${viewport.width}.png`) });
		});

		test('ABRD-195, ABRD-196: a link shows as Öffnen that opens a new tab', async ({
			page
		}, testInfo) => {
			await arrange([{ ...item(7, 'Release the build'), step: stepTable({ paste: LINK }) }]);
			await openSteps(page);

			const card = page.getByRole('article', { name: /Release the build/ });
			await expect(card.getByText('Decide.', { exact: true })).toBeVisible();
			const open = card.getByRole('link', { name: 'Öffnen' });
			await expect(open).toHaveAttribute('href', LINK);
			await expect(open).toHaveAttribute('target', '_blank');
			await expect(open).toHaveAttribute('rel', 'noopener noreferrer');
			await expect(card.locator('pre')).toHaveCount(0);
			await expect(card.getByRole('button', { name: 'Copy' })).toHaveCount(0);

			expect(await fitsTheWidth(page)).toBe(true);
			await page.screenshot({ path: testInfo.outputPath(`steps-link-${viewport.width}.png`) });
		});

		test('ABRD-198: each step shows wartet seit and links #n to its item, and a long title fits', async ({
			page
		}, testInfo) => {
			const longTitle = `Release ${'the very long build title '.repeat(6)}`;
			await arrange([
				{ ...item(7, longTitle), step: stepTable(), since: '2026-11-01' },
				{ ...item(6, 'Second step'), step: stepTable(), since: '2026-10-05' }
			]);
			await openSteps(page);

			for (const [title, date] of [
				[/Release the very long/, '01.11.2026'],
				[/Second step/, '05.10.2026']
			] as const) {
				await expect(
					page.getByRole('article', { name: title }).getByText(`wartet seit ${date}`)
				).toBeVisible();
			}
			const link = page.getByRole('article', { name: /Release the very long/ }).getByRole('link', {
				name: '#7'
			});
			await expect(link).toHaveAttribute('href', /\/issues\/7$/);
			await expect(link).toHaveAttribute('target', '_blank');
			await expect(link).toHaveAttribute('rel', 'noopener noreferrer');

			expect(await fitsTheWidth(page)).toBe(true);
			await page.screenshot({ path: testInfo.outputPath(`steps-since-${viewport.width}.png`) });
		});

		test('ABRD-196: Öffnen on a link paste opens its target in a new tab', async ({ page }) => {
			const target = readBoardRuntime().appUrl;
			await arrange([{ ...item(7, 'Release the build'), step: stepTable({ paste: target }) }]);
			await openSteps(page);

			const [opened] = await Promise.all([
				page.waitForEvent('popup'),
				page.getByRole('link', { name: 'Öffnen' }).click()
			]);

			await expect(opened).toHaveURL(target);
		});

		test('ABRD-199: the repository whose first step waits since the newer day stands first', async ({
			page
		}, testInfo) => {
			await arrange([{ ...item(7, 'Release the build'), step: stepTable(), since: '2026-11-01' }]);
			await routeRepositories(page, ['Projekt A', 'Projekt B'], () => ({}), {
				'Projekt A': (served) => ({
					steps: served.steps.map((step) => ({ ...step, since: '2026-10-01' }))
				})
			});
			await openSteps(page);

			await expect(page.getByRole('heading', { level: 2 })).toHaveText(['Projekt B', 'Projekt A']);
			await page.screenshot({ path: testInfo.outputPath(`steps-groups-${viewport.width}.png`) });
		});

		test('ABRD-162: with no step the view says nothing waits', async ({ page }) => {
			await arrange([item(8, 'Quiet')]);
			const { appUrl, token } = readBoardRuntime();
			await page.goto(`${appUrl}#t=${token}`);

			await page
				.getByRole('navigation', { name: 'Views' })
				.getByRole('button', { name: /^Steps/ })
				.click();

			await expect(page.getByText('No step is waiting for you.')).toBeVisible();
		});
	});
}
