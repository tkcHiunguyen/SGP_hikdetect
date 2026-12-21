import { computed, onScopeDispose, ref, watch } from 'vue'
import { openCameraStream } from '../../../services/camera/cameraStreamSocket.js'
import { useFrameRenderer } from './useFrameRenderer.js'

const RETRY_DELAYS_MS = [250, 500, 1000, 2000, 5000]
const RETRYABLE_CLOSE_CODES = new Set([1000, 1001, 1005, 1006, 1011, 1012, 1013])
const MIN_STREAM_DIALOG_MS = 1000
const MAX_PREVIEW_LOADING_MS = 5000

function canRetry(event, reason) {
  return !reason && RETRYABLE_CLOSE_CODES.has(event.code)
}

export function useCameraPreview(cameras, hidden, viewport, emit) {
  const hasFrame = ref(false)
  const loading = ref(false)
  const streamId = computed(() => cameras.streaming ? cameras.connectedDeviceId : null)
  const deviceId = computed(() => hidden.value ? null : streamId.value)

  // Show image reopens the preview without starting a new acquisition.
  let loadingPending
  watch(streamId, id => {
    loadingPending = !!id && !hidden.value
  }, { immediate: true })

  // Stop can remove the canvas before the HTTP request finishes.
  const stopPending = computed(() => cameras.streamAction === 'stopping')
  const stopDelay = ref(false)
  const stopping = computed(() => stopPending.value || stopDelay.value)
  let stopTimer
  watch(stopPending, pending => {
    if (!pending) return
    clearTimeout(stopTimer)
    stopDelay.value = true
    stopTimer = setTimeout(() => { stopDelay.value = false }, MIN_STREAM_DIALOG_MS)
  }, { flush: 'sync', immediate: true })
  onScopeDispose(() => {
    clearTimeout(stopTimer)
    stopDelay.value = false
  })

  function displayFrame(info) {
    hasFrame.value = !!info
    emit('frame', info)
  }

  watch([deviceId, () => viewport.value?.surface], ([id, canvas], _, onCleanup) => {
    displayFrame(null)
    if (!id || !canvas) return

    let disposed = false
    let retryTimer
    let retries = 0
    let stop
    let draw
    let pendingFrame = null
    let minTimer
    let maxTimer
    if (loadingPending) {
      loadingPending = false
      loading.value = true
      minTimer = setTimeout(() => {
        minTimer = undefined
        if (pendingFrame) {
          finishLoading()
          displayFrame(pendingFrame)
          pendingFrame = null
        }
      }, MIN_STREAM_DIALOG_MS)
      // A triggered camera may wait indefinitely for a frame.
      maxTimer = setTimeout(finishLoading, MAX_PREVIEW_LOADING_MS)
    }

    function finishLoading() {
      clearTimeout(minTimer)
      clearTimeout(maxTimer)
      loading.value = false
    }

    function open() {
      if (disposed) return
      stop = openCameraStream(id, (info, pixels) => {
        draw ??= useFrameRenderer(canvas)
        draw(info, pixels)
        retries = 0
        if (minTimer !== undefined) {
          pendingFrame = info
          return
        }
        if (loading.value) finishLoading()
        displayFrame(info)
      }, (event, reason) => {
        stop = undefined
        pendingFrame = null
        displayFrame(null)
        if (disposed || !canRetry(event, reason) || retries >= RETRY_DELAYS_MS.length) return finishLoading()
        retryTimer = setTimeout(open, RETRY_DELAYS_MS[retries++])
      })
    }

    open()
    onCleanup(() => {
      disposed = true
      finishLoading()
      clearTimeout(retryTimer)
      stop?.()
    })
  }, { flush: 'post' })

  return { deviceId, hasFrame, loading, stopping }
}
