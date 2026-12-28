<script setup>
import { computed, ref, useTemplateRef, watch } from 'vue'
import { ROI_MIN_SIZE_PX } from '@/stores/streamStore.js'

const EDGE_HIT_PX = 10
const HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w']
const CURSORS = {
  move: 'move',
  n: 'ns-resize',
  s: 'ns-resize',
  e: 'ew-resize',
  w: 'ew-resize',
  nw: 'nwse-resize',
  se: 'nwse-resize',
  ne: 'nesw-resize',
  sw: 'nesw-resize',
}

const props = defineProps({
  enabled: Boolean,
  editing: Boolean,
  rect: { type: Object, default: null },
  view: { type: Object, required: true },
})
const emit = defineEmits(['update:rect'])
const overlay = useTemplateRef('overlay')
const drag = ref(null)
const hoverAction = ref(null)
const geometry = computed(() => props.rect ? props.view.mapSourceRect(props.rect) : null)
const interactive = computed(() => props.editing && !!geometry.value)

watch(interactive, active => {
  if (!active) {
    drag.value = null
    hoverAction.value = null
  }
})

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value))
}

// Pick a move or resize action from the handle or displayed ROI border.
function getAction(event, roi) {
  const handle = event.target?.dataset?.handle
  if (handle) return handle
  const bounds = overlay.value?.getBoundingClientRect()
  if (!bounds) return null
  const x = event.clientX - bounds.left
  const y = event.clientY - bounds.top
  const edgeX = Math.min(EDGE_HIT_PX, roi.width / 4)
  const edgeY = Math.min(EDGE_HIT_PX, roi.height / 4)
  const left = Math.abs(x - roi.left) <= edgeX
  const right = Math.abs(x - (roi.left + roi.width)) <= edgeX
  const top = Math.abs(y - roi.top) <= edgeY
  const bottom = Math.abs(y - (roi.top + roi.height)) <= edgeY
  if (top && left) return 'nw'
  if (top && right) return 'ne'
  if (bottom && left) return 'sw'
  if (bottom && right) return 'se'
  if (top) return 'n'
  if (bottom) return 's'
  if (left) return 'w'
  if (right) return 'e'
  if (x >= roi.left && x <= roi.left + roi.width && y >= roi.top && y <= roi.top + roi.height) return 'move'
  return null
}

// Drag the displayed ROI in viewport coordinates and map the result back to source pixels.
function handlePointerDown(event) {
  if (!interactive.value || event.button !== 0 || !event.isPrimary || !props.rect) return
  const shape = geometry.value
  const action = getAction(event, shape.roi)
  if (!action) return
  event.preventDefault()
  event.currentTarget.setPointerCapture(event.pointerId)
  hoverAction.value = action
  drag.value = {
    id: event.pointerId,
    action,
    clientX: event.clientX,
    clientY: event.clientY,
    image: { ...shape.image },
    roi: { ...shape.roi },
    scale: shape.scale,
    source: { ...props.rect },
  }
}

function handlePointerMove(event) {
  const active = drag.value
  if (!active) {
    hoverAction.value = interactive.value ? getAction(event, geometry.value.roi) : null
    return
  }
  if (active.id !== event.pointerId) return
  const current = geometry.value
  if (!current || current.scale !== active.scale
    || current.image.left !== active.image.left || current.image.top !== active.image.top
    || current.image.width !== active.image.width || current.image.height !== active.image.height) {
    handlePointerUp(event)
    return
  }
  const dx = event.clientX - active.clientX
  const dy = event.clientY - active.clientY
  const { action, image, roi, scale, source } = active
  const imgRight = image.left + image.width
  const imgBottom = image.top + image.height
  let nextDisplay
  if (action === 'move') {
    nextDisplay = {
      left: clamp(roi.left + dx, image.left, imgRight - roi.width),
      top: clamp(roi.top + dy, image.top, imgBottom - roi.height),
      width: roi.width,
      height: roi.height,
    }
  } else {
    const minPx = Math.min(ROI_MIN_SIZE_PX * scale, image.width, image.height)
    let left = roi.left
    let right = roi.left + roi.width
    let top = roi.top
    let bottom = roi.top + roi.height
    if (action.includes('w')) left = clamp(roi.left + dx, image.left, right - minPx)
    if (action.includes('e')) right = clamp(right + dx, left + minPx, imgRight)
    if (action.includes('n')) top = clamp(roi.top + dy, image.top, bottom - minPx)
    if (action.includes('s')) bottom = clamp(bottom + dy, top + minPx, imgBottom)
    nextDisplay = { left, top, width: right - left, height: bottom - top }
  }
  const mapped = props.view.unmapDisplayRect(nextDisplay)
  if (!mapped) return
  if (action === 'move') {
    emit('update:rect', {
      x: Math.round(mapped.x),
      y: Math.round(mapped.y),
      width: source.width,
      height: source.height,
    })
  } else {
    const minSize = Math.min(ROI_MIN_SIZE_PX, Math.round(image.width / scale), Math.round(image.height / scale))
    let x1 = Math.round(mapped.x)
    let y1 = Math.round(mapped.y)
    let x2 = Math.round(mapped.x + mapped.width)
    let y2 = Math.round(mapped.y + mapped.height)
    if (x2 - x1 < minSize) {
      if (Math.abs(x2 - (source.x + source.width)) <= Math.abs(x1 - source.x)) x1 = x2 - minSize
      else x2 = x1 + minSize
    }
    if (y2 - y1 < minSize) {
      if (Math.abs(y2 - (source.y + source.height)) <= Math.abs(y1 - source.y)) y1 = y2 - minSize
      else y2 = y1 + minSize
    }
    emit('update:rect', { x: x1, y: y1, width: x2 - x1, height: y2 - y1 })
  }
}

