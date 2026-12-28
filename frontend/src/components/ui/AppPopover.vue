<script setup>
import { useId } from 'vue'
import AppButton from './AppButton.vue'

defineProps({ label: { type: String, required: true }, align: { type: String, default: 'start' } })
const id = useId()
// Apply these attributes to a custom trigger to keep native popover toggling.
const triggerProps = { popovertarget: id, 'aria-controls': id }
</script>

<template>
  <slot name="trigger" :trigger-props="triggerProps">
    <AppButton v-bind="triggerProps" variant="outline" compact>{{ label }}</AppButton>
  </slot>
  <div :id="id" class="app-popover" :data-align="align" popover="auto" role="group" :aria-label="label">
    <slot />
  </div>
</template>

<style scoped>
.app-popover {
  max-width: calc(100% - 2rem);
  max-height: calc(100% - 2rem);
  margin: auto;
  padding: .75rem;
  border: 1px solid var(--hk-hairline);
  border-radius: var(--hk-radius);
  background: var(--hk-surface-soft);
  color: var(--hk-text);
  box-shadow: var(--hk-popover-shadow);
}

@supports (position-area: block-end span-inline-end) {
  .app-popover {
    inset: auto;
    margin: .25rem 0;
    position-area: block-end span-inline-end;
    position-try-fallbacks: flip-block, flip-inline, flip-block flip-inline;
  }
  .app-popover[data-align='end'] { position-area: block-end span-inline-start; }
}
</style>
