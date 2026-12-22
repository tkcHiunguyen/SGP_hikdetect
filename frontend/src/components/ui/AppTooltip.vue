<script setup>
import { useId, useTemplateRef } from 'vue'

defineProps({ text: { type: String, required: true }, above: Boolean })
const id = useId()
const tip = useTemplateRef('tip')

// Open the tooltip for pointer hover or visible keyboard focus.
function handleShow(event) {
  if (event.pointerType === 'touch' || (event.type === 'focusin' && !event.target.matches(':focus-visible'))) return
  tip.value.showPopover()
}
</script>

<template>
  <span
    class="app-tooltip inline-flex"
    @pointerenter="handleShow"
    @pointerleave="tip.hidePopover()"
    @focusin="handleShow"
    @focusout="tip.hidePopover()"
    @click="tip.hidePopover()"
  >
    <slot :description-id="id" />
    <span :id="id" ref="tip" class="app-tooltip-text" :data-above="above" popover="hint" role="tooltip">
      <span class="app-tooltip-label">{{ text }}</span>
    </span>
  </span>
</template>

<style scoped>
.app-tooltip {
  anchor-name: --trigger;
  anchor-scope: --trigger;
}

.app-tooltip-text {
  --duration: var(--hk-motion-fast);
  --delay: 0s;
  inset: auto;
  position-anchor: --trigger;
  position-area: bottom;
  justify-self: anchor-center;
  margin: .5rem;
  max-width: min(16rem, 100vw - 1rem);
  overflow: visible;
  overflow-wrap: anywhere;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--hk-white);
  pointer-events: none;
  transition: opacity var(--hk-motion-fast) var(--delay),
    display var(--hk-motion-fast) allow-discrete, overlay var(--hk-motion-fast) allow-discrete;
}

.app-tooltip-label {
  display: block;
  padding: .375rem .625rem;
  border: 1px solid color-mix(in srgb, var(--hk-primary) 38%, var(--hk-charcoal));
  border-radius: .375rem;
  background: color-mix(in srgb, var(--hk-charcoal) 93%, var(--hk-white));
  box-shadow: var(--hk-popover-shadow);
  font-size: var(--hk-font-size-panel-title);
  line-height: 1.35;
  font-weight: 700;
  text-align: center;
  transform-origin: center;
  transition: scale var(--duration) ease var(--delay), color var(--duration) ease-in-out var(--delay);
}

.app-tooltip-text[data-above='true'] { position-area: top; }

/* Keep the arrow on the button even when the label shifts away from a screen edge. */
.app-tooltip-text::before {
  content: '';
  position: fixed;
  position-anchor: inherit;
  position-area: inherit;
  width: anchor-size(width);
  height: calc(.5rem + 1px);
  background: conic-gradient(from 135deg at 50% 40%, var(--hk-primary) 90deg, transparent 0);
}

.app-tooltip-text[data-above='true']::before { rotate: 180deg; }

.app-tooltip-text:popover-open {
  --duration: var(--hk-motion-tooltip);
  --delay: var(--hk-motion-slide);
  pointer-events: auto;
}

.app-tooltip:has(:focus-visible) .app-tooltip-text { --delay: 0s; }

.app-tooltip-text:not(:popover-open) {
  opacity: 0;
  .app-tooltip-label { scale: 0 1; color: transparent; }
}

@starting-style {
  .app-tooltip-text:popover-open {
    opacity: 0;
    .app-tooltip-label { scale: 0 1; color: transparent; }
  }
}
</style>
