<script lang="ts">
	import { nextOpen, type OpenOption, RECORDING_LABEL, ROW_LABEL } from '../app/model/optionCard';
	import type { RecordingState } from '../app/state/decision.svelte';
	import type { OptionLine } from '../types';
	import CardRow from './CardRow.svelte';
	import EnlargeablePicture from './EnlargeablePicture.svelte';
	import OptionDetails from './OptionDetails.svelte';
	import RecordingPlayer from './RecordingPlayer.svelte';

	let {
		repo,
		item,
		line,
		recording
	}: {
		repo: string;
		item: number;
		line: OptionLine;
		/** How the line's recording stands (ABRD-203); absent on a line without one. */
		recording?: RecordingState;
	} = $props();

	let openOption: OpenOption = $state(null);
</script>

<CardRow label={ROW_LABEL.problem}>
	<p>{line.problem}</p>
</CardRow>
{#if line.rollback !== undefined}
	<CardRow label={RECORDING_LABEL.rollback}>
		<p>{line.rollback}</p>
	</CardRow>
{/if}
{#if line.picture !== undefined}
	<CardRow label={ROW_LABEL.today}>
		<EnlargeablePicture
			picture={line.picture}
			alt={line.caption ?? ROW_LABEL.today}
			caption={line.caption}
			thumbnail
		/>
	</CardRow>
{/if}
{#if recording !== undefined}
	<CardRow label={RECORDING_LABEL.row}>
		<RecordingPlayer {recording} />
	</CardRow>
{/if}
<CardRow label={ROW_LABEL.options}>
	<ol aria-label={ROW_LABEL.options}>
		{#each line.options as option (option.letter)}
			{const isOpen = $derived(openOption === option.letter)}
			<li>
				<button
					type="button"
					class="disclosure"
					aria-expanded={isOpen}
					onclick={() => (openOption = nextOpen(openOption, option.letter))}
				>
					<span class="letter">{option.letter}</span>
					<span>
						<strong>{option.name}</strong>
						<span class="effect">{option.effect}</span>
					</span>
					<svg class="chevron" aria-hidden="true" viewBox="0 0 16 16" width="16" height="16">
						<path
							d="m4 6 4 4 4-4"
							fill="none"
							stroke="currentColor"
							stroke-width="1.7"
							stroke-linecap="round"
							stroke-linejoin="round"
						/>
					</svg>
				</button>
				{#if isOpen}
					<OptionDetails {repo} {item} {line} {option} />
				{/if}
			</li>
		{/each}
	</ol>
</CardRow>
<CardRow label={ROW_LABEL.recommendation}>
	<div class="recommendation">
		<span class="letter recommended">{line.recommended}</span>
		<p>{line.reason}</p>
	</div>
</CardRow>

<style>
	p {
		margin: 0;
	}
	ol {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	li + li {
		border-top: 1px solid var(--line);
		margin-top: 8px;
	}
	:global(.option-card) button.disclosure {
		display: grid;
		grid-template-columns: 26px minmax(0, 1fr) 16px;
		column-gap: 12px;
		align-items: start;
		width: 100%;
		padding: 4px 0;
		border: 0;
		border-radius: 6px;
		background: none;
		font: inherit;
		color: inherit;
		text-align: left;
		cursor: pointer;
	}
	:global(.option-card) li + li > button.disclosure {
		padding-top: 12px;
	}
	button:hover strong {
		text-decoration: underline;
		text-underline-offset: 3px;
	}
	.chevron {
		margin-top: 3px;
		color: var(--fg-3);
		transition: transform 0.15s;
	}
	button[aria-expanded='true'] .chevron {
		transform: rotate(180deg);
	}
	li + li > button .chevron {
		margin-top: 11px;
	}
	@media (prefers-reduced-motion: reduce) {
		.chevron {
			transition: none;
		}
	}
	strong {
		display: block;
		font-weight: 600;
	}
	.effect {
		display: block;
		color: var(--fg-2);
	}
	.letter {
		flex: none;
		display: grid;
		place-items: center;
		width: 26px;
		height: 26px;
		margin-top: -1px;
		border: 1.5px solid var(--line-strong);
		border-radius: 50%;
		font-family: var(--font-display);
		font-size: 14px;
		font-weight: 700;
		line-height: 1;
		color: var(--fg-2);
	}
	.letter.recommended {
		border-color: var(--accent);
		background: var(--accent);
		color: var(--accent-fg);
	}
	.recommendation {
		display: flex;
		align-items: center;
		gap: 12px;
		padding: 8px 12px;
		border-radius: 12px;
		background: var(--accent-soft);
	}
</style>