function handlePointerUp(event) {
  if (event.pointerId !== drag.value?.id) return
  if (event.currentTarget.hasPointerCapture?.(event.pointerId)) {
    event.currentTarget.releasePointerCapture(event.pointerId)
  }
  drag.value = null
}

function handlePointerLeave() {
  if (!drag.value) hoverAction.value = null
}

const mask = computed(() => {
  const shape = geometry.value
  if (!shape || !props.enabled) return []
  const { image, roi } = shape
  const right = image.left + image.width
  const bottom = image.top + image.height
  return [
    { left: image.left, top: image.top, width: image.width, height: Math.max(0, roi.top - image.top) },
    { left: image.left, top: roi.top + roi.height, width: image.width, height: Math.max(0, bottom - roi.top - roi.height) },
    { left: image.left, top: roi.top, width: Math.max(0, roi.left - image.left), height: roi.height },
    { left: roi.left + roi.width, top: roi.top, width: Math.max(0, right - roi.left - roi.width), height: roi.height },
  ]
})

const roiStyle = computed(() => {
  const roi = geometry.value?.roi
  if (!roi) return undefined
  const cursor = interactive.value ? (CURSORS[drag.value?.action ?? hoverAction.value] ?? 'move') : undefined
  return { left: `${roi.left}px`, top: `${roi.top}px`, width: `${roi.width}px`, height: `${roi.height}px`, cursor }
})
</script>

<template>
  <div
    ref="overlay"
    class="pointer-events-none absolute inset-0 overflow-hidden"
    :aria-hidden="!enabled && !editing"
  >
    <div
      v-for="(part, index) in mask"
      :key="index"
      class="absolute bg-black/50"
      :style="{ left: `${part.left}px`, top: `${part.top}px`, width: `${part.width}px`, height: `${part.height}px` }"
    />
    <div
      v-if="(enabled || editing) && geometry"
      class="roi-outline absolute"
      :class="{ 'editing pointer-events-auto touch-none select-none': interactive }"
      :style="roiStyle"
      @pointerdown="handlePointerDown"
      @pointermove="handlePointerMove"
      @pointerup="handlePointerUp"
      @pointercancel="handlePointerUp"
      @lostpointercapture="handlePointerUp"
      @pointerleave="handlePointerLeave"
    >
      <span class="roi-label pointer-events-none select-none">ROI {{ rect.width }} × {{ rect.height }}</span>
      <template v-if="editing">
        <i
          v-for="handle in HANDLES"
          :key="handle"
          :data-handle="handle"
          class="roi-handle"
          :class="`handle-${handle}`"
        />
      </template>
    </div>
  </div>
</template>

<style scoped>
.roi-outline { border: 2px solid var(--hk-green-light); box-shadow: 0 0 0 1px var(--hk-black); }
.roi-outline.editing { cursor: move; }
.roi-label { position: absolute; top: 5px; left: 5px; padding: 2px 6px; border-radius: 2px; background: rgb(0 0 0 / 72%); color: var(--hk-white); font-size: .6875rem; font-weight: 700; line-height: 1.3; white-space: nowrap; }
.roi-handle { position: absolute; width: 8px; height: 8px; border: 1px solid var(--hk-black); background: var(--hk-green-light); }
.handle-nw { left: -5px; top: -5px; cursor: nwse-resize; }
.handle-n { left: calc(50% - 4px); top: -5px; cursor: ns-resize; }
.handle-ne { right: -5px; top: -5px; cursor: nesw-resize; }
.handle-e { right: -5px; top: calc(50% - 4px); cursor: ew-resize; }
.handle-se { right: -5px; bottom: -5px; cursor: nwse-resize; }
.handle-s { left: calc(50% - 4px); bottom: -5px; cursor: ns-resize; }
.handle-sw { left: -5px; bottom: -5px; cursor: nesw-resize; }
.handle-w { left: -5px; top: calc(50% - 4px); cursor: ew-resize; }
</style>
