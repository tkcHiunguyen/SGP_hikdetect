import { computed } from 'vue'
import { useToast } from '../../../components/ui/useToast.js'
import { useRoi } from '../../../composables/useRoi.js'
import { useCameraStore } from '../../../stores/cameraStore.js'
import { useDetectStore } from '../../../stores/detectStore.js'

function formatFps(value, active) {
  return active && Number.isFinite(value) && value > 0 ? value.toFixed(1) : '--'
}

function formatElapsedMs(value, active) {
  return active && Number.isFinite(value) && value >= 0 ? value.toFixed(2) : '--'
}

// Coordinate DetectHeader status readouts and Live Detect Start/Stop actions.
export function useDetectHeader() {
  const cameras = useCameraStore()
  const detect = useDetectStore()
  const roi = useRoi()
  const toast = useToast()
  let cooldownToastId = null
  let cooldownToastSeconds = null

  const inputFpsText = computed(() => `Input ${formatFps(detect.status.inputFps, detect.isRunning)} FPS`)
  const processFpsText = computed(() => `Process ${formatFps(detect.status.processingFps, detect.isRunning)} FPS`)
  const hasProcessedFrame = computed(() => detect.isRunning && Number.isSafeInteger(detect.status.frameIndex))
  const elapsedMsText = computed(() => `${formatElapsedMs(detect.status.lastElapsedMs, hasProcessedFrame.value)} ms`)
  const frameIndexText = computed(() => (hasProcessedFrame.value ? `Frame ${detect.status.frameIndex}` : 'Frame --'))

  const statusBadge = computed(() => {
    if (detect.isRunning) {
      if (detect.status.paperAllowDownstream === false) return { label: 'Pending', tone: 'warning' }
      return { label: 'Running', tone: 'success' }
    }
    if (detect.status.state === 'error' || detect.lastError) return { label: 'Error', tone: 'danger' }
    return { label: 'Idle', tone: 'neutral' }
  })

  const canStart = computed(() =>
    cameras.streaming
    && Boolean(cameras.connectedDeviceId && cameras.connectionId)
    && !detect.isBusy,
  )
  const toggleDisabled = computed(() => detect.isBusy || (!detect.isRunning && !canStart.value))
  const toggleLoading = computed(() => detect.actionPending === 'start' || detect.actionPending === 'stop')
  const toggleLoadingLabel = computed(() => (detect.actionPending === 'stop' ? 'Stopping…' : 'Starting…'))

  // Grid overlay toggle action.
  function handleToggleGrid() {
    detect.showGrid = !detect.showGrid
  }

  function clearCooldownNotice() {
    if (cooldownToastId !== null) toast.dismiss(cooldownToastId)
    cooldownToastId = null
    cooldownToastSeconds = null
  }

  function warnToggleCooldown(remainingMs) {
    const seconds = Math.max(1, Math.ceil(remainingMs / 1000))
    const toastActive = cooldownToastId !== null
      && toast.toasts.value.some(item => item.id === cooldownToastId)
    if (toastActive && cooldownToastSeconds === seconds) return
    if (toastActive) toast.dismiss(cooldownToastId)
    cooldownToastSeconds = seconds
    cooldownToastId = toast.warning({
      title: 'Please wait',
      message: `Try after ${seconds}s`,
      durationMs: Math.max(1000, Math.ceil(remainingMs)),
    })
  }

  // Start or stop live detection on the active camera stream.
  async function handleToggleDetect() {
    if (detect.isRunning) {
      const result = await detect.requestStopLive({
        deviceId: detect.status.deviceId ?? cameras.connectedDeviceId,
        connectionId: detect.status.connectionId ?? cameras.connectionId,
      })
      if (result?.cooldown) warnToggleCooldown(result.remainingMs)
      else {
        clearCooldownNotice()
        if (result?.error) toast.error({ title: 'Stop detect failed', message: result.error })
      }
      return
    }
    if (!canStart.value) return
    const activeRoi = roi.enabled.value && roi.rect.value
      ? { x: roi.rect.value.x, y: roi.rect.value.y, width: roi.rect.value.width, height: roi.rect.value.height }
      : null
    const result = await detect.requestStartLive({
      deviceId: cameras.connectedDeviceId,
      connectionId: cameras.connectionId,
      roi: activeRoi,
    })
    if (result?.cooldown) warnToggleCooldown(result.remainingMs)
    else {
      clearCooldownNotice()
      if (result?.error) toast.error({ title: 'Start detect failed', message: result.error })
    }
  }

  return {
    detect,
    inputFpsText,
    processFpsText,
    elapsedMsText,
    frameIndexText,
    statusBadge,
    toggleDisabled,
    toggleLoading,
    toggleLoadingLabel,
    handleToggleGrid,
    handleToggleDetect,
  }
}
