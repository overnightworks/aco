<script lang="ts">
	import type { ComponentProps, Snippet } from 'svelte';
	import { cardTitle, pickedLetter, type Pick } from '../app/model/card';
	import {
		GROUP_LABEL,
		hasFinalOption,
		pointGroupLabel,
		pointPickLabel,
		pointsMeta
	} from '../app/model/optionCard';
	import type { RecordingState } from '../app/state/decision.svelte';
	import type { CardOption, OptionLine } from '../types';
	import CardFrame from './CardFrame.svelte';
	import CardRow from './CardRow.svelte';
	import EscapeRow from './EscapeRow.svelte';
	import OptionRows from './OptionRows.svelte';
	import WarnMark from './WarnMark.svelte';

	let {
		repo,
		item,
		points,
		open,
		held,
		locked,
		blocked,
		withheld,
		recordingOf,
		saving,
		escapes,
		onToggle,
		onPick,
		children
	}: {
		repo: string;
		item: number;
		/** The card's points as shown now, in aco's order. */
		points: readonly OptionLine[];
		/** The line index of the one open point, if any. */
		open: number | null;
		/** The picks of the answers waiting in their undo window or being saved: their letters stay marked. */
		held: readonly Pick[];
		/** The card needs `Neu laden` before it can be decided. */
		locked: boolean;
		/** The points whose controls are disabled: waiting, or the card is reading again. */
		blocked: ReadonlySet<number>;
		/** The points that take no answer yet: their recording is not ready (ABRD-205). */
		withheld: ReadonlySet<number>;
		/** How a point's recording stands, undefined for a point without one. */
		recordingOf: (point: OptionLine) => RecordingState | undefined;
		/** A point of the card is being saved (ABRD-100). */
		saving: boolean;
		/** A point's own Other: its panel, draft and handlers. */
		escapes: (
			point: OptionLine
		) => Omit<ComponentProps<typeof EscapeRow>, 'points' | 'kinds' | 'number' | 'pending'>;
		onToggle: (index: number) => void;
		onPick: (point: OptionLine, option: CardOption) => void;
		children?: Snippet;
	} = $props();
</script>

<div class="option-card">
	<CardFrame
		meta={{ ...pointsMeta(repo, points), ...(saving && { saving: true as const }) }}
		title={cardTitle(points)}
	>
		{#each points as point, position (point.index)}
			{const number = $derived(position + 1)}
			{const isOpen = $derived(open === point.index)}
			{const picked = $derived(pickedLetter(held, point))}
			<CardRow label={position === 0 ? GROUP_LABEL.points : ''}>
				<div class="point">
					<button
						type="button"
						class="toggle"
						aria-expanded={isOpen}
						onclick={() => onToggle(point.index)}
					>
						<span class="number">{number}</span>
						<span class="point-question">
							{point.question}
							{#if hasFinalOption(point)}
								<span class="final"><WarnMark /></span>
							{/if}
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
						</span>
					</button>
					{#if !locked && !withheld.has(point.index)}
						<div class="picks" role="group" aria-label={pointGroupLabel(number)}>
							{#each point.options as option (option.letter)}
								<button
									type="button"
									class={[
										'pick',
										{
											recommended: !blocked.has(point.index) && option.letter === point.recommended,
											chosen: option.letter === picked
										}
									]}
									aria-pressed={option.letter === picked}
									disabled={blocked.has(point.index)}
									aria-label={pointPickLabel(number, option)}
									onclick={() => onPick(point, option)}
								>
									{option.letter}
								</button>
							{/each}
						</div>
						<EscapeRow
							points={[point]}
							kinds={['other']}
							{number}
							pending={blocked.has(point.index)}
							{...escapes(point)}
						/>
					{/if}
				</div>
			</CardRow>
			{#if isOpen}
				<OptionRows {repo} {item} line={point} recording={recordingOf(point)} />
			{/if}
		{/each}
		{@render children?.()}
	</CardFrame>
</div>

<style>
	.point {
		padding: 4px 0;
		display: grid;
		grid-template-columns: minmax(0, 1fr) auto auto;
		align-items: center;
		gap: 12px;
	}
	.point > :global(.panel) {
		grid-column: 1 / -1;
	}
	.point button.toggle {
		display: grid;
		grid-template-columns: 20px minmax(0, 1fr);
		column-gap: 8px;
		align-items: start;
		padding: 0;
		border: 0;
		background: none;
		font: inherit;
		color: inherit;
		text-align: left;
		cursor: pointer;
	}
	.number {
		font-family: var(--font-display);
		font-size: 16px;
		font-weight: 700;
		color: var(--fg-3);
	}
	.point-question {
		font-weight: 600;
	}
	.point button.toggle:hover .point-question {
		text-decoration: underline;
		text-underline-offset: 3px;
	}
	.final {
		display: inline-flex;
		margin-left: 6px;
		color: var(--warn);
	}
	.chevron {
		display: inline-block;
		margin-left: 4px;
		vertical-align: -3px;
		color: var(--fg-3);
		transition: transform 0.15s;
	}
	button[aria-expanded='true'] .chevron {
		transform: rotate(180deg);
	}
	@media (prefers-reduced-motion: reduce) {
		.chevron {
			transition: none;
		}
	}
	.picks {
		display: flex;
		gap: 6px;
	}
	.point button.pick {
		min-width: 46px;
		height: 38px;
		padding: 0 10px;
		border: 1.5px solid var(--line-strong);
		border-radius: 10px;
		background: var(--surface);
		font-family: var(--font-display);
		font-size: 16px;
		font-weight: 700;
		transition:
			background-color 0.12s,
			border-color 0.12s,
			color 0.12s;
	}
	@media (prefers-reduced-motion: reduce) {
		.point button.pick {
			transition: none;
		}
	}
	.point button.pick.recommended {
		border-width: 2px;
		border-color: var(--accent);
		background: var(--accent-soft);
		color: var(--accent);
	}
	.point button.pick.chosen {
		border-color: var(--accent);
		background: var(--accent);
		color: var(--accent-fg);
	}
	.point button.pick:not(.recommended):not(.chosen):hover:enabled {
		border-color: var(--fg-2);
	}
	@media (max-width: 760px) {
		.point {
			grid-template-columns: minmax(0, 1fr) auto;
		}
		.point button.toggle {
			grid-column: 1 / -1;
		}
		.picks {
			padding-left: 28px;
		}
		.point button.pick {
			min-width: 52px;
			height: 44px;
		}
	}
</style>
