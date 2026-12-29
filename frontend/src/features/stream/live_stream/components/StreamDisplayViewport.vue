<script setup>
import { computed, onActivated, onDeactivated, onMounted, onUnmounted, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { getRecordingDownloadUrl } from '@/services/camera/cameraApi.js'
import { useCameraStore } from '@/stores/cameraStore.js'
import { useCameraPreview } from '../useCameraPreview.js'
import { useFrameAnalysis } from '../useFrameAnalysis.js'
import fullscreenIcon from '@/assets/icons/material/fullscreen.svg'
import AppButton from '@/components/ui/AppButton.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import AppImageOverlay from '@/components/ui/AppImageOverlay.vue'
import AppModal from '@/components/ui/AppModal.vue'
import AppTooltip from '@/components/ui/AppTooltip.vue'
import AppViewport from '@/components/ui/AppViewport.vue'
import { useToast } from '@/components/ui/useToast.js'
import StreamHistogramChart from './StreamHistogramChart.vue'
import StreamRecordingOverlay from './StreamRecordingOverlay.vue'
import StreamSharpnessOverlay from './StreamSharpnessOverlay.vue'
import StreamRoiOverlay from './StreamRoiOverlay.vue'

const props = defineProps({
  crosshair: Boolean,
  grid: Boolean,
  sharpness: Boolean,
  hidden: Boolean,
  roiEnabled: Boolean,
  roiEditing: Boolean,
  roiRect: { type: Object, default: null },
  view: { type: Object, required: true },
})
const emit = defineEmits(['frame', 'resize', 'zoom', 'pan', 'roi'])
const histogramOpen = defineModel('histogramOpen', { type: Boolean, required: true })
const cameras = useCameraStore()
const viewport = useTemplateRef('viewport')
const pageInactive = ref(false)
const previewPaused = computed(() => props.hidden || pageInactive.value)
const isFullscreen = ref(false)
const fullscreenLabel = computed(() => isFullscreen.value ? 'Exit fullscreen' : 'Fullscreen display')
const { deviceId, frame, hasFrame, loading, stopping, captureFrame, getPixelReadout } =
  useCameraPreview(cameras, previewPaused, viewport, handlePreviewEvent)
defineExpose({ captureFrame })

// Pause live preview and close transient modals when KeepAlive switches away from Stream.
onDeactivated(() => {
  pageInactive.value = true
  histogramOpen.value = false
})
onActivated(() => {
  pageInactive.value = false
})

// Show sharpness and Show histogram use camera pixels before viewport transforms and overlays.
const { currentScore, maxScore, histogramBins } = useFrameAnalysis(
  frame, computed(() => props.sharpness), histogramOpen,
)

// Show grid moves the same grid above the image, keeping the margins unchanged.
const gridLayer = computed(() => props.grid && hasFrame.value ? 'overlay' : 'background')

// Show crosshair follows the pointer. Keep the last valid point over the margins.
const pointer = shallowRef(null)
const point = computed(previous => {
  if (!pointer.value) return null
  const { left, top } = pointer.value
  return props.view.pixelAt(left, top) ?? (previous && props.view.pixelAt(previous.left, previous.top))
})
const readout = computed(() => point.value && getPixelReadout(point.value.x, point.value.y))
const cursorOnImage = computed(() => !!point.value && point.value.left === pointer.value.left && point.value.top === pointer.value.top)

function handleCrosshair(event) {
  if (!props.crosshair || !hasFrame.value || !event.isPrimary) return
  pointer.value = { left: event.offsetX, top: event.offsetY }
}

// Hide crosshair and preview loss both clear the last sampled position.
watch([() => props.crosshair, hasFrame], () => {
  pointer.value = null
})

// A typical wheel notch in pixels, lines or pages (WheelEvent.deltaMode).
const WHEEL_UNITS_PER_STEP = [100, 3, 1]
const WHEEL_RESET_MS = 200
let wheelDelta = 0
let wheelMode
let lastWheelTime = 0
let observer
let drag
let dpr
let resolution

// Check display scale on incoming frames in case the browser skipped a resize event.
function handlePreviewEvent(event, frame) {
  if (frame && dpr !== window.devicePixelRatio) handleResize()
  emit(event, frame)
}

// Track window, sidebar and fullscreen resizing, including moves between monitors.
function handleResize() {
  if (dpr !== window.devicePixelRatio) {
    dpr = window.devicePixelRatio
    resolution?.removeEventListener('change', handleResize)
    resolution = window.matchMedia(`(resolution: ${dpr}dppx)`)
    resolution.addEventListener('change', handleResize)
  }
  const element = viewport.value.$el
  emit('resize', element.clientWidth, element.clientHeight, dpr)
}

onMounted(() => {
  observer = new ResizeObserver(handleResize)
  observer.observe(viewport.value.$el)
})
onUnmounted(() => {
  observer.disconnect()
  resolution?.removeEventListener('change', handleResize)
})

// Mouse wheel and touchpad zoom. Accumulate small deltas around the pointer.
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

// Drag to pan. Keep tracking the captured pointer outside the viewport.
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

// Viewport shortcuts for Fit, 1:1, zoom steps and arrow-key panning.
function handleKeydown(event) {
  if (event.ctrlKey || event.metaKey || event.altKey) return
  const zoom = { '+': 'in', '=': 'in', '-': 'out', 0: 'fit', 1: 'actual' }[event.key]
  const pan = { ArrowLeft: [40, 0], ArrowRight: [-40, 0], ArrowUp: [0, 40], ArrowDown: [0, -40] }[event.key]
  if (zoom) emit('zoom', zoom)
  else if (pan && props.view.canPan) emit('pan', ...pan)
  else return
  event.preventDefault()
}

// Recording download and immediate temporary-file discard actions.
const toast = useToast()
const recordingNotice = computed(() => cameras.recordingNotice)
const recordingSizeLabel = computed(() => {
  const bytes = recordingNotice.value?.sizeBytes
  if (bytes == null) return ''
  return bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(2)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`
})

watch(() => cameras.isRecording, (active, previous) => {
  if (active && !previous) {
    toast.info({ title: 'Recording started', message: cameras.recordingStatus.filename || 'MP4 recording active.' })
  }
})

function handleDownloadRecording() {
  const notice = recordingNotice.value
  if (!notice?.recordingId) return
  const link = document.createElement('a')
  link.href = getRecordingDownloadUrl(notice.recordingId)
  link.download = notice.filename || 'hik-recording.mp4'
  link.click()
  toast.success({ title: 'Downloading MP4', message: link.download })
  cameras.clearRecordingNotice()
}

function handleDiscardRecording() {
  const notice = recordingNotice.value
  if (notice?.recordingId) {
    void cameras.requestDiscardRecording(notice.recordingId)
    toast.info({ title: 'Recording discarded', message: 'Temporary server file deleted.' })
  } else {
    cameras.clearRecordingNotice()
  }
}

function handleRecordingModalOpen(open) {
  if (!open) handleDiscardRecording()
}

// Fullscreen display and Exit fullscreen. Escape can also change the browser state.
function handleFullscreenChange(event) {
  isFullscreen.value = document.fullscreenElement === event.currentTarget
}

async function handleFullscreen() {
  const element = viewport.value.$el
  try {
    if (document.fullscreenElement === element) await document.exitFullscreen()
    else await element.requestFullscreen()
  } catch (error) {
    console.log('[StreamViewport] fullscreen failed', error)
  }
}
</script>

<template>
  <AppViewport
    ref="viewport"
    :live="!!deviceId"
    :has-frame="hasFrame"
    alt="Live camera image"
    role="region"
    aria-label="Stream viewport"
    :tabindex="hasFrame ? 0 : undefined"
    :can-pan="view.canPan"
    :custom-cursor="cursorOnImage"
    :transform="view.transform"
    :pixelated="view.pixelated"
    @wheel="handleWheel"
    @pointerdown.self="handlePanStart($event); handleCrosshair($event)"
    @pointermove.self="handlePanMove($event); handleCrosshair($event)"
    @lostpointercapture="handlePanEnd"
    @keydown.self="handleKeydown"
    @fullscreenchange="handleFullscreenChange"
    @keydown.esc="isFullscreen && handleFullscreen()"
  >
    <template #[gridLayer]>
      <AppImageOverlay grid :grid-spacing="48" grid-color="var(--hk-viewport-grid)" />
    </template>
    <StreamSharpnessOverlay
      v-if="sharpness && hasFrame"
      :current-score="currentScore"
      :max-score="maxScore"
      class="absolute end-2 top-2"
    />
    <AppImageOverlay v-if="point && readout" :crosshair="point" :crosshair-label="readout" />
    <StreamRoiOverlay
      :enabled="roiEnabled"
      :editing="roiEditing"
      :rect="roiRect"
      :view="view"
      @update:rect="emit('roi', $event)"
    />
    <StreamRecordingOverlay
      v-if="cameras.isRecording"
      :started-at-unix-ms="cameras.recordingStatus.startedAtUnixMs"
      class="absolute start-2 top-2"
    />
    <AppTooltip v-slot="{ descriptionId }" :text="fullscreenLabel" above class="absolute right-2 bottom-2">
      <AppButton
        variant="ghost"
        icon-only
        text-color="var(--hk-text)"
        hover-color="var(--hk-green-light)"
        hover-text-color="var(--hk-black)"
        :aria-labelledby="descriptionId"
        @click="handleFullscreen"
      >
        <AppIcon :src="fullscreenIcon" size="lg" />
      </AppButton>
    </AppTooltip>
  </AppViewport>
  <AppModal v-model:open="histogramOpen" title="Histogram" :width="640" :height="360" show-ok>
    <StreamHistogramChart v-if="histogramOpen" :bins="histogramBins" />
  </AppModal>
  <AppModal
    :open="!!recordingNotice"
    :title="recordingNotice?.recordingId ? (recordingNotice.error ? 'Recording interrupted' : 'Recording ready') : 'Recording'"
    :width="420"
    :show-ok="!recordingNotice?.recordingId"
    @update:open="handleRecordingModalOpen"
  >
    <div v-if="recordingNotice?.recordingId" class="grid gap-1.5">
      <p v-if="recordingNotice.error" role="alert" class="m-0 font-semibold text-[color:var(--hk-error)]">
        {{ recordingNotice.error }}
      </p>
      <p class="m-0 wrap-anywhere">
        <strong>{{ recordingNotice.filename }}</strong>
      </p>
      <p class="m-0 text-[color:var(--hk-text-muted)] tabular-nums">
        {{ recordingNotice.durationSeconds.toFixed(1) }} s · {{ recordingNotice.encodedFrames }} frames
        <template v-if="recordingNotice.droppedFrames"> · {{ recordingNotice.droppedFrames }} dropped</template>
        <template v-if="recordingSizeLabel"> · {{ recordingSizeLabel }}</template>
      </p>
      <p class="m-0 text-[color:var(--hk-text-muted)]">
        Download to your device now. The temporary file on the server is deleted immediately after download or discard.
      </p>
    </div>
    <p v-else-if="recordingNotice?.error" role="alert" class="m-0">{{ recordingNotice.error }}</p>
    <template v-if="recordingNotice?.recordingId" #actions>
      <AppButton compact variant="outline" @click="handleDiscardRecording">Discard</AppButton>
      <AppButton compact autofocus @click="handleDownloadRecording">Download MP4</AppButton>
    </template>
  </AppModal>
  <AppDialog loading :open="loading || stopping" :title="stopping ? 'Stopping camera stream' : 'Loading camera stream'" />
</template>
