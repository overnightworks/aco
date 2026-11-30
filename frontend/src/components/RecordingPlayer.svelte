<script lang="ts">
	import { RECORDING_LABEL } from '../app/model/optionCard';
	import type { RecordingState } from '../app/state/decision.svelte';

	let { recording }: { recording: RecordingState } = $props();
</script>

{#if recording.kind === 'ready'}
	<video
		src={recording.url}
		controls
		muted
		playsinline
		preload="metadata"
		aria-label={RECORDING_LABEL.player}
	></video>
{:else if recording.kind === 'loading'}
	<p class="status" role="status">{RECORDING_LABEL.loading}</p>
{:else}
	<p class="status unavailable" role="alert">{RECORDING_LABEL.unavailable}</p>
{/if}

<style>
	video {
		display: block;
		width: 100%;
		max-height: 60vh;
		border-radius: 8px;
		background: var(--surface);
	}
	.status {
		margin: 0;
		color: var(--fg-2);
	}
	.unavailable {
		color: var(--fg);
	}
</style>
