<script setup>
defineProps({
  label: { type: String, required: true },
  tone: { type: String, default: 'neutral' },
  dotOnly: Boolean,
})
</script>

<template>
  <span
    class="status-badge inline-flex shrink-0 cursor-default items-center gap-1.5 rounded-[var(--hk-radius)] text-xs font-bold select-none"
    :class="{ 'border border-solid px-2 py-1': !dotOnly }"
    :data-tone="tone"
  >
    <span class="status-dot size-2 rounded-full bg-current" aria-hidden="true" />
    <span :class="{ 'sr-only': dotOnly }">{{ label }}</span>
  </span>
</template>

<style scoped>
.status-badge { color: var(--hk-text-muted); }
.status-badge[data-tone='primary'] { color: var(--hk-primary); }
.status-badge[data-tone='white'] { color: var(--hk-white); }
.status-badge:is([data-tone='primary'], [data-tone='white']) .status-dot {
  width: .375rem;
  height: .375rem;
  box-shadow: 0 0 6px color-mix(in srgb, currentColor 50%, transparent);
}
.status-badge[data-tone='success'] { color: var(--hk-success); }
.status-badge[data-tone='warning'] { color: var(--hk-toast-warning); }
.status-badge[data-tone='danger'] { color: var(--hk-error); }
</style>
