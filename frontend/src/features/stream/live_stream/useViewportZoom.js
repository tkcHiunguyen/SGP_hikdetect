import { computed, ref, shallowRef, watch } from 'vue'

const ZOOM_STEP = 1.25
const MAX_ZOOM = 8
const MIN_FIT_FRACTION = 0.6
const PIXEL_EPSILON = 1e-9

// Correct floating-point drift at half percentages in the zoom label only.
function formatZoom(ratio) {
  const percent = ratio * 100
  return Math.round(percent + percent * Number.EPSILON) + '%'
}

// Pan limits keep small images centered and prevent dragging past an edge.
function clampPan(offset, extent) {
  const limit = Math.max(0, extent / 2)
  return Math.max(-limit, Math.min(limit, offset))
}

// Zoom, pan and rotation for one live view.
export function useViewportZoom(frameInfo) {
  const image = shallowRef(null)
  const box = shallowRef({ width: 0, height: 0, dpr: 1 })
  // Zoom is in screen pixels per source pixel. Offsets are CSS pixels from the viewport center.
  const zoom = ref(null)
  const turns = ref(0)
  const x = ref(0)
  const y = ref(0)

  // CSS object-contain fits the original image before the canvas is rotated.
  function fitRatio({ width, height }) {
    return Math.min(box.value.width / width, box.value.height / height) * box.value.dpr
  }

  const oriented = computed(() => turns.value % 2
    ? { width: image.value.height, height: image.value.width } : image.value)
  const fit = computed(() => image.value ? fitRatio(oriented.value) : 0)
  const ready = computed(() => !!frameInfo.value && fit.value > 0)
  const ratio = computed(() => zoom.value ?? fit.value)
  const minimum = computed(() => Math.min(1, fit.value * MIN_FIT_FRACTION))
  const controls = computed(() => ({
    label: !ready.value || zoom.value === null ? 'Fit' : formatZoom(ratio.value),
    isFit: ready.value && zoom.value === null,
    isActual: ready.value && zoom.value === 1,
    disabled: !ready.value,
    canZoomIn: ready.value && ratio.value < MAX_ZOOM,
    canZoomOut: ready.value && ratio.value > minimum.value,
  }))
  const view = computed(() => {
    const rotate = turns.value ? ` rotate(${turns.value * 90}deg)` : ''
    return {
      pixelAt,
      canPan: ready.value && ratio.value > fit.value,
      pixelated: ready.value && zoom.value >= 1,
      transform: ready.value && (zoom.value !== null || turns.value)
        ? `translate(${x.value}px, ${y.value}px) scale(${ratio.value / fitRatio(image.value)})${rotate}` : '',
    }
  })

  // Crosshair maps viewport CSS pixels back to the unrotated camera frame.
  function pixelAt(left, top) {
    const { width, height, dpr } = box.value
    if (!ready.value || left < 0 || top < 0 || left >= width || top >= height) return null
    const scale = ratio.value / dpr
    const paddingX = (width - oriented.value.width * scale) / 2
    const paddingY = (height - oriented.value.height * scale) / 2
    const col = Math.floor((left - paddingX - x.value) / scale + PIXEL_EPSILON)
    const row = Math.floor((top - paddingY - y.value) / scale + PIXEL_EPSILON)
    if (col < 0 || row < 0 || col >= oriented.value.width || row >= oriented.value.height) return null

    const point = { left, top, insetX: Math.max(0, paddingX), insetY: Math.max(0, paddingY) }
    const lastX = image.value.width - 1
    const lastY = image.value.height - 1
    switch (turns.value) {
      case 1: return { ...point, x: row, y: lastY - col }
      case 2: return { ...point, x: lastX - col, y: lastY - row }
      case 3: return { ...point, x: lastX - row, y: col }
      default: return { ...point, x: col, y: row }
    }
  }

  // Fit window restores automatic sizing and centers the image.
  function reset() {
    zoom.value = null
    x.value = y.value = 0
  }

  // Keep rotation for the current stream. A new frame size only resets zoom and pan.
  watch(frameInfo, frame => {
    if (!frame) return
    const previous = image.value
    if (!previous || frame.device_id !== previous.device_id || frame.stream_epoch !== previous.stream_epoch) {
      turns.value = 0
    } else if (frame.width === previous.width && frame.height === previous.height) return
    image.value = frame
    reset()
  }, { immediate: true })

  // Shared pan bounds for dragging, zooming and resizing.
  function moveTo(left, top) {
    const scale = ratio.value / box.value.dpr
    x.value = clampPan(left, oriented.value.width * scale - box.value.width)
    y.value = clampPan(top, oriented.value.height * scale - box.value.height)
  }

  // Rotate left or right around the viewport center, keeping the same pixel in focus where possible.
  function handleRotate(direction) {
    if (!ready.value || (direction !== -1 && direction !== 1)) return
    turns.value = (turns.value + direction + 4) % 4
    if (zoom.value === null) return
    zoom.value = Math.max(minimum.value, zoom.value)
    moveTo(-direction * y.value, direction * x.value)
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

  return { controls, view, handleZoom, handleRotate, handlePan, handleResize }
}
