<script setup>
import { computed } from 'vue'

const props = defineProps({
  label: { type: String, default: 'Loading' },
  value: { type: Number, default: 0 },
})

const percent = computed(() => Number.isFinite(props.value) ? Math.min(100, Math.max(0, props.value)) : 0)
</script>

<template>
  <span
    class="app-progress relative block h-[var(--hk-progress-height)] w-full overflow-hidden
           rounded-[var(--hk-radius)] bg-[var(--hk-hairline)]"
  >
    <progress
      class="sr-only"
      :aria-label="label"
      max="100"
      :value="$attrs.class?.split(/\s+/).includes('indeterminate') ? undefined : percent"
    />
    <span
      class="fill block h-full origin-left rounded-[inherit] bg-[var(--hk-primary)]"
      :style="{ '--ratio': percent / 100 }"
    />
  </span>
</template>

<style scoped>
.fill {
  transform: scaleX(var(--ratio));
  transition: transform var(--hk-motion-slide) linear, background-color var(--hk-motion-color);
}

.determinate.running .fill { transition: none; }
.determinate.paused .fill { background-color: var(--hk-text-muted); }
.app-progress:has(progress[value="100"]) { animation: complete var(--hk-motion-progress-done) ease-out; }

.indeterminate .fill {
  width: 35%;
  transform: none;
  transition: none;
  animation: travel var(--hk-motion-progress) ease-in-out infinite;
}

@keyframes travel {
  from { transform: translateX(-100%); }
  50% { transform: translateX(100%); }
  to { transform: translateX(286%); }
}

@keyframes complete {
  50% { opacity: .55; }
}
</style>
