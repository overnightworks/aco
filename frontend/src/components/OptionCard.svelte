<script lang="ts">
	import type { Snippet } from 'svelte';
	import { cardMeta } from '../app/model/optionCard';
	import type { RecordingState } from '../app/state/decision.svelte';
	import type { OptionLine } from '../types';
	import CardFrame from './CardFrame.svelte';
	import OptionRows from './OptionRows.svelte';

	let {
		repo,
		item,
		line,
		recording,
		saving,
		children
	}: {
		repo: string;
		item: number;
		line: OptionLine;
		/** How the line's recording stands, absent on a line without one. */
		recording?: RecordingState;
		/** The card's answer is being saved (ABRD-100). */
		saving: boolean;
		children?: Snippet;
	} = $props();
</script>

<div class="option-card">
	<CardFrame
		meta={{ ...cardMeta(repo, line), ...(saving && { saving: true as const }) }}
		title={line.question}
	>
		<OptionRows {repo} {item} {line} {recording} />
		{@render children?.()}
	</CardFrame>
</div>
