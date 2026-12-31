import { computed, ref, shallowRef, watch } from 'vue'
import { useFrameRenderer } from '../../../composables/useFrameRenderer.js'
import { openCameraStream } from '../../../services/camera/cameraStreamSocket.js'
import { openDetectionStream } from '../../../services/detection/detectionStreamSocket.js'

const RETRY_DELAYS_MS = [250, 500, 1000, 2000, 5000]
const RETRYABLE_CLOSE_CODES = new Set([1000, 1001, 1005, 1006, 1011, 1012, 1013])

function canRetry(event, reason) {
  return !reason && RETRYABLE_CLOSE_CODES.has(event.code)
}

// Stream raw camera frames when idle and processed worker frames when Live Detect is running.
export function useDetectionPreview(cameras, detect, paused, viewport, emit) {
  const visibleFrame = shallowRef(null)
  const streamMode = computed(() => {
    if (paused.value || !cameras.streaming || !cameras.connectedDeviceId) return null
    if (detect.isRunning && detect.status.deviceId === cameras.connectedDeviceId) return 'detection'
    return 'camera'
  })
  const deviceId = computed(() => (streamMode.value ? cameras.connectedDeviceId : null))
  const runId = computed(() => (streamMode.value === 'detection' ? detect.status.runId : null))
  const hasFrame = computed(() => Boolean(visibleFrame.value))
  const isWaiting = ref(false)
  let renderer
  let rendererCanvas

  function ensureRenderer(canvas) {
    if (rendererCanvas !== canvas) {
      renderer?.dispose?.()
      renderer = undefined
      rendererCanvas = canvas
    }
    renderer ??= useFrameRenderer(canvas)
    return renderer
  }

  function releaseRenderer() {
    renderer?.dispose?.()
    renderer = undefined
    rendererCanvas = undefined
  }

  function publishFrame(info) {
    visibleFrame.value = info
    emit('frame', info)
  }

  watch(() => viewport.value?.surface, (_, __, onCleanup) => {
    onCleanup(releaseRenderer)
  })

  watch(
    [streamMode, deviceId, runId, () => viewport.value?.surface],
    ([mode, id, activeRunId, canvas], previous = [], onCleanup) => {
      const [prevMode, prevId, , prevCanvas] = previous
      const switchingSameCamera = Boolean(mode && id && prevMode && id === prevId && canvas && canvas === prevCanvas)
      if (!switchingSameCamera) publishFrame(null)
      isWaiting.value = false
      if (!mode || !id || !canvas) return

      let disposed = false
      let retryTimer
      let retries = 0
      let stop
      isWaiting.value = true

      function onSocketClose(event, reason) {
        stop = undefined
        if (disposed || !canRetry(event, reason) || retries >= RETRY_DELAYS_MS.length) {
          isWaiting.value = false
          return
        }
        isWaiting.value = true
        retryTimer = setTimeout(open, RETRY_DELAYS_MS[retries++])
      }

      function onFrame(info, pixels) {
        ensureRenderer(canvas).draw(info, pixels)
        retries = 0
        isWaiting.value = false
        publishFrame(info)
      }

      function open() {
        if (disposed) return
        stop = mode === 'detection'
          ? openDetectionStream(id, onFrame, onSocketClose, { runId: activeRunId })
          : openCameraStream(id, onFrame, onSocketClose)
      }

      open()
      onCleanup(() => {
        disposed = true
        isWaiting.value = false
        clearTimeout(retryTimer)
        stop?.()
        // Keep the last frame on canvas when transitioning camera <-> detection on the same camera.
        const stayingOnSameCamera = Boolean(
          streamMode.value && deviceId.value === id && viewport.value?.surface === canvas,
        )
        if (!stayingOnSameCamera) publishFrame(null)
      })
    },
    { flush: 'post', immediate: true },
  )

  return { deviceId, streamMode, frame: visibleFrame, hasFrame, isWaiting }
}
