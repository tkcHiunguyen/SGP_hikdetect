<script setup>
import { computed } from 'vue'
import AppKeyValueList from '@/components/ui/AppKeyValueList.vue'

const props = defineProps({ currentScore: Number, maxScore: Number })

// Show sharpness keeps a zero score visible even on a flat image.
const scores = computed(() => [
  { label: 'Current Score', value: props.currentScore?.toFixed(2) ?? '--' },
  { label: 'Current Max', value: props.maxScore?.toFixed(2) ?? '--' },
])
</script>

<template>
  <section
    class="sharpness-overlay pointer-events-none w-48 max-w-[calc(100%-1rem)] select-none rounded-lg
           border border-solid border-[var(--hk-primary)] px-3 py-2.5 text-[color:var(--hk-white)]"
    aria-label="Sharpness"
  >
    <h3 class="m-0 mb-2 text-[.6875rem] font-bold tracking-widest text-[color:var(--hk-green-light)]">SHARPNESS</h3>
    <AppKeyValueList :items="scores" inline style="row-gap: .25rem" />
  </section>
</template>

<style scoped>
.sharpness-overlay {
  --hk-text-muted: color-mix(in srgb, var(--hk-white) 80%, transparent);
  background: color-mix(in srgb, var(--hk-charcoal) 92%, transparent);
  box-shadow: var(--hk-popover-shadow);
}
</style>
