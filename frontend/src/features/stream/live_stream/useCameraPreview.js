import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { openCameraStream } from '../../../services/camera/cameraStreamSocket.js'
import { useFrameRenderer } from '../../../composables/useFrameRenderer.js'

const RETRY_DELAYS_MS = [250, 500, 1000, 2000, 5000]
const RETRYABLE_CLOSE_CODES = new Set([1000, 1001, 1005, 1006, 1011, 1012, 1013])
const MIN_STREAM_DIALOG_MS = 1000
const MAX_PREVIEW_LOADING_MS = 5000

// Retry dropped previews, but stop on invalid frames or rendering errors.
function canRetry(event, reason) {
  return !reason && RETRYABLE_CLOSE_CODES.has(event.code)
}

// Live View preview and loading dialogs for an existing camera session.
export function useCameraPreview(cameras, hidden, viewport, emit) {
  const visibleFrame = shallowRef(null)
  const hasFrame = computed(() => !!visibleFrame.value)
  const loading = ref(false)
  const streamId = computed(() => cameras.streaming ? cameras.connectedDeviceId : null)
  const deviceId = computed(() => hidden.value ? null : streamId.value)
  let renderer

  // Save frame only while this preview has a visible image.
  function captureFrame() {
    if (deviceId.value && hasFrame.value && !stopping.value) return renderer.captureFrame()
  }

  // Crosshair reads the original bytes. Qt lists color channels in BGR order.
  function getPixelReadout(x, y) {
    if (!visibleFrame.value) return
    const { info, pixels } = visibleFrame.value
    if (x < 0 || y < 0 || x >= info.width || y >= info.height) return
    const index = y * info.width + x
    if (info.pixel_format === 'mono8') return `Gray8 ${pixels[index]}`
    const offset = index * 3
    const blue = info.pixel_format === 'bgr8' ? 0 : 2
    return `BGR8 ${pixels[offset + blue]}, ${pixels[offset + 1]}, ${pixels[offset + 2 - blue]}`
  }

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

  // Publish image visibility and header readings together.
  function displayFrame(frame) {
    visibleFrame.value = frame
    emit('frame', frame?.info ?? null)
  }

  // Hide image and canvas replacement both close the current preview socket.
  watch([deviceId, () => viewport.value?.surface], ([id, canvas], _, onCleanup) => {
    displayFrame(null)
    if (!id || !canvas) return

    let disposed = false
    let retryTimer
    let retries = 0
    let stop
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

    // Dismiss the startup dialog without cancelling a pending frame.
    function finishLoading() {
      clearTimeout(minTimer)
      clearTimeout(maxTimer)
      loading.value = false
    }

    // Open or retry the preview socket for the current canvas.
    function open() {
      if (disposed) return
      stop = openCameraStream(id, (info, pixels) => {
        renderer ??= useFrameRenderer(canvas)
        renderer.draw(info, pixels)
        retries = 0
        const frame = { info, pixels }
        if (minTimer !== undefined) {
          pendingFrame = frame
          return
        }
        if (loading.value) finishLoading()
        displayFrame(frame)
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
      visibleFrame.value = null
      renderer?.dispose?.()
      renderer = undefined
    })
  }, { flush: 'post' })

  return { deviceId, frame: visibleFrame, hasFrame, loading, stopping, captureFrame, getPixelReadout }
}
