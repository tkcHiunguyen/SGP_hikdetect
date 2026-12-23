import { ref, watch } from 'vue'

const SHARPNESS_INTERVAL_MS = 150

// Show sharpness starts a fresh measurement when the preview becomes visible.
export function useFrameSharpness(frame, enabled) {
  const currentScore = ref(null)
  const maxScore = ref(null)

  watch(() => enabled.value && !!frame.value, (active, _, onCleanup) => {
    if (!active) return
    let worker
    let timer
    let busy = false
    let lastInfo

    // Hide sharpness, preview loss and leaving Stream all end the measurement.
    function stop(error) {
      clearInterval(timer)
      if (worker) {
        worker.onmessage = worker.onerror = null
        worker.terminate()
      }
      worker = null
      currentScore.value = maxScore.value = null
      if (error) console.log('[Stream] Sharpness unavailable', error)
    }

    // Sample only the latest frame. Structured cloning leaves the crosshair's pixels intact.
    function sample() {
      const next = frame.value
      if (busy || !next || next.info === lastInfo) return
      busy = true
      lastInfo = next.info
      try {
        worker.postMessage(next)
      } catch (error) {
        stop(error)
      }
    }

    try {
      worker = new Worker(new URL('./workers/frameSharpness.worker.js', import.meta.url), { type: 'module' })
    } catch (error) {
      return stop(error)
    }
    worker.onerror = stop
    worker.onmessage = ({ data }) => {
      busy = false
      currentScore.value = data
      maxScore.value = Math.max(maxScore.value ?? 0, data)
    }
    onCleanup(stop)
    timer = setInterval(sample, SHARPNESS_INTERVAL_MS)
    sample()
  }, { immediate: true })

  return { currentScore, maxScore }
}
