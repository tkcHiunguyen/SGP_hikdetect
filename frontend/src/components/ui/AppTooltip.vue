<script setup>
import { ref, useId } from 'vue'

defineProps({ text: { type: String, required: true } })
const id = useId()
const dismissed = ref(false)
</script>

<template>
  <span
    class="app-tooltip relative inline-flex"
    :data-dismissed="dismissed"
    @keydown.esc="dismissed = true"
    @pointerenter="dismissed = false"
    @focusin="dismissed = false"
  >
    <slot :description-id="id" />
    <span :id="id" class="app-tooltip-text" role="tooltip">{{ text }}</span>
  </span>
</template>

<style scoped>
.app-tooltip-text {
  position: absolute;
  z-index: 10;
  inset-block-end: 100%;
  inset-inline-start: 0;
  max-width: min(16rem, 90vw);
  width: max-content;
  padding: .25rem .5rem;
  border-radius: var(--hk-radius);
  background: var(--hk-charcoal);
  color: var(--hk-white);
  font-size: .875rem;
  visibility: hidden;
}

.app-tooltip:not([data-dismissed='true']):is(:hover, :focus-within) .app-tooltip-text {
  visibility: visible;
}
</style>
