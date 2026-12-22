<script setup>
import { computed, ref, useId } from 'vue'

const props = defineProps({
  orientation: { type: String, default: 'horizontal', validator: value => ['horizontal', 'vertical'].includes(value) },
  min: { type: Number, default: 0 },
  max: { type: Number, default: 100 },
  label: { type: String, default: 'Resize panels' },
})
const model = defineModel({ type: Number, default: 50 })
const paneId = useId()
const splitter = ref(null)
const vertical = computed(() => props.orientation === 'vertical')
const min = computed(() => Math.min(100, Math.max(0, Number.isFinite(props.min) ? props.min : 0)))
const max = computed(() => Math.max(min.value, Math.min(100, Number.isFinite(props.max) ? props.max : 100)))
const clamp = value => Math.min(max.value, Math.max(min.value, value))
const size = computed(() => clamp(Number.isFinite(model.value) ? model.value : 50))
let drag

// Drag the divider along the split axis. Panel sizes are percentages of usable space.
function coordinate(event) {
  return vertical.value ? event.clientY : event.clientX
}

function handleDragStart(event) {
  if (drag || event.button !== 0 || min.value === max.value) return
  const handle = event.currentTarget
  const available = vertical.value
    ? splitter.value.clientHeight - handle.offsetHeight
    : splitter.value.clientWidth - handle.offsetWidth
  if (available <= 0) return
  handle.setPointerCapture(event.pointerId)
  drag = { id: event.pointerId, start: coordinate(event), size: size.value, available }
}

function handleDragMove(event) {
  if (event.pointerId !== drag?.id) return
  model.value = clamp(drag.size + 100 * (coordinate(event) - drag.start) / drag.available)
}

function handleDragEnd(event) {
  if (event.pointerId === drag?.id) drag = undefined
}

// Keyboard resize. Shift increases the arrow step from one to ten percentage points.
function handleKeydown(event) {
  if (min.value === max.value) return
  let next
  const previous = vertical.value ? 'ArrowUp' : 'ArrowLeft'
  const following = vertical.value ? 'ArrowDown' : 'ArrowRight'
  const step = event.shiftKey ? 10 : 1
  switch (event.key) {
    case previous: next = size.value - step; break
    case following: next = size.value + step; break
    case 'Home': next = min.value; break
    case 'End': next = max.value; break
    default: return
  }
  event.preventDefault()
  model.value = clamp(next)
}
</script>

<template>
  <div
    ref="splitter"
    class="app-splitter"
    :data-orientation="vertical ? 'vertical' : 'horizontal'"
    :style="{ '--split-start': `${size}fr`, '--split-end': `${100 - size}fr` }"
  >
    <div :id="paneId" class="min-h-0 min-w-0 overflow-auto"><slot name="start" /></div>
    <div
      class="app-splitter-handle"
      role="separator"
      :tabindex="min === max ? -1 : 0"
      :aria-disabled="min === max || undefined"
      :aria-label="label"
      :aria-controls="paneId"
      :aria-orientation="vertical ? 'horizontal' : 'vertical'"
      :aria-valuemin="min"
      :aria-valuemax="max"
      :aria-valuenow="size"
      @keydown="handleKeydown"
      @pointerdown="handleDragStart"
      @pointermove="handleDragMove"
      @pointerup="handleDragEnd"
      @pointercancel="handleDragEnd"
      @lostpointercapture="handleDragEnd"
    />
    <div class="min-h-0 min-w-0 overflow-auto"><slot name="end" /></div>
  </div>
</template>

<style scoped>
.app-splitter {
  display: grid;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
  grid-template: minmax(0, 1fr) / minmax(0, var(--split-start)) .75rem minmax(0, var(--split-end));
}

.app-splitter[data-orientation='vertical'] {
  grid-template: minmax(0, var(--split-start)) .75rem minmax(0, var(--split-end)) / minmax(0, 1fr);
}

.app-splitter-handle {
  position: relative;
  cursor: col-resize;
  touch-action: none;
}

.app-splitter-handle::before {
  position: absolute;
  inset: 0 50%;
  border-left: 1px solid var(--hk-hairline);
  content: '';
}

.app-splitter[data-orientation='vertical'] > .app-splitter-handle { cursor: row-resize; }
.app-splitter[data-orientation='vertical'] > .app-splitter-handle::before {
  inset: 50% 0;
  border-top: 1px solid var(--hk-hairline);
  border-left: 0;
}

.app-splitter-handle:hover::before { border-color: var(--hk-accent-ink); }
.app-splitter-handle:focus-visible { outline: 2px solid var(--hk-accent-ink); outline-offset: -2px; }
</style>
