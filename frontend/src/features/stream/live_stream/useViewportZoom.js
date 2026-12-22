import { computed, ref, shallowRef, watch } from 'vue'

const ZOOM_STEP = 1.25
const MAX_ZOOM = 8
const MIN_FIT_FRACTION = 0.6

// Pan limits keep small images centered and prevent dragging past an edge.
function clampPan(offset, extent) {
  const limit = Math.max(0, extent / 2)
  return Math.max(-limit, Math.min(limit, offset))
}

// Zoom level, toolbar state and canvas transform for one live view.
export function useViewportZoom(frameInfo) {
  const image = shallowRef(null)
  const box = shallowRef({ width: 0, height: 0, dpr: 1 })
  // Zoom is in screen pixels per source pixel. Offsets are CSS pixels from the viewport center.
  const zoom = ref(null)
  const x = ref(0)
  const y = ref(0)
  const fit = computed(() => image.value
    ? Math.min(box.value.width / image.value.width, box.value.height / image.value.height) * box.value.dpr
    : 0)
  const ready = computed(() => !!frameInfo.value && fit.value > 0)
  const ratio = computed(() => zoom.value ?? fit.value)
  const minimum = computed(() => Math.min(1, fit.value * MIN_FIT_FRACTION))
  const controls = computed(() => ({
    label: !ready.value || zoom.value === null ? 'Fit' : Math.round(ratio.value * 100) + '%',
    isFit: ready.value && zoom.value === null,
    isActual: ready.value && zoom.value === 1,
    disabled: !ready.value,
    canZoomIn: ready.value && ratio.value < MAX_ZOOM,
    canZoomOut: ready.value && ratio.value > minimum.value,
  }))
  const view = computed(() => ({
    canPan: ready.value && ratio.value > fit.value,
    pixelated: ready.value && zoom.value >= 1,
    transform: ready.value && zoom.value !== null
      ? `translate(${x.value}px, ${y.value}px) scale(${ratio.value / fit.value})` : '',
  }))

  // Fit window restores automatic sizing and centers the image.
  function reset() {
    zoom.value = null
    x.value = y.value = 0
  }

  // Hide image and Show image keep the zoom for the same camera, stream and frame size.
  watch(frameInfo, frame => {
    if (!frame) return
    const previous = image.value
    if (previous && frame.device_id === previous.device_id && frame.stream_epoch === previous.stream_epoch
      && frame.width === previous.width && frame.height === previous.height) return
    image.value = frame
    reset()
  }, { immediate: true })

  // Shared pan bounds for dragging, zooming and resizing.
  function moveTo(left, top) {
    const scale = ratio.value / box.value.dpr
    x.value = clampPan(left, image.value.width * scale - box.value.width)
    y.value = clampPan(top, image.value.height * scale - box.value.height)
  }

  // Reapply the zoom floor and convert pan offsets to the new display scale.
  function handleResize(width, height, dpr = 1) {
    if (width <= 0 || height <= 0) return
    const factor = box.value.dpr / dpr
    box.value = { width, height, dpr }
    if (zoom.value === null) return
    zoom.value = Math.max(minimum.value, zoom.value)
    moveTo(x.value * factor, y.value * factor)
  }

  // Fit window, Zoom in, Zoom out and Actual size (1:1) share this entry point.
  function handleZoom(action, anchorX = 0, anchorY = 0, steps = 1) {
    if (!ready.value) return
    if (action === 'fit') return reset()
    const current = ratio.value
    const step = ZOOM_STEP ** steps
    if (action === 'actual') zoom.value = 1
    else if (action === 'in' && controls.value.canZoomIn) zoom.value = Math.min(MAX_ZOOM, current * step)
    else if (action === 'out' && controls.value.canZoomOut) zoom.value = Math.min(MAX_ZOOM, Math.max(minimum.value, current / step))
    else return
    // Keep the same source pixel under the pointer, unless an edge stops the pan.
    const factor = zoom.value / current
    moveTo(anchorX + (x.value - anchorX) * factor, anchorY + (y.value - anchorY) * factor)
  }

  // Pointer drags and arrow keys supply relative offsets in CSS pixels.
  function handlePan(dx, dy) {
    if (view.value.canPan) moveTo(x.value + dx, y.value + dy)
  }

  return { controls, view, handleZoom, handlePan, handleResize }
}
