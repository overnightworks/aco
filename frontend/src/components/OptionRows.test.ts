import { fireEvent, render, screen } from '@testing-library/svelte';
import { expect, test } from 'vitest';
import { PICTURE, picturelessOptionLine, resultlessOption } from '../test-support/board';
import OptionRows from './OptionRows.svelte';

function picturelessCard() {
	return picturelessOptionLine({
		options: [
			resultlessOption({ name: 'Song stays open', effect: 'The app jumps itself.' }),
			resultlessOption({ letter: 'B', name: 'As today', effect: 'The browser jumps.' })
		]
	});
}

test('ABRD-43: a card without a Today picture shows no Today row and no picture', () => {
	render(OptionRows, { repo: 'songmaker', item: 1843, line: picturelessCard() });

	const labels = screen.getAllByRole('term').map((term) => term.textContent);
	expect(labels).toContain('Problem');
	expect(labels).not.toContain('Today');
	expect(screen.queryByRole('img')).not.toBeInTheDocument();
	expect(screen.queryByRole('button', { name: 'Enlarge picture' })).not.toBeInTheDocument();
});

test('an option with neither a result picture nor the same-as-today mark shows its effect alone', async () => {
	render(OptionRows, { repo: 'songmaker', item: 1843, line: picturelessCard() });

	const option = screen.getByRole('button', { name: /Song stays open/ });
	expect(option).toHaveTextContent('The app jumps itself.');
	await fireEvent.click(option);

	expect(option.getAttribute('aria-expanded')).toBe('true');
	expect(screen.queryByText('Result', { selector: 'dt' })).not.toBeInTheDocument();
	expect(screen.getByText('You notice', { selector: 'dt' })).toBeInTheDocument();
});

test('a Today picture without a caption still shows, labelled Today', () => {
	const line = { ...picturelessCard(), picture: PICTURE };

	render(OptionRows, { repo: 'songmaker', item: 1843, line });

	expect(screen.getByRole('img', { name: 'Today' })).toBeInTheDocument();
});

test('ABRD-203: a recorded line shows its rollback under Problem and its player above the Options', () => {
	const line = picturelessOptionLine({
		recording: 'sha256:abc',
		rollback: 'Back to the browser jump.'
	});
	render(OptionRows, {
		repo: 'songmaker',
		item: 1843,
		line: { ...line, options: picturelessCard().options },
		recording: { kind: 'ready', url: 'blob:played' }
	});

	const labels = screen.getAllByRole('term').map((term) => term.textContent);
	expect(labels).toEqual(['Problem', 'Rollback', 'Recording', 'Options', 'Recommendation']);
	expect(screen.getByText('Back to the browser jump.')).toBeInTheDocument();
});

test('ABRD-203: the player is muted, never autoplays and plays from the blob URL', () => {
	const line = picturelessOptionLine({ recording: 'sha256:abc', rollback: 'Back.' });
	const { container } = render(OptionRows, {
		repo: 'songmaker',
		item: 1843,
		line,
		recording: { kind: 'ready', url: 'blob:played' }
	});

	const player = container.querySelector('video');
	expect(player?.muted).toBe(true);
	expect(player?.autoplay).toBe(false);
	expect(player?.getAttribute('src')).toBe('blob:played');
});

test.each([
	['loading', { kind: 'loading' } as const, 'Loading the recording…'],
	[
		'missing',
		{ kind: 'missing' } as const,
		'The recording is missing or changed, so this card takes no answer until it is stored again.'
	]
])(
	'ABRD-205: a %s recording is one sentence in place of the player',
	(_name, recording, sentence) => {
		const line = picturelessOptionLine({ recording: 'sha256:abc', rollback: 'Back.' });
		const { container } = render(OptionRows, { repo: 'songmaker', item: 1843, line, recording });

		expect(screen.getByText(sentence)).toBeInTheDocument();
		expect(container.querySelector('video')).toBeNull();
	}
);

test('ABRD-203: a line without a recording shows neither rollback nor player', () => {
	render(OptionRows, { repo: 'songmaker', item: 1843, line: picturelessCard() });

	const labels = screen.getAllByRole('term').map((term) => term.textContent);
	expect(labels).toEqual(['Problem', 'Options', 'Recommendation']);
});
