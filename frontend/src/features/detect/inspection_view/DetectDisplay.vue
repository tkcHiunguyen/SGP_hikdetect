<script setup>
import { computed, onActivated, onDeactivated, onMounted, onUnmounted, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { useRouter } from 'vue-router'
import AppButton from '@/components/ui/AppButton.vue'
import AppImageOverlay from '@/components/ui/AppImageOverlay.vue'
import AppPanel from '@/components/ui/AppPanel.vue'
import AppViewport from '@/components/ui/AppViewport.vue'
import { useRoi } from '@/composables/useRoi.js'
import { useCameraStore } from '@/stores/cameraStore.js'
import { useDetectStore } from '@/stores/detectStore.js'
import DetectPaperInfoOverlay from './components/DetectPaperInfoOverlay.vue'
import DetectResultOverlay from './components/DetectResultOverlay.vue'
import { useDetectionPreview } from './useDetectionPreview.js'

const PAPER_STATE_META = {
  PAPER_PRESENT: { label: 'Paper Present', tone: 'ok' },
  PAPER_BREAK_SUSPECTED: { label: 'Paper Break', tone: 'danger' },
  PAPER_REFERENCE_REQUIRED: { label: 'Paper Sample Required', tone: 'warning' },
  PAPER_REFERENCE_MISMATCH: { label: 'Sample Size Mismatch', tone: 'warning' },
  PAPER_FLATTEN_REFERENCE_REQUIRED: { label: 'Context Image Required', tone: 'warning' },
  PAPER_ROI_REQUIRED: { label: 'Paper ROI Required', tone: 'warning' },
  PAPER_ROI_INVALID: { label: 'Invalid Paper ROI', tone: 'warning' },
  PAPER_CHECK_DISABLED: { label: 'Paper Check Off', tone: 'neutral' },
}

const props = defineProps({ view: { type: Object, required: true } })
const emit = defineEmits(['frame', 'resize', 'zoom', 'pan'])

const router = useRouter()
const cameras = useCameraStore()
const detect = useDetectStore()
// Detect can be the first page opened after reload, so hydrate the ROI session here.
const roi = useRoi({ syncSession: true })
const viewport = useTemplateRef('viewport')
const pageInactive = ref(false)
const frameInfo = shallowRef(null)

const { deviceId, hasFrame } = useDetectionPreview(
  cameras,
  detect,
  pageInactive,
  viewport,
  (event, payload) => {
    if (event === 'frame') frameInfo.value = payload
    if (payload && dpr !== window.devicePixelRatio) handleResize()
    emit(event, payload)
  },
)

onDeactivated(() => { pageInactive.value = true })
onActivated(() => { pageInactive.value = false })

// Load the per-camera ROI profile and frame size when the first frame arrives, like Live View.
const { setFrameSize, setPreviewActive } = roi
watch(() => [deviceId.value, deviceId.value ? hasFrame.value : false], ([id, active]) => {
  if (!id) return
  setPreviewActive(active)
  if (active) {
    const info = frameInfo.value
    if (info?.width && info?.height) setFrameSize({ width: info.width, height: info.height })
  }
})

const gridLayer = computed(() => detect.showGrid && hasFrame.value ? 'overlay' : 'background')
const activeRoi = computed(() => {
  if (!hasFrame.value) return null
  return roi.enabled.value ? roi.rect.value : null
})
const paperStateBadge = computed(() => {
  if (!detect.isRunning) return null
  const state = detect.status.paperState
  if (!state) return null
  const meta = PAPER_STATE_META[state] ?? { label: state, tone: 'neutral' }
  const ratio = detect.status.paperAcceptedRatio
  const detail = Number.isFinite(ratio) ? `${(ratio * 100).toFixed(1)}%` : null
  return { ...meta, detail }
})

// Track viewport size and display scale across layout changes and monitors.
const WHEEL_UNITS_PER_STEP = [100, 3, 1]
const WHEEL_RESET_MS = 200
let wheelDelta = 0
let wheelMode
let lastWheelTime = 0
let observer
let drag
let dpr
let resolution

function handleResize() {
  if (dpr !== window.devicePixelRatio) {
    dpr = window.devicePixelRatio
    resolution?.removeEventListener('change', handleResize)
    resolution = window.matchMedia(`(resolution: ${dpr}dppx)`)
    resolution.addEventListener('change', handleResize)
  }
  const element = viewport.value?.$el
  if (element) emit('resize', element.clientWidth, element.clientHeight, dpr)
}

onMounted(() => {
  observer = new ResizeObserver(handleResize)
  observer.observe(viewport.value.$el)
})
onUnmounted(() => {
  observer?.disconnect()
  resolution?.removeEventListener('change', handleResize)
})

// Wheel zoom, drag pan and keyboard shortcuts matching Live View.
function handleWheel(event) {
  const { deltaMode, deltaY, timeStamp } = event
  if (!hasFrame.value || !deltaY || event.ctrlKey || event.metaKey || event.buttons || event.target?.closest?.('button')) return
  event.preventDefault()
  if (wheelMode !== deltaMode || timeStamp - lastWheelTime > WHEEL_RESET_MS || wheelDelta * deltaY < 0) wheelDelta = 0
  wheelMode = deltaMode
  lastWheelTime = timeStamp
  wheelDelta += deltaY
  const unit = WHEEL_UNITS_PER_STEP[deltaMode]
  const steps = Math.trunc(wheelDelta / unit)
  if (!steps) return
  wheelDelta %= unit
  const rect = event.currentTarget.getBoundingClientRect()
  emit('zoom', steps < 0 ? 'in' : 'out',
    event.clientX - rect.left - rect.width / 2, event.clientY - rect.top - rect.height / 2, Math.abs(steps))
}

function handlePanStart(event) {
  if (!props.view.canPan || drag || event.button !== 0 || !event.isPrimary) return
  event.currentTarget.setPointerCapture(event.pointerId)
  drag = { id: event.pointerId, x: event.clientX, y: event.clientY }
}

function handlePanMove(event) {
  if (event.pointerId !== drag?.id) return
  emit('pan', event.clientX - drag.x, event.clientY - drag.y)
  drag.x = event.clientX
  drag.y = event.clientY
}

function handlePanEnd(event) {
  if (event.pointerId === drag?.id) drag = undefined
}

function handleKeydown(event) {
  if (event.ctrlKey || event.metaKey || event.altKey) return
  const zoom = { '+': 'in', '=': 'in', '-': 'out', 0: 'fit', 1: 'actual' }[event.key]
  const pan = { ArrowLeft: [40, 0], ArrowRight: [-40, 0], ArrowUp: [0, 40], ArrowDown: [0, -40] }[event.key]
  if (zoom) emit('zoom', zoom)
  else if (pan && props.view.canPan) emit('pan', ...pan)
  else return
  event.preventDefault()
}

// Empty-state navigation.
function handleOpenStream() {
  router.push({ name: 'stream' })
}
</script>

<template>
  <AppPanel title="Inspection View" title-tag="h2">
    <AppViewport
      ref="viewport"
      class="h-full"
      :live="!!deviceId"
      :has-frame="hasFrame"
      alt="Inspection camera image"
      role="region"
      aria-label="Inspection viewport"
      :tabindex="hasFrame ? 0 : undefined"
      :can-pan="view.canPan"
      :transform="view.transform"
      :pixelated="view.pixelated"
      @wheel="handleWheel"
      @pointerdown.self="handlePanStart"
      @pointermove.self="handlePanMove"
      @lostpointercapture="handlePanEnd"
      @keydown.self="handleKeydown"
    >
      <template #[gridLayer]>
        <AppImageOverlay grid :grid-spacing="48" grid-color="var(--hk-viewport-grid)" />
      </template>

      <DetectResultOverlay v-if="hasFrame" :roi="activeRoi" :view="view" />

      <div
        v-if="paperStateBadge"
        class="paper-state-pill pointer-events-none absolute top-2.5 left-2.5 z-10 inline-flex items-center gap-2
               rounded-[var(--hk-radius)] px-2.5 py-1 text-xs leading-none font-bold tracking-wide
               tabular-nums select-none"
        :data-tone="paperStateBadge.tone"
      >
        <span class="paper-state-dot size-2 shrink-0 rounded-full" aria-hidden="true" />
        <span role="status" aria-live="polite">{{ paperStateBadge.label }}</span>
        <span v-if="paperStateBadge.detail" class="paper-state-ratio">{{ paperStateBadge.detail }}</span>
      </div>

      <DetectPaperInfoOverlay
        v-if="detect.isRunning"
        :status="detect.status"
        :badge="paperStateBadge"
      />

      <div
        v-if="!hasFrame"
        class="relative grid justify-items-center gap-2.5 text-center select-none"
      >
        <p class="m-0 text-base font-bold text-[color:var(--hk-text-muted)]">No data</p>
        <AppButton
          variant="outline"
          compact
          hover-color="var(--hk-green-light)"
          hover-text-color="var(--hk-black)"
          @click="handleOpenStream"
        >
          Open Stream
        </AppButton>
      </div>
    </AppViewport>
  </AppPanel>
</template>

<style scoped>
.paper-state-pill {
  border: 1px solid var(--hk-hairline);
  background: var(--hk-charcoal);
  color: var(--hk-white);
}

.paper-state-dot {
  background: currentColor;
}

.paper-state-pill[data-tone='ok'] {
  border-color: var(--hk-primary);
  background: var(--hk-primary);
  color: var(--hk-white);
}

.paper-state-pill[data-tone='danger'] {
  border-color: var(--hk-danger-solid);
  background: var(--hk-danger-solid);
  color: var(--hk-white);
}

.paper-state-pill[data-tone='warning'] {
  border-color: var(--hk-toast-warning);
  background: var(--hk-toast-warning);
  color: var(--hk-white);
}

.paper-state-ratio {
  opacity: .9;
}
</style>
