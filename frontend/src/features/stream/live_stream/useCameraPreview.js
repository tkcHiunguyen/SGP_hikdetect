import { computed, ref, watch } from 'vue'
import { openCameraStream } from '../../../services/camera/cameraStreamSocket.js'
import { useFrameRenderer } from './useFrameRenderer.js'

const RETRY_DELAYS_MS = [250, 500, 1000, 2000, 5000]
const RETRYABLE_CLOSE_CODES = new Set([1000, 1001, 1005, 1006, 1011, 1012, 1013])

function canRetry(event, reason) {
  return !reason && RETRYABLE_CLOSE_CODES.has(event.code)
}

export function useCameraPreview(cameras, hidden, viewport, emit) {
  const hasFrame = ref(false)
  const deviceId = computed(() => cameras.streaming && !hidden.value ? cameras.connectedDeviceId : null)

  function clearFrame() {
    hasFrame.value = false
    emit('frame', null)
  }

  watch([deviceId, () => viewport.value?.surface], ([id, canvas], _, onCleanup) => {
    clearFrame()
    if (!id || !canvas) return

    let disposed = false
    let retryTimer
    let retries = 0
    let stop
    let draw

    function open() {
      if (disposed) return
      stop = openCameraStream(id, (info, pixels) => {
        draw ??= useFrameRenderer(canvas)
        draw(info, pixels)
        retries = 0
        hasFrame.value = true
        emit('frame', info)
      }, (event, reason) => {
        stop = undefined
        clearFrame()
        if (disposed || !canRetry(event, reason) || retries >= RETRY_DELAYS_MS.length) return
        retryTimer = setTimeout(open, RETRY_DELAYS_MS[retries++])
      })
    }

    open()
    onCleanup(() => {
      disposed = true
      clearTimeout(retryTimer)
      stop?.()
    })
  }, { flush: 'post' })

  return { deviceId, hasFrame }
}
