import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'

const ANALYSIS_INTERVAL_MS = 150

// Check every Gray8 level. Unlike Array.every(), for...of visits missing entries.
function isHistogram(bins) {
  if (!Array.isArray(bins) || bins.length !== 256) return false
  for (const count of bins) {
    if (!Number.isSafeInteger(count) || count < 0) return false
  }
  return true
}

// Show sharpness and Show histogram share one worker and one frame in flight.
export function useFrameAnalysis(frame, sharpness, histogram) {
  const currentScore = ref(null)
  const maxScore = ref(null)
  const histogramBins = shallowRef([])
  const hasFrame = computed(() => !!frame.value)
  let worker
  let timer
  let pending
  let lastInfo

  // Keep Current Max across worker failures until Sharpness or the preview ends.
  function stop(error) {
    clearInterval(timer)
    if (worker) {
      worker.onmessage = worker.onmessageerror = worker.onerror = null
      worker.terminate()
      worker = null
    }
    pending = lastInfo = null
    currentScore.value = null
    if (!error) maxScore.value = null
    histogramBins.value = []
    if (error) console.log('[Stream] Frame analysis unavailable', error)
  }
  onScopeDispose(stop)

  // Send only the latest frame when the worker is idle.
  function sample() {
    const next = frame.value
    if (pending || !next || next.info === lastInfo) return
    lastInfo = next.info
    pending = { sharpness: sharpness.value, histogram: histogram.value }
    try {
      worker.postMessage({ ...next, ...pending })
    } catch (error) {
      stop(error)
    }
  }

  // Release the frame even on malformed replies. Only update tools still open.
  function receive(event) {
    const request = pending
    if (!request) return
    pending = null
    const { score, bins } = event?.data ?? {}
    if (request.sharpness) {
      currentScore.value = Number.isFinite(score) ? score : null
      if (currentScore.value !== null) maxScore.value = Math.max(maxScore.value ?? 0, score)
    }
    if (request.histogram) histogramBins.value = isHistogram(bins) ? bins : []
  }

  // Opening a tool resamples stationary frames and allows retry after a worker failure.
  watch([sharpness, histogram, hasFrame], ([showScore, showHistogram, ready], [hadScore, hadHistogram, wasReady]) => {
    if (!ready || (!showScore && !showHistogram)) return stop()
    if (!showScore) {
      currentScore.value = maxScore.value = null
      if (pending) pending.sharpness = false
    }
    if (!showHistogram) {
      histogramBins.value = []
      if (pending) pending.histogram = false
    }
    const opened = (showScore && !hadScore) || (showHistogram && !hadHistogram)
    if (wasReady && !opened) return
    lastInfo = null
    if (worker) return
    try {
      worker = new Worker(new URL('./workers/frameAnalysis.worker.js', import.meta.url), { type: 'module' })
    } catch (error) {
      return stop(error)
    }
    worker.onerror = stop
    worker.onmessage = worker.onmessageerror = receive
    timer = setInterval(sample, ANALYSIS_INTERVAL_MS)
    sample()
  }, { immediate: true })

  return { currentScore, maxScore, histogramBins }
}
