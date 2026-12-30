import { computed } from 'vue'
import { useDetectStore } from '@/stores/detectStore.js'

function formatFps(value, active) {
  return active && Number.isFinite(value) && value > 0 ? value.toFixed(1) : '--'
}

// Coordinate DetectHeader status readouts, stage selection and Live Detect controls.
export function useDetectHeader() {
  const detect = useDetectStore()

  const inputFpsText = computed(() => `Input ${formatFps(detect.status.inputFps, detect.isRunning)} FPS`)
  const processFpsText = computed(() => `Process ${formatFps(detect.status.processingFps, detect.isRunning)} FPS`)

  // Grid overlay toggle action.
  function handleToggleGrid() {
    detect.showGrid = !detect.showGrid
  }

  return {
    detect,
    inputFpsText,
    processFpsText,
    handleToggleGrid,
  }
}
